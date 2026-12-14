"""Run with: python -m pwmanager"""

import sys


def main() -> None:
    if sys.platform == "win32":
        try:  # crisp text on high-DPI screens
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    from .gui.app import App

    App().mainloop()


if __name__ == "__main__":
    main()
