"""Tests use only isolated fixture files; no actual Windows bins or system folders."""
import os
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
import tempfile
import threading
import time
import unittest

from qclean.engine import BinInfo, Candidate, Cleaner, HOUR, Target, signature, format_size, eligible


class FakePlatform:
    admin = False

    def __init__(self, root):
        self.root = root
        self.protected_paths = set()
        self.age = 0
        self.running = set()
        self.fail_processes = False
        self.bins = [BinInfo("C:\\", 0, 0)]
        self.empty_calls = []
        self.browser_root = root / "browser"

    def targets(self, key):
        if key == "user_temp":
            return [Target(key, self.root / "temp", self.age)]
        if key == "browser":
            return [Target(key, self.browser_root, 0, browser="brave.exe")]
        if key == "system_temp":
            return [Target(key, self.root / "system", 0)]
        return []

    def processes(self):
        if self.fail_processes:
            raise OSError("snapshot failed")
        return set(self.running)

    def recycle_bins(self):
        return list(self.bins)

    def query_bin(self, drive):
        return next((item for item in self.bins if item.drive == drive), BinInfo(drive, error="missing"))

    def empty_bin(self, drive):
        self.empty_calls.append(drive)
        self.bins = [BinInfo(item.drive) if item.drive == drive else item for item in self.bins]

    def disk_free(self):
        return {"C:\\": 123456}


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.platform = FakePlatform(self.root)
        for name in ("temp", "browser", "system"):
            (self.root / name).mkdir()
        self.cleaner = Cleaner(self.platform)
        self.cancel = threading.Event()

    def tearDown(self):
        self.tmp.cleanup()

    def file(self, name, content="fixture"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        time.sleep(0.003)
        return path

    def scan(self, *keys):
        return self.cleaner.scan(set(keys or ("user_temp",)), self.cancel)

    def clean(self, plan):
        return self.cleaner.clean(plan, self.cancel)

    def test_scan_is_non_destructive_and_clean_is_selected(self):
        wanted = self.file("temp/example.tmp")
        untouched = self.file("system/keep.tmp")
        outside = self.file("personal.txt")
        plan = self.scan()
        self.assertEqual(len(plan.files), 1)
        self.assertTrue(wanted.exists())
        result = self.clean(plan)
        self.assertEqual(result.deleted, 1)
        self.assertEqual(result.removed, len("fixture"))
        self.assertFalse(wanted.exists())
        self.assertTrue(untouched.exists())
        self.assertTrue(outside.exists())
        self.assertTrue((self.root / "temp").is_dir())

    def test_recent_files_excluded(self):
        self.platform.age = 24 * HOUR
        path = self.file("temp/recent.tmp")
        self.assertEqual(len(self.scan().files), 0)
        self.assertTrue(path.exists())

    def test_changed_file_skipped(self):
        path = self.file("temp/edited.tmp")
        plan = self.scan()
        path.write_text("updated contents")
        result = self.clean(plan)
        self.assertEqual(result.skipped, 1)
        self.assertTrue(path.exists())
        self.assertEqual(path.read_text(), "updated contents")

    def test_browser_running_on_scan(self):
        self.platform.running.add("brave.exe")
        path = self.file("browser/cache")
        self.assertEqual(len(self.scan("browser").files), 0)
        self.assertTrue(path.exists())

    def test_browser_opened_after_scan(self):
        path = self.file("browser/cache")
        plan = self.scan("browser")
        self.assertEqual(len(plan.files), 1)
        self.platform.running.add("brave.exe")
        result = self.clean(plan)
        self.assertEqual(result.skipped, 1)
        self.assertTrue(path.exists())

    def test_process_check_failure_skips_cache(self):
        self.platform.fail_processes = True
        path = self.file("browser/cache")
        self.assertEqual(len(self.scan("browser").files), 0)
        self.assertTrue(path.exists())

    def test_nonadmin_system_temp_not_scanned(self):
        path = self.file("system/x")
        self.assertEqual(len(self.scan("system_temp").files), 0)
        self.assertTrue(path.exists())

    def test_protected_file_ignored(self):
        path = self.file("temp/Q-Clean.exe")
        self.platform.protected_paths.add(path)
        self.cleaner = Cleaner(self.platform)
        self.assertFalse(self.scan().files)
        self.assertTrue(path.exists())

    def test_hardlink_ignored(self):
        target = self.file("private.txt")
        linked = self.root / "temp/hardlink.txt"
        try:
            os.link(target, linked)
        except OSError:
            self.skipTest("hard links unavailable")
        self.assertFalse(self.scan().files)
        self.assertTrue(target.exists())
        self.assertTrue(linked.exists())

    def test_windows_direntry_metadata_revalidated(self):
        # Simulate documented Windows DirEntry.stat() behavior even on Linux.
        ordinary = self.file("temp/ordinary.tmp")
        private = self.file("private.txt")
        linked = self.root / "temp/hardlink.tmp"
        try:
            os.link(private, linked)
        except OSError:
            self.skipTest("hard links unavailable")
        real_scandir = os.scandir

        class IncompleteEntry:
            def __init__(self, entry):
                self.path = entry.path
                self._entry = entry

            def stat(self, *, follow_symlinks):
                value = self._entry.stat(follow_symlinks=follow_symlinks)
                return SimpleNamespace(
                    st_mode=value.st_mode,
                    st_file_attributes=getattr(value, "st_file_attributes", 0),
                    st_size=value.st_size,
                    st_mtime_ns=value.st_mtime_ns,
                    st_ctime_ns=value.st_ctime_ns,
                    st_birthtime_ns=getattr(value, "st_birthtime_ns", value.st_ctime_ns),
                    st_ino=0, st_dev=0, st_nlink=0,
                )

        @contextmanager
        def incomplete_scandir(path):
            with real_scandir(path) as entries:
                yield (IncompleteEntry(entry) for entry in entries)

        with patch("qclean.engine.os.scandir", incomplete_scandir):
            plan = self.scan()
        self.assertEqual([c.path for c in plan.files], [ordinary])
        self.assertEqual(plan.files[0].signature, signature(ordinary.lstat()))
        self.assertEqual(self.clean(plan).deleted, 1)
        self.assertFalse(ordinary.exists())
        self.assertTrue(linked.exists())
        self.assertTrue(private.exists())

    def test_unknown_identity_fails_closed(self):
        path = self.file("temp/unknown.tmp")
        target = self.platform.targets("user_temp")[0]
        stat = path.lstat()
        for inode, links in ((0, 1), (stat.st_ino, 0)):
            info = SimpleNamespace(
                st_mode=stat.st_mode, st_ino=inode, st_nlink=links,
                st_size=stat.st_size, st_mtime_ns=stat.st_mtime_ns,
                st_ctime_ns=stat.st_ctime_ns, st_dev=stat.st_dev,
                st_birthtime_ns=getattr(stat, "st_birthtime_ns", stat.st_ctime_ns))
            self.assertFalse(eligible(path, info, target, time.time_ns(), set()))
        self.assertTrue(path.exists())

    def test_hardlink_added_after_scan_is_skipped(self):
        path = self.file("temp/ordinary.tmp")
        plan = self.scan()
        sidecar = self.root / "private.txt"
        try:
            os.link(path, sidecar)
        except OSError:
            self.skipTest("hard links unavailable")
        result = self.clean(plan)
        self.assertEqual(result.deleted, 0)
        self.assertEqual(result.skipped, 1)
        self.assertTrue(path.exists())
        self.assertTrue(sidecar.exists())

    def test_linked_directory_not_traversed(self):
        path = self.file("personal/keep.txt")
        link = self.root / "temp/link"
        try:
            link.symlink_to(path.parent, target_is_directory=True)
        except OSError:
            self.skipTest("symlink creation unavailable")
        plan = self.scan()
        self.assertFalse(plan.files)
        self.assertTrue(path.exists())

    def test_tampered_path_outside_root_rejected(self):
        original = self.file("temp/x")
        target = self.file("temp-other/keep")
        plan = self.scan()
        item = plan.files[0]
        plan.files.append(Candidate(item.target, target, signature(target.lstat()), item.cutoff_ns))
        result = self.clean(plan)
        self.assertEqual(result.deleted, 1)
        self.assertEqual(result.skipped, 1)
        self.assertFalse(original.exists())
        self.assertTrue(target.exists())

    def test_empty_and_unreadable_bins_never_cleared(self):
        self.platform.bins = [BinInfo("C:\\"), BinInfo("D:\\", error="query failed")]
        plan = self.scan("recycle")
        self.assertEqual(plan.bin_items, 0)
        self.clean(plan)
        self.assertEqual(self.platform.empty_calls, [])

    def test_known_nonempty_bin_cleared_and_verified(self):
        self.platform.bins = [BinInfo("C:\\", 2, 4096)]
        plan = self.scan("recycle")
        self.assertEqual(plan.bin_items, 2)
        self.assertEqual(plan.total, 4096)
        result = self.clean(plan)
        self.assertEqual(self.platform.empty_calls, ["C:\\"])
        self.assertIn("empty verified", result.bins[0])

    def test_changed_bin_not_cleared(self):
        self.platform.bins = [BinInfo("C:\\", 2, 4096)]
        plan = self.scan("recycle")
        self.platform.bins = [BinInfo("C:\\", 3, 10000)]
        result = self.clean(plan)
        self.assertFalse(self.platform.empty_calls)
        self.assertIn("changed after scan", result.bins[0])

    def test_cancelled_scan_cannot_clean(self):
        self.file("temp/x")
        self.cancel.set()
        plan = self.scan()
        self.assertTrue(plan.cancelled)
        with self.assertRaises(ValueError):
            self.clean(plan)

    def test_cancelled_summary_counts_reviewed_but_not_attempted_files(self):
        first = self.file("temp/first.tmp")
        second = self.file("temp/second.tmp")
        self.platform.bins = [BinInfo("C:", 2, 50)]
        plan = self.scan("user_temp","recycle")
        self.cancel.set()
        result = self.clean(plan)
        self.assertTrue(result.cancelled)
        self.assertEqual(result.planned, 2)
        self.assertEqual(result.deleted, 0)
        self.assertEqual(result.skipped, 0)
        self.assertEqual(result.not_attempted, 2)
        self.assertEqual(result.categories["user_temp"].not_attempted, 2)
        self.assertIn("not attempted", result.bins[0])
        self.assertEqual(self.platform.empty_calls, [])
        self.assertTrue(first.exists() and second.exists())

    def test_cancel_before_cleanup_does_not_delete(self):
        path = self.file("temp/x")
        plan = self.scan()
        self.cancel.set()
        result = self.clean(plan)
        self.assertTrue(result.cancelled)
        self.assertTrue(path.exists())

    def test_format_size(self):
        self.assertEqual(format_size(0), "0 B")
        self.assertEqual(format_size(1024), "1.00 KiB")


if __name__ == "__main__":
    unittest.main()
