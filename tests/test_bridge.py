"""The local API never treats a browser-provided value as a deletion path."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import Mock
import unittest

from qclean.bridge import Bridge
from qclean.engine import Result, BinInfo
from test_engine import FakePlatform


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "temp").mkdir()
        self.path = self.root / "temp" / "test.tmp"
        self.path.write_text("fixture")
        time.sleep(.002)
        self.bridge = Bridge(FakePlatform(self.root))

    def tearDown(self):
        self.tmp.cleanup()

    def await_stage(self, stage):
        for _ in range(300):
            data = self.bridge.status()
            if data["stage"] == stage:
                return data
            if data["stage"] == "error":
                self.fail(data)
            time.sleep(.01)
        self.fail(f"Timed out waiting for {stage}: {self.bridge.status()}")

    def test_invalid_category_and_admin_guard(self):
        self.assertFalse(self.bridge.scan(["C:\\Users"])["ok"])
        self.assertFalse(self.bridge.scan(["system_temp"])["ok"])
        self.assertTrue(self.path.exists())

    def test_scan_and_confirm_with_exact_token(self):
        self.assertTrue(self.bridge.scan(["user_temp"])["ok"])
        plan = self.await_stage("scanned")["report"]
        self.assertEqual(plan["files"], 1)
        self.assertTrue(self.path.exists())
        self.assertFalse(self.bridge.clean("bad-token", ["user_temp"], "CLEAN")["ok"])
        self.assertFalse(self.bridge.clean(plan["token"], ["user_temp"], "clean")["ok"])
        self.assertFalse(self.bridge.clean(plan["token"], ["browser"], "CLEAN")["ok"])
        self.assertTrue(self.path.exists())
        self.assertTrue(self.bridge.clean(plan["token"], ["user_temp"], "CLEAN")["ok"])
        data = self.await_stage("cleaned")
        self.assertEqual(data["report"]["deleted"], 1)
        self.assertFalse(self.path.exists())
        self.assertFalse(self.bridge.clean(plan["token"], ["user_temp"], "CLEAN")["ok"])

    def test_selection_invalidation_revokes_plan(self):
        self.bridge.scan(["user_temp"])
        plan = self.await_stage("scanned")["report"]
        self.assertTrue(self.bridge.invalidate()["ok"])
        self.assertFalse(self.bridge.clean(plan["token"], ["user_temp"], "CLEAN")["ok"])
        self.assertTrue(self.path.exists())

    def test_drive_result_distinguishes_missing_and_negative_change(self):
        result = Result(before={"C:": 200, "D:": 100, "E:": 50},
                        after={"C:": 230, "D:": 80, "F:": 90})
        report = self.bridge._result(result)
        rows = {r["drive"]: r for r in report["driveSpace"]}
        self.assertEqual(rows["C:"]["delta"], 30)
        self.assertEqual(rows["D:"]["delta"], -20)
        self.assertIsNone(rows["E:"]["after"])
        self.assertIsNone(rows["E:"]["delta"])
        self.assertIsNone(rows["F:"]["before"])
        self.assertIsNone(rows["F:"]["delta"])

    def test_review_is_paged_and_read_only(self):
        for index in range(112):
            (self.root / "temp" / f"review-{index:03d}.tmp").write_text("sample")
        time.sleep(.01)
        self.bridge.scan(["user_temp"])
        report = self.await_stage("scanned")["report"]
        token = report["token"]
        first = self.bridge.review_files(token, 1, "all", "")
        second = self.bridge.review_files(token, 2, "all", "")
        self.assertTrue(first["ok"])
        self.assertEqual(first["allFiles"], 113)
        self.assertEqual(len(first["items"]), 100)
        self.assertEqual(len(second["items"]), 13)
        paths = [item["path"] for item in first["items"] + second["items"]]
        self.assertEqual(len(set(paths)), 113)
        self.assertTrue(all(Path(path).exists() for path in paths))
        found = self.bridge.review_files(token, 1, "user_temp", "REVIEW-005")
        self.assertEqual(found["total"], 1)
        self.assertTrue(found["items"][0]["path"].endswith("review-005.tmp"))
        self.assertEqual(self.bridge.review_files(token, 999, "all", "")["page"], 2)
        self.assertNotIn("items", self.bridge.status()["report"])
        self.assertEqual(self.bridge.status()["stage"], "scanned")

    def test_review_rejects_bad_requests_and_stale_plan(self):
        self.bridge.scan(["user_temp"])
        token = self.await_stage("scanned")["report"]["token"]
        for args in (("invalid",1,"all",""), (token,0,"all",""),
                     (token,True,"all",""),(token,1,"C:/Users",""),
                     (token,1,"all","x"*201),(token,1,[],"")):
            self.assertFalse(self.bridge.review_files(*args)["ok"])
        self.bridge.invalidate()
        self.assertFalse(self.bridge.review_files(token,1,"all","")["ok"])
        self.assertTrue(self.path.exists())

    def test_review_recycle_bin_separate_and_open_is_token_scoped(self):
        self.bridge._platform.bins = [BinInfo("C:", 4, 400), BinInfo("D:",error="unavailable")]
        self.bridge._platform.open_recycle_bin = Mock()
        self.bridge.scan(["recycle"])
        token = self.await_stage("scanned")["report"]["token"]
        review = self.bridge.review_files(token)
        self.assertEqual(review["items"], [])
        self.assertEqual(review["bins"][0], {"drive":"C:","items":4,"bytes":400,"error":""})
        self.assertEqual(review["bins"][1]["error"], "unavailable")
        self.assertFalse(self.bridge.open_recycle_bin("wrong")["ok"])
        self.bridge._platform.open_recycle_bin.assert_not_called()
        self.assertTrue(self.bridge.open_recycle_bin(token)["ok"])
        self.bridge._platform.open_recycle_bin.assert_called_once_with()
        self.assertEqual(self.bridge._platform.empty_calls, [])
        self.bridge.invalidate()
        self.assertFalse(self.bridge.open_recycle_bin(token)["ok"])

    def test_result_reviewed_file_changed_is_counted_as_skipped(self):
        self.bridge.scan(["user_temp"])
        plan = self.await_stage("scanned")["report"]
        review = self.bridge.review_files(plan["token"])
        self.assertEqual(review["total"], 1)
        self.path.write_text("different content from reviewed file")
        self.assertTrue(self.bridge.clean(plan["token"], ["user_temp"], "CLEAN")["ok"])
        report = self.await_stage("cleaned")["report"]
        self.assertEqual(report["planned"], 1)
        self.assertEqual(report["skipped"], 1)
        self.assertEqual(report["deleted"], 0)
        self.assertEqual(report["notAttempted"], 0)
        self.assertTrue(self.path.exists())
        self.assertFalse(self.bridge.review_files(plan["token"])["ok"])

    def test_theme_api_strictly_allowlists_values(self):
        self.assertEqual(self.bridge.bootstrap()["theme"], "system")
        self.assertFalse(self.bridge.set_theme(["dark"])["ok"])
        self.assertFalse(self.bridge.set_theme("C:/Users")["ok"])
        self.assertTrue(self.bridge.set_theme("dark")["ok"])
        self.assertEqual(self.bridge.bootstrap()["theme"], "dark")


if __name__ == "__main__":
    unittest.main()
