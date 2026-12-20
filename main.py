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


def create_window(webview, bridge, base: Path):
    """Use the native resizable Windows frame, rather than simulated dragging."""
    return webview.create_window(
        f"Q-Clean {__version__}", url=str(base / "web" / "index.html"),
        js_api=bridge, width=1160, height=830, min_size=(400, 380),
        frameless=False, resizable=True, easy_drag=False,
        shadow=True, background_color="#F0F1F3",
    )


def enable_system_caption_theme(window) -> None:
    """Allow the Windows 11 title bar to follow the system theme, if supported."""
    try:
        hwnd = window.native.Handle.ToInt64()
        set_attribute = ct.windll.dwmapi.DwmSetWindowAttribute
        set_attribute.argtypes = (ct.c_void_p, ct.c_uint, ct.c_void_p, ct.c_uint)
        set_attribute.restype = ct.c_long
        enabled = ct.c_int(1)
        # DWMWA_USE_IMMERSIVE_DARK_MODE; unsupported systems keep their default.
        set_attribute(hwnd, 20, ct.byref(enabled), ct.sizeof(enabled))
    except (AttributeError, OSError, TypeError, ValueError):
        pass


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
        window = create_window(webview, bridge, base)
        window.events.shown += lambda: enable_system_caption_theme(window)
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
