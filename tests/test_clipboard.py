import sys
import time
import tkinter as tk

import pytest

from pwmanager.clipboard import SecureClipboard


@pytest.fixture
def root():
    try:
        r = tk.Tk()
    except tk.TclError as err:
        pytest.skip(f"no display: {err}")
    r.withdraw()
    yield r
    r.destroy()


def _read(root):
    # Another program (e.g. Phone Link) may hold the clipboard open for a moment: retry.
    for _ in range(50):
        try:
            return root.clipboard_get()
        except tk.TclError:
            time.sleep(0.01)
    return None


def test_copy_and_clear(root):
    cb = SecureClipboard(root)
    cb.copy("s3cret-✓", clear_after_ms=60_000)
    assert _read(root) == "s3cret-✓"
    cb.clear_if_ours()
    # Our secret must be gone. (Clipboard tools such as Phone Link may restore older text.)
    assert _read(root) != "s3cret-✓"


def test_does_not_clear_foreign_copy(root):
    cb = SecureClipboard(root)
    cb.copy("s3cret", clear_after_ms=60_000)
    root.clipboard_clear()
    root.clipboard_append("something the user copied later")
    root.update()
    cb.clear_if_ours()
    assert _read(root) == "something the user copied later"


def test_auto_clear_timer(root):
    cb = SecureClipboard(root)
    cb.copy("short-lived", clear_after_ms=50)
    root.after(300, root.quit)
    root.mainloop()
    assert _read(root) != "short-lived"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows clipboard history flags")
def test_windows_history_exclusion_formats_set(root):
    import ctypes
    cb = SecureClipboard(root)
    cb.copy("hidden", clear_after_ms=60_000)
    user32 = ctypes.WinDLL("user32")
    user32.RegisterClipboardFormatW.argtypes = [ctypes.c_wchar_p]
    fmt = user32.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing")
    assert user32.IsClipboardFormatAvailable(fmt)
    cb.clear_if_ours()


@pytest.mark.skipif(sys.platform != "win32", reason="sequence-number path is Windows-only")
def test_clears_when_a_tool_rewrites_the_same_secret(root):
    cb = SecureClipboard(root)
    cb.copy("re-synced-secret", clear_after_ms=60_000)
    # A clipboard-sync tool writes the same text again: sequence number changes.
    cb._win.set_text("re-synced-secret")
    cb.clear_if_ours()
    assert _read(root) != "re-synced-secret"
