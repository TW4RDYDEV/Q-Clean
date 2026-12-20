"""Conservative, testable cleanup planning and execution.

Real targets are supplied by WindowsPlatform; this module never traverses
arbitrary user-entered folders. Cleanup only acts on a previously reviewed plan.
"""
from __future__ import annotations

import os
import stat
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from typing import Callable, Protocol

HOUR = 3600
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


@dataclass(frozen=True, slots=True)
class Category:
    key: str
    title: str
    detail: str
    note: str = ""


CATEGORIES = (
    Category("user_temp", "User temporary files", "Files in your local Temp folder older than 24 hours."),
    Category("system_temp", "Windows temporary files", "Windows Temp files older than 24 hours.", "Administrator only"),
    Category("recycle", "Recycle Bin", "Items in the current user's fixed-drive Recycle Bins.", "Permanent"),
    Category("browser", "Browser cache", "Chrome, Edge, Brave and Firefox cache files.", "Closed browsers only"),
    Category("shader", "DirectX shader cache", "Shader-cache files older than 7 days.", "May rebuild"),
    Category("thumbnail", "Thumbnail cache", "Windows thumbnail databases older than 7 days.", "May rebuild"),
    Category("crash", "Archived crash reports", "Windows Error Reporting archives older than 14 days."),
)
CATEGORY_MAP = {category.key: category for category in CATEGORIES}


@dataclass(frozen=True, slots=True)
class Target:
    category: str
    root: Path
    age: float
    recursive: bool = True
    pattern: str = "*"
    browser: str = ""


@dataclass(frozen=True, slots=True)
class Signature:
    size: int
    modified: int
    created: int
    change: int
    device: int
    inode: int


@dataclass(frozen=True, slots=True)
class Candidate:
    target: Target
    path: Path
    signature: Signature
    cutoff_ns: int


@dataclass(frozen=True, slots=True)
class BinInfo:
    drive: str
    count: int = 0
    size: int = 0
    error: str = ""


@dataclass(slots=True)
class ScanStatus:
    files: int = 0
    size: int = 0
    ignored: int = 0
    notes: list[str] = field(default_factory=list)
    bin_items: int = 0


@dataclass(slots=True)
class Plan:
    selected: tuple[str, ...]
    files: list[Candidate] = field(default_factory=list)
    bins: list[BinInfo] = field(default_factory=list)
    categories: dict[str, ScanStatus] = field(default_factory=dict)
    cancelled: bool = False

    @property
    def file_bytes(self) -> int:
        return sum(category.size for key, category in self.categories.items() if key != "recycle")

    @property
    def bin_bytes(self) -> int:
        return sum(bin_info.size for bin_info in self.bins if not bin_info.error)

    @property
    def bin_items(self) -> int:
        return sum(bin_info.count for bin_info in self.bins if not bin_info.error)

    @property
    def total(self) -> int:
        return self.file_bytes + self.bin_bytes


@dataclass(slots=True)
class CleanStatus:
    deleted: int = 0
    skipped: int = 0
    size: int = 0
    reasons: Counter[str] = field(default_factory=Counter)
    planned: int = 0

    @property
    def not_attempted(self) -> int:
        return max(0, self.planned - self.deleted - self.skipped)


@dataclass(slots=True)
class Result:
    categories: dict[str, CleanStatus] = field(default_factory=dict)
    bins: list[str] = field(default_factory=list)
    before: dict[str, int] = field(default_factory=dict)
    after: dict[str, int] = field(default_factory=dict)
    cancelled: bool = False

    @property
    def deleted(self) -> int:
        return sum(row.deleted for row in self.categories.values())

    @property
    def skipped(self) -> int:
        return sum(row.skipped for row in self.categories.values())

    @property
    def planned(self) -> int:
        return sum(row.planned for row in self.categories.values())

    @property
    def not_attempted(self) -> int:
        return sum(row.not_attempted for row in self.categories.values())

    @property
    def removed(self) -> int:
        return sum(row.size for row in self.categories.values())


class Platform(Protocol):
    admin: bool
    protected_paths: set[Path]

    def targets(self, key: str) -> list[Target]: ...
    def processes(self) -> set[str]: ...
    def recycle_bins(self) -> list[BinInfo]: ...
    def query_bin(self, drive: str) -> BinInfo: ...
    def empty_bin(self, drive: str) -> None: ...
    def disk_free(self) -> dict[str, int]: ...


Progress = Callable[[str, int, int], None]


def format_size(size: int) -> str:
    unit = float(size)
    for suffix in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(unit) < 1024 or suffix == "TiB":
            return f"{unit:,.0f} B" if suffix == "B" else f"{unit:,.2f} {suffix}"
        unit /= 1024
    raise AssertionError("unreachable")


def absolute(path: Path) -> Path:
    return Path(os.path.abspath(path))


def is_reparse(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & REPARSE)


def plain_path(path: Path) -> bool:
    """Fail closed if a path or an ancestor is inaccessible or a reparse point."""
    try:
        path = absolute(path)
        for item in (path, *path.parents):
            if is_reparse(item.lstat()):
                return False
        return True
    except OSError:
        return False


def signature(info: os.stat_result) -> Signature:
    created = getattr(info, "st_birthtime_ns", info.st_ctime_ns)
    return Signature(info.st_size, info.st_mtime_ns, created, info.st_ctime_ns,
                     info.st_dev, info.st_ino)


def norm(path: Path) -> str:
    return os.path.normcase(os.path.abspath(path))


def inside_root(path: Path, root: Path) -> bool:
    try:
        return norm(path) != norm(root) and os.path.commonpath((norm(path), norm(root))) == norm(root)
    except ValueError:
        return False


def eligible(path: Path, info: os.stat_result, target: Target, cutoff: int,
             protected: set[str]) -> bool:
    import fnmatch
    if not stat.S_ISREG(info.st_mode) or is_reparse(info) or norm(path) in protected:
        return False
    # A link to another file could be shared by unrelated software; leave it alone.
    if info.st_nlink != 1 or not info.st_ino:
        return False
    if not fnmatch.fnmatch(path.name.lower(), target.pattern.lower()):
        return False
    current = signature(info)
    return current.modified < cutoff and current.created < cutoff


def reason(exc: Exception) -> str:
    if isinstance(exc, PermissionError):
        return "Access denied or protected file"
    if isinstance(exc, FileNotFoundError):
        return "File disappeared after scan"
    if isinstance(exc, OSError):
        return "File in use or filesystem error"
    return str(exc) or type(exc).__name__


class Cleaner:
    def __init__(self, platform: Platform):
        self.platform = platform
        self.protected = {norm(path) for path in platform.protected_paths}

    def scan(self, selected: set[str], cancel: Event,
             progress: Progress = lambda *_: None) -> Plan:
        keys = tuple(row.key for row in CATEGORIES if row.key in selected)
        plan = Plan(keys)
        snapshot_ns = time.time_ns()
        processes: set[str] | None = None
        if "browser" in keys:
            try:
                processes = self.platform.processes()
            except OSError:
                pass
        for index, key in enumerate(keys):
            if cancel.is_set():
                break
            status = plan.categories[key] = ScanStatus()
            progress(f"Scanning {CATEGORY_MAP[key].title}...", index, len(keys))
            if key == "recycle":
                try:
                    plan.bins = self.platform.recycle_bins()
                    for item in plan.bins:
                        if item.error:
                            status.ignored += 1
                            status.notes.append(f"{item.drive} unavailable")
                        else:
                            status.bin_items += item.count
                            status.size += item.size
                    if not plan.bins:
                        status.notes.append("No readable fixed-drive bins")
                except OSError as exc:
                    status.notes.append(f"Recycle Bin inspection unavailable: {exc}")
                continue
            if key == "system_temp" and not self.platform.admin:
                status.notes.append("Administrator rights required")
                continue
            try:
                targets = self.platform.targets(key)
            except OSError as exc:
                status.notes.append(f"Cannot resolve targets: {exc}")
                continue
            running: set[str] = set()
            seen: set[str] = set()
            for target in targets:
                if cancel.is_set():
                    break
                if target.browser and processes is None:
                    status.notes.append("Browser process status unavailable; cache skipped")
                    break
                if target.browser and target.browser in (processes or set()):
                    running.add(target.browser)
                    continue
                root = absolute(target.root)
                if root == root.parent or not plain_path(root):
                    continue
                try:
                    if not root.is_dir():
                        continue
                except OSError:
                    status.ignored += 1
                    continue
                cutoff = snapshot_ns - int(target.age * 1_000_000_000)
                stack = [root]
                while stack and not cancel.is_set():
                    directory = stack.pop()
                    if not plain_path(directory):
                        status.ignored += 1
                        continue
                    try:
                        with os.scandir(directory) as entries:
                            for entry in entries:
                                if cancel.is_set():
                                    break
                                path = Path(entry.path)
                                try:
                                    info = entry.stat(follow_symlinks=False)
                                    if is_reparse(info):
                                        status.ignored += 1
                                        continue
                                    if stat.S_ISDIR(info.st_mode):
                                        if target.recursive:
                                            stack.append(path)
                                        continue
                                    # Windows DirEntry.stat() omits file identity and link count.
                                    # Obtain complete, non-following metadata before approving a
                                    # candidate; use the same signature source as cleanup.
                                    if os.name == "nt" or not info.st_ino or not info.st_nlink:
                                        info = path.lstat()
                                    if not info.st_ino or not info.st_nlink:
                                        status.ignored += 1
                                        continue
                                    if not eligible(path, info, target, cutoff, self.protected):
                                        continue
                                    if norm(path) in seen:
                                        continue
                                    seen.add(norm(path))
                                    plan.files.append(Candidate(target, path, signature(info), cutoff))
                                    status.files += 1
                                    status.size += info.st_size
                                except OSError:
                                    status.ignored += 1
                    except OSError:
                        status.ignored += 1
            if running:
                status.notes.append("Running browsers skipped: " + ", ".join(sorted(running)))
            if status.ignored:
                status.notes.append(f"{status.ignored} inaccessible or linked entries ignored")
        plan.cancelled = cancel.is_set()
        if not plan.cancelled:
            progress("Scan complete", len(keys), len(keys))
        return plan

    def clean(self, plan: Plan, cancel: Event,
              progress: Progress = lambda *_: None) -> Result:
        if plan.cancelled:
            raise ValueError("A cancelled scan cannot be cleaned")
        result = Result(before=self.platform.disk_free())
        total = len(plan.files) + len(plan.bins)
        counts = Counter(item.target.category for item in plan.files)
        for key in plan.selected:
            if key != "recycle":
                result.categories[key] = CleanStatus(planned=counts[key])
        for key, count in counts.items():
            result.categories.setdefault(key, CleanStatus(planned=count))
        # Re-resolve known roots; do not accept an arbitrary or obsolete target.
        allowed: set[tuple[str, str, str]] = set()
        for key in plan.selected:
            if key != "recycle" and (key != "system_temp" or self.platform.admin):
                try:
                    allowed.update((t.category, norm(t.root), t.browser) for t in self.platform.targets(key))
                except OSError:
                    continue
        browsers: set[str] | None = None
        last_check = 0.0
        for index, candidate in enumerate(plan.files):
            if cancel.is_set():
                break
            if index % 25 == 0 or index == len(plan.files) - 1:
                progress(f"Cleaning files... {index + 1:,}/{len(plan.files):,}", index, total)
            target = candidate.target
            row = result.categories.setdefault(target.category, CleanStatus())
            try:
                if target.category not in plan.selected or (target.category, norm(target.root), target.browser) not in allowed:
                    raise ValueError("Target no longer approved")
                if target.browser:
                    if time.monotonic() - last_check >= 0.5 or last_check == 0:
                        try:
                            browsers = self.platform.processes()
                        except OSError:
                            browsers = None
                        last_check = time.monotonic()
                    if browsers is None:
                        raise ValueError("Browser process status unavailable")
                    if target.browser in browsers:
                        raise ValueError("Browser is running")
                if not inside_root(candidate.path, target.root):
                    raise ValueError("Outside approved folder")
                if not plain_path(candidate.path):
                    raise ValueError("Path missing, inaccessible, or linked")
                info = candidate.path.lstat()
                if (not eligible(candidate.path, info, target, candidate.cutoff_ns, self.protected)
                        or signature(info) != candidate.signature):
                    raise ValueError("File changed after scan")
                # Never recursively remove directories. No permission changes or forced unlocks.
                candidate.path.unlink()
                row.deleted += 1
                row.size += info.st_size
            except (OSError, ValueError) as exc:
                row.skipped += 1
                row.reasons[reason(exc)] += 1
        if "recycle" in plan.selected:
            for index, bin_info in enumerate(plan.bins):
                if cancel.is_set():
                    result.bins.extend(f"{item.drive} not attempted (cleanup stopped)" for item in plan.bins[index:])
                    break
                progress(f"Reviewing Recycle Bin {bin_info.drive}", len(plan.files) + index, total)
                if bin_info.error:
                    result.bins.append(f"{bin_info.drive} unavailable; skipped")
                    continue
                if not bin_info.count:
                    result.bins.append(f"{bin_info.drive} already empty at scan; not touched")
                    continue
                try:
                    current = self.platform.query_bin(bin_info.drive)
                    if current.error:
                        result.bins.append(f"{bin_info.drive} cannot inspect; skipped")
                        continue
                    if current.count == 0:
                        result.bins.append(f"{bin_info.drive} already empty")
                        continue
                    if (current.count, current.size) != (bin_info.count, bin_info.size):
                        result.bins.append(f"{bin_info.drive} changed after scan; skipped")
                        continue
                    try:
                        self.platform.empty_bin(bin_info.drive)
                    except OSError as exc:
                        verified = self.platform.query_bin(bin_info.drive)
                        if not verified.error and not verified.count:
                            result.bins.append(f"{bin_info.drive} verified empty (Windows reported an error)")
                        else:
                            result.bins.append(f"{bin_info.drive} not fully cleared: {exc}")
                        continue
                    verified = self.platform.query_bin(bin_info.drive)
                    if verified.error:
                        result.bins.append(f"{bin_info.drive} cleanup attempted; verification unavailable")
                    elif not verified.count:
                        result.bins.append(f"{bin_info.drive} empty verified")
                    else:
                        result.bins.append(f"{bin_info.drive} {verified.count:,} items remain")
                except OSError as exc:
                    result.bins.append(f"{bin_info.drive} not cleared: {exc}")
        result.after = self.platform.disk_free()
        result.cancelled = cancel.is_set()
        if not result.cancelled:
            progress("Cleanup complete", total, total)
        return result
