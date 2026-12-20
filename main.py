"""Q-Clean's native Windows host with a local Chromium-based interface."""
from pathlib import Path
import os
import sys
import ctypes as ct

from qclean import __version__
from qclean.bridge import Bridge
from qclean.windows import WindowsPlatform
from qclean.settings import ThemeSettings


def show_error(message: str) -> None:
    if os.name == "nt":
        ct.windll.user32.MessageBoxW(None, message, "Q-Clean", 0x10)
    else:
        print(message, file=sys.stderr)


def main() -> int:
    if os.name != "nt":
        show_error("Q-Clean requires Windows 10 or 11.")
        return 1
    try:
        import webview
        platform = WindowsPlatform()
        local = os.environ.get("LOCALAPPDATA")
        settings = ThemeSettings(Path(local) / "Q-Clean" / "preferences.json" if local else None)
        bridge = Bridge(platform, settings)
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
        # Packaged local files only; never navigate to a remote page.
        window = webview.create_window(
            f"Q-Clean {__version__}", url=str(base / "web" / "index.html"),
            js_api=bridge, width=1160, height=830, min_size=(890, 590),
            frameless=True, easy_drag=False, shadow=True, background_color="#F0F1F3",
        )
        bridge._bind_window(window)
        webview.settings["ALLOW_DOWNLOADS"] = False
        webview.settings["ALLOW_FILE_URLS"] = False
        webview.start(gui="edgechromium", debug=False, private_mode=True, http_server=True)
        return 0
    except ImportError:
        show_error("Install the runtime dependencies first: python -m pip install -r requirements.txt")
        return 1
    except Exception as exc:
        show_error(f"Q-Clean could not start.\n\n{exc}\n\nMicrosoft Edge WebView2 Runtime is required.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
