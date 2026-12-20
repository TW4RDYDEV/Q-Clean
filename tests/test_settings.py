"""Theme preference storage tests, all under isolated temporary directories."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qclean.settings import ThemeSettings


class SettingsTests(unittest.TestCase):
    def test_round_trip(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "settings" / "preferences.json"
            settings = ThemeSettings(path)
            self.assertEqual(settings.get(), "system")
            settings.set("dark")
            self.assertEqual(ThemeSettings(path).get(), "dark")
            settings.set("light")
            self.assertEqual(ThemeSettings(path).get(), "light")

    def test_malformed_settings(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "preferences.json"
            for broken in ('oops', '[]', '{"theme": 42}', '{"theme": "invalid"}'):
                path.write_text(broken, encoding="utf-8")
                self.assertEqual(ThemeSettings(path).get(), "system")

    def test_invalid_theme_rejected(self):
        settings = ThemeSettings(None)
        for value in (None, [], {}, "C:/Users", "invalid"):
            with self.assertRaises(ValueError):
                settings.set(value)
        self.assertEqual(settings.get(), "system")
