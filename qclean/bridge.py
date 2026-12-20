"""Local-only bridge between the WebView and the conservative cleanup engine."""
from __future__ import annotations

import shutil
from .settings import ThemeSettings
import threading
import uuid
from collections import deque

from . import __version__
from .engine import CATEGORIES, Cleaner, Plan, Result, format_size
from .windows import WindowsPlatform

CATEGORY_KEYS = {item.key for item in CATEGORIES}
REVIEW_PAGE_SIZE = 100


class Bridge:
    def __init__(self, platform: WindowsPlatform, settings: ThemeSettings | None = None):
        self._platform = platform
        self._settings = settings or ThemeSettings(None)
        self._cleaner = Cleaner(platform)
        self._lock = threading.RLock()
        self._cancel = threading.Event()
        self._stage = "idle"
        self._progress = {"label": "Ready", "done": 0, "total": 1}
        self._plan: Plan | None = None
        self._token: str | None = None
        self._report: dict | None = None
        self._history: deque[dict] = deque(maxlen=100)
        self._sequence = 0
        self._window = None
        self._maximized = False

    def _bind_window(self, window):
        self._window = window
        window.events.maximized += self._on_maximized
        window.events.restored += self._on_restored
        window.events.closing += self._on_closing

    def _on_maximized(self):
        self._maximized = True

    def _on_restored(self):
        self._maximized = False

    def _on_closing(self):
        with self._lock:
            if self._stage in ("scanning", "cleaning", "stopping"):
                self._cancel.set()
                self._stage = "stopping"
                self._progress["label"] = "Stopping after current operation..."
                return False
        return True

    def _add(self, message: str, level: str = "info"):
        self._sequence += 1
        self._history.append({"id": self._sequence, "message": message, "level": level})

    def _disk(self):
        try:
            drive = self._platform.windows.anchor
            stats = shutil.disk_usage(drive)
            return {"drive": drive, "total": stats.total, "free": stats.free,
                    "used": stats.used}
        except (OSError, AttributeError):
            return {"drive": "System drive", "total": 0, "free": 0, "used": 0}

    def bootstrap(self):
        with self._lock:
            return {
                "version": __version__,
                "theme": self._settings.get(),
                "admin": self._platform.admin,
                "categories": [{"key": c.key, "title": c.title, "detail": c.detail,
                                "note": c.note,
                                "enabled": c.key != "system_temp" or self._platform.admin,
                                "default": c.key == "user_temp" or c.key == "system_temp" and self._platform.admin}
                               for c in CATEGORIES],
                "disk": self._disk(),
            }

    def set_theme(self, value):
        if not isinstance(value, str) or value not in ("system", "light", "dark"):
            return {"ok": False, "error": "Invalid theme"}
        with self._lock:
            try:
                self._settings.set(value)
                return {"ok": True}
            except OSError:
                return {"ok": False, "error": "Theme changed for this session; could not save preference"}

    def _selection(self, value) -> set[str]:
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            raise ValueError("Invalid category selection")
        chosen = set(value)
        if not chosen or not chosen.issubset(CATEGORY_KEYS):
            raise ValueError("Select at least one valid category")
        if "system_temp" in chosen and not self._platform.admin:
            raise ValueError("Windows Temp requires administrator rights")
        return chosen

    def _progress_update(self, label, done, total):
        # Store only the newest progress event; do not queue thousands of UI events.
        with self._lock:
            if self._stage == "stopping":
                return
            self._progress = {"label": label, "done": done, "total": max(total, 1)}

    def _snapshot(self, plan: Plan):
        return {
            "token": self._token, "selected": list(plan.selected), "total": plan.total,
            "files": len(plan.files), "binItems": plan.bin_items, "binBytes": plan.bin_bytes,
            "cancelled": plan.cancelled,
            "categories": {key: {"files": row.files, "bytes": row.size,
                                 "binItems": row.bin_items, "ignored": row.ignored, "notes": row.notes}
                           for key, row in plan.categories.items()},
        }

    def _result(self, result: Result):
        drives = {drive: after - result.before[drive]
                  for drive, after in result.after.items() if drive in result.before}
        drive_space = [
            {"drive": drive, "before": result.before.get(drive), "after": result.after.get(drive),
             "delta": drives.get(drive)}
            for drive in sorted(result.before.keys() | result.after.keys())
        ]
        return {
            "driveSpace": drive_space,
            "deleted": result.deleted, "skipped": result.skipped, "removed": result.removed,
            "planned": result.planned, "notAttempted": result.not_attempted,
            "cancelled": result.cancelled, "bins": result.bins, "drives": drives,
            "categories": {key: {"deleted": row.deleted, "skipped": row.skipped,
                                "bytes": row.size, "planned": row.planned, "notAttempted": row.not_attempted,
                                "reasons": dict(row.reasons)}
                           for key, row in result.categories.items()},
            "disk": self._disk(),
        }

    def status(self):
        with self._lock:
            return {"stage": self._stage, "progress": dict(self._progress),
                    "report": self._report, "activity": list(self._history)}

    def invalidate(self):
        with self._lock:
            if self._stage in ("scanning", "cleaning", "stopping"):
                return {"ok": False}
            self._plan = None
            self._token = None
            self._report = None
            self._stage = "idle"
            self._progress = {"label": "Ready", "done": 0, "total": 1}
            return {"ok": True}

    def scan(self, selected):
        try:
            selection = self._selection(selected)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        with self._lock:
            if self._stage in ("scanning", "cleaning", "stopping"):
                return {"ok": False, "error": "An operation is already running"}
            self._plan = None
            self._token = None
            self._report = None
            self._cancel = threading.Event()
            self._stage = "scanning"
            self._progress = {"label": "Starting scan", "done": 0, "total": 1}
            self._add(f"Scan started · {len(selection)} categories")
            cancel = self._cancel

        def work():
            try:
                plan = self._cleaner.scan(selection, cancel, self._progress_update)
                with self._lock:
                    if not plan.cancelled:
                        self._plan = plan
                        self._token = uuid.uuid4().hex
                    self._report = self._snapshot(plan)
                    self._stage = "scan_cancelled" if plan.cancelled else "scanned"
                    self._add("Scan cancelled" if plan.cancelled else
                              f"Scan complete · {format_size(plan.total)} estimated", "warning" if plan.cancelled else "success")
            except Exception as exc:
                self._fail(exc)

        threading.Thread(target=work, daemon=True, name="qclean-scan").start()
        return {"ok": True}

    def review_files(self, token, page=1, category="all", query=""):
        """Read only the current approved candidate snapshot, never an arbitrary path."""
        if (type(page) is not int or page < 1 or
                not isinstance(category, str) or category not in CATEGORY_KEYS | {"all"} or
                not isinstance(query, str) or len(query) > 200):
            return {"ok": False, "error": "Invalid review request"}
        with self._lock:
            if self._stage != "scanned" or self._plan is None or not isinstance(token, str) or token != self._token:
                return {"ok": False, "error": "This scan has expired. Scan again."}
            plan = self._plan
            needle = query.strip().casefold()
            # Only the visible page crosses the bridge. Filter the snapshot, not the disk.
            if category == "all" and not needle:
                total = len(plan.files)
                page = min(page, max(1, (total + REVIEW_PAGE_SIZE - 1) // REVIEW_PAGE_SIZE))
                start = (page - 1) * REVIEW_PAGE_SIZE
                visible = plan.files[start:start + REVIEW_PAGE_SIZE]
            else:
                matching = [item for item in plan.files
                            if (category == "all" or category == item.target.category)
                            and (not needle or needle in str(item.path).casefold())]
                total = len(matching)
                page = min(page, max(1, (total + REVIEW_PAGE_SIZE - 1) // REVIEW_PAGE_SIZE))
                start = (page - 1) * REVIEW_PAGE_SIZE
                visible = matching[start:start + REVIEW_PAGE_SIZE]
            return {"ok": True, "page": page, "pageSize": REVIEW_PAGE_SIZE,
                    "total": total, "allFiles": len(plan.files),
                    "items": [{"path": str(item.path), "category": item.target.category,
                               "bytes": item.signature.size} for item in visible],
                    "bins": [{"drive": item.drive, "items": item.count, "bytes": item.size,
                              "error": item.error} for item in plan.bins]}

    def open_recycle_bin(self, token):
        # A fixed native shell view — not a path or command supplied by JavaScript.
        with self._lock:
            if (self._stage != "scanned" or self._plan is None or
                    not isinstance(token, str) or token != self._token or "recycle" not in self._plan.selected):
                return {"ok": False, "error": "Scan the Recycle Bin first"}
            try:
                self._platform.open_recycle_bin()
                return {"ok": True}
            except OSError:
                return {"ok": False, "error": "Could not open Recycle Bin; open it manually in Explorer"}

    def clean(self, token, selected, confirm):
        try:
            selection = self._selection(selected)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        with self._lock:
            if confirm != "CLEAN":
                return {"ok": False, "error": "Type CLEAN to confirm permanent deletion"}
            if (self._stage != "scanned" or self._plan is None or token != self._token
                    or selection != set(self._plan.selected)):
                return {"ok": False, "error": "Scan the current selection again before cleaning"}
            if not self._plan.files and not self._plan.bin_items:
                return {"ok": False, "error": "No eligible files or Recycle Bin items"}
            plan = self._plan
            self._plan = None
            self._token = None
            self._stage = "cleaning"
            self._report = None
            self._cancel = threading.Event()
            cancel = self._cancel
            self._progress = {"label": "Starting cleanup", "done": 0, "total": 1}
            self._add("Permanent cleanup confirmed")

        def work():
            try:
                result = self._cleaner.clean(plan, cancel, self._progress_update)
                with self._lock:
                    self._report = self._result(result)
                    self._stage = "clean_cancelled" if result.cancelled else "cleaned"
                    self._add("Cleanup stopped" if result.cancelled else
                              f"Cleanup complete · {result.deleted:,} files removed",
                              "warning" if result.cancelled else "success")
                    for message in result.bins:
                        self._add(f"Recycle Bin · {message}")
                    if result.skipped:
                        self._add(f"{result.skipped:,} files safely skipped", "warning")
            except Exception as exc:
                self._fail(exc)

        threading.Thread(target=work, daemon=True, name="qclean-clean").start()
        return {"ok": True}

    def _fail(self, exc):
        with self._lock:
            self._plan = None
            self._token = None
            self._report = {"message": str(exc)}
            self._stage = "error"
            self._add("Operation stopped: " + str(exc), "warning")

    def cancel(self):
        with self._lock:
            if self._stage in ("scanning", "cleaning"):
                self._cancel.set()
                self._stage = "stopping"
                self._progress["label"] = "Stopping after current operation..."
                self._add("Cancellation requested", "warning")
        return {"ok": True}

    def open_storage(self):
        try:
            self._platform.open_storage()
            return {"ok": True}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}

    def minimize(self):
        if self._window:
            self._window.minimize()

    def toggle_maximize(self):
        if self._window:
            if self._maximized:
                self._window.restore()
            else:
                self._window.maximize()
        return {"maximized": self._maximized}

    def close(self):
        with self._lock:
            if self._stage in ("scanning", "cleaning", "stopping"):
                return {"ok": False, "error": "Cancel the running operation first"}
        if self._window:
            self._window.destroy()
        return {"ok": True}
