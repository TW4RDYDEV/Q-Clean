"""Contracts for the native host and safe native-window closing."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock

from main import create_window
from qclean.bridge import Bridge
from qclean import __version__


class NativeWindowTests(TestCase):
    def test_native_resizable_frame(self):
        webview = MagicMock()
        bridge = MagicMock()
        base = Path("app")
        result = create_window(webview, bridge, base)
        self.assertIs(result, webview.create_window.return_value)
        args, kwargs = webview.create_window.call_args
        self.assertEqual(args[0], f"Q-Clean {__version__}")
        self.assertEqual(kwargs["url"], str(base / "web" / "index.html"))
        self.assertTrue(kwargs["resizable"])
        self.assertFalse(kwargs["frameless"])
        self.assertFalse(kwargs["easy_drag"])
        self.assertLessEqual(kwargs["min_size"][0], 400)
        self.assertLessEqual(kwargs["min_size"][1], 380)

    def test_native_close_during_cleanup_requests_stop(self):
        bridge = Bridge(MagicMock())
        bridge._stage = "cleaning"
        self.assertFalse(bridge._on_closing())
        self.assertTrue(bridge._cancel.is_set())
        self.assertEqual(bridge._stage, "stopping")
        self.assertFalse(bridge._on_closing())
        bridge._stage = "clean_cancelled"
        self.assertTrue(bridge._on_closing())
