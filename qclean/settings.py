"""One local preference, no cleanup selections or filesystem paths persisted."""
from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

THEMES = frozenset(("system", "light", "dark"))


class ThemeSettings:
    def __init__(self, path: Path | None):
        self.path = path
        self.value = "system"
        if path is not None:
            try:
                with path.open("r", encoding="utf-8") as f:
                    data = json.loads(f.read(4096))
                theme = data.get("theme") if isinstance(data, dict) else None
                if isinstance(theme, str) and theme in THEMES:
                    self.value = theme
            except (OSError, ValueError, UnicodeError):
                pass

    def get(self) -> str:
        return self.value

    def set(self, value: str) -> None:
        if not isinstance(value, str) or value not in THEMES:
            raise ValueError("Invalid theme")
        self.value = value
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Atomic replacement, no caller-provided filename.
        temp = None
        try:
            with NamedTemporaryFile("w", encoding="utf-8", dir=self.path.parent, delete=False) as f:
                temp = Path(f.name)
                json.dump({"theme": value}, f)
            os.replace(temp, self.path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
