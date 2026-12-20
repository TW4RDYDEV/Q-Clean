"""Windows-only known folders, process snapshot and Recycle Bin shell API."""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path
import re
import shutil
import sys
import subprocess

from .engine import BinInfo, HOUR, Target, plain_path


class WindowsPlatform:
    def __init__(self) -> None:
        if os.name != "nt":
            raise OSError("Q-Clean requires Windows 10 or 11.")
        self.shell = ct.WinDLL("shell32", use_last_error=True)
        self.kernel = ct.WinDLL("kernel32", use_last_error=True)
        self.shell.IsUserAnAdmin.argtypes = []
        self.shell.IsUserAnAdmin.restype = wt.BOOL
        self.admin = bool(self.shell.IsUserAnAdmin())
        self.local = self._known_folder(0x001C)
        self.common = self._known_folder(0x0023)
        self.windows = self._known_folder(0x0024)
        self.protected_paths = {Path(sys.executable), Path(__file__), Path(sys.argv[0])}

    def _known_folder(self, csidl: int) -> Path:
        get = self.shell.SHGetFolderPathW
        get.argtypes = [wt.HWND, ct.c_int, wt.HANDLE, wt.DWORD, wt.LPWSTR]
        get.restype = ct.c_long
        buf = ct.create_unicode_buffer(260)
        hr = get(None, csidl, None, 0, buf)
        if hr != 0 or not buf.value:
            raise OSError(f"Known Windows folder unavailable (0x{hr & 0xFFFFFFFF:08X})")
        path = Path(buf.value)
        if not path.is_absolute() or path == path.parent:
            raise OSError("Windows returned an invalid known folder")
        return path

    def targets(self, key: str) -> list[Target]:
        if key == "user_temp":
            return [Target(key, self.local / "Temp", 24 * HOUR)]
        if key == "system_temp":
            return [Target(key, self.windows / "Temp", 24 * HOUR)] if self.admin else []
        if key == "shader":
            return [Target(key, self.local / "D3DSCache", 7 * 24 * HOUR)]
        if key == "thumbnail":
            return [Target(key, self.local / "Microsoft/Windows/Explorer", 7 * 24 * HOUR, False, "thumbcache*.db")]
        if key == "crash":
            paths = [self.local / "Microsoft/Windows/WER/ReportArchive"]
            if self.admin:
                paths.append(self.common / "Microsoft/Windows/WER/ReportArchive")
            return [Target(key, path, 14 * 24 * HOUR) for path in paths]
        if key != "browser":
            return []
        roots = (
            ("chrome.exe", self.local / "Google/Chrome/User Data"),
            ("msedge.exe", self.local / "Microsoft/Edge/User Data"),
            ("brave.exe", self.local / "BraveSoftware/Brave-Browser/User Data"),
        )
        targets: list[Target] = []
        for browser, root in roots:
            if not plain_path(root):
                continue
            try:
                for profile in root.iterdir():
                    if not re.fullmatch(r"Default|Profile [0-9]+|Guest Profile", profile.name):
                        continue
                    if not plain_path(profile) or not profile.is_dir():
                        continue
                    for folder in ("Cache", "Code Cache", "GPUCache"):
                        targets.append(Target(key, profile / folder, 0, browser=browser))
            except OSError:
                continue
        ff = self.local / "Mozilla/Firefox/Profiles"
        if plain_path(ff):
            try:
                for profile in ff.iterdir():
                    if plain_path(profile) and profile.is_dir():
                        targets.append(Target(key, profile / "cache2", 0, browser="firefox.exe"))
            except OSError:
                pass
        return targets

    def fixed_drives(self) -> list[str]:
        mask_fn = self.kernel.GetLogicalDrives
        mask_fn.argtypes = []
        mask_fn.restype = wt.DWORD
        drive_type = self.kernel.GetDriveTypeW
        drive_type.argtypes = [wt.LPCWSTR]
        drive_type.restype = wt.UINT
        mask = mask_fn()
        return [f"{chr(65+i)}:\\" for i in range(26)
                if mask & (1 << i) and drive_type(f"{chr(65+i)}:\\") == 3]

    def disk_free(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for drive in self.fixed_drives():
            try:
                result[drive] = shutil.disk_usage(drive).free
            except OSError:
                continue
        return result

    def processes(self) -> set[str]:
        class PROCESSENTRY32W(ct.Structure):
            _fields_ = [
                ("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ct.c_size_t), ("th32ModuleID", wt.DWORD),
                ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
                ("pcPriClassBase", wt.LONG), ("dwFlags", wt.DWORD),
                ("szExeFile", wt.WCHAR * 260),
            ]
        snapshot = self.kernel.CreateToolhelp32Snapshot
        snapshot.argtypes = [wt.DWORD, wt.DWORD]
        snapshot.restype = wt.HANDLE
        first = self.kernel.Process32FirstW
        next_ = self.kernel.Process32NextW
        for function in (first, next_):
            function.argtypes = [wt.HANDLE, ct.POINTER(PROCESSENTRY32W)]
            function.restype = wt.BOOL
        close = self.kernel.CloseHandle
        close.argtypes = [wt.HANDLE]
        close.restype = wt.BOOL
        handle = snapshot(0x00000002, 0)
        if handle in (None, ct.c_void_p(-1).value):
            raise OSError(ct.get_last_error(), "Cannot inspect running processes")
        try:
            item = PROCESSENTRY32W()
            item.dwSize = ct.sizeof(item)
            if not first(handle, ct.byref(item)):
                raise OSError(ct.get_last_error(), "Cannot inspect running processes")
            names = {item.szExeFile.lower()}
            while next_(handle, ct.byref(item)):
                names.add(item.szExeFile.lower())
            if ct.get_last_error() != 18:  # ERROR_NO_MORE_FILES
                raise OSError(ct.get_last_error(), "Process snapshot incomplete")
            return names
        finally:
            close(handle)

    def query_bin(self, drive: str) -> BinInfo:
        if drive not in self.fixed_drives():
            return BinInfo(drive, error="Not an available fixed drive")

        class SHQUERYRBINFO(ct.Structure):
            _pack_ = 8 if ct.sizeof(ct.c_void_p) == 8 else 1
            _fields_ = [("cbSize", wt.DWORD), ("i64Size", ct.c_int64), ("i64NumItems", ct.c_int64)]

        query = self.shell.SHQueryRecycleBinW
        query.argtypes = [wt.LPCWSTR, ct.POINTER(SHQUERYRBINFO)]
        query.restype = ct.c_long
        data = SHQUERYRBINFO()
        data.cbSize = ct.sizeof(data)
        hr = query(drive, ct.byref(data))
        if hr != 0 or data.i64NumItems < 0 or data.i64Size < 0:
            return BinInfo(drive, error=f"Windows query failed (0x{hr & 0xFFFFFFFF:08X})")
        return BinInfo(drive, int(data.i64NumItems), int(data.i64Size))

    def recycle_bins(self) -> list[BinInfo]:
        return [self.query_bin(drive) for drive in self.fixed_drives()]

    def empty_bin(self, drive: str) -> None:
        # Called only after the user reviewed and confirmed the plan.
        if drive not in self.fixed_drives():
            raise OSError("Not an available fixed drive")
        empty = self.shell.SHEmptyRecycleBinW
        empty.argtypes = [wt.HWND, wt.LPCWSTR, wt.DWORD]
        empty.restype = ct.c_long
        hr = empty(None, drive, 0x1 | 0x2 | 0x4)
        if hr != 0:
            raise OSError(f"Windows Recycle Bin returned 0x{hr & 0xFFFFFFFF:08X}")

    def open_recycle_bin(self) -> None:
        subprocess.Popen([str(self.windows / "explorer.exe"), "shell:RecycleBinFolder"])

    def open_storage(self) -> None:
        os.startfile("ms-settings:storagesense")
