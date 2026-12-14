"""Copy secrets to the clipboard and clear them again.

On Windows the text is written with the Win32 API together with the formats
that ask Windows not to keep it in clipboard history (Win+V) or sync it to the
cloud clipboard. We clear the clipboard later only if nobody has copied
anything else since (checked with the clipboard sequence number).

Elsewhere, Tk's clipboard is used and contents are compared instead.
"""

from __future__ import annotations

import sys
import time
import tkinter as tk


class SecureClipboard:
    def __init__(self, root: tk.Misc):
        self._root = root
        self._timer: str | None = None
        self._win = _WinClipboard() if sys.platform == "win32" else None
        self._marker: object = None  # (sequence number, text) on Windows, else the copied text

    def copy(self, text: str, clear_after_ms: int = 20_000) -> None:
        self._cancel_timer()
        if self._win is not None:
            self._marker = (self._win.set_text(text), text)
        else:
            self._root.clipboard_clear()
            self._root.clipboard_append(text)
            self._root.update()
            self._marker = text
        self._timer = self._root.after(clear_after_ms, self.clear_if_ours)

    def clear_if_ours(self) -> None:
        """Clear the clipboard if it still holds what we put there."""
        self._cancel_timer()
        marker, self._marker = self._marker, None
        if marker is None:
            return
        try:
            if self._win is not None:
                seq, text = marker
                # Unchanged since our copy, or a sync tool re-wrote the same secret: clear.
                if self._win.sequence_number() == seq or self._win.get_text() == text:
                    self._win.clear()
            else:
                try:
                    current = self._root.clipboard_get()
                except tk.TclError:
                    return
                if current == marker:
                    self._root.clipboard_clear()
                    self._root.update()
        except (OSError, tk.TclError):
            pass  # best effort: never crash the app over the clipboard

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            try:
                self._root.after_cancel(self._timer)
            except tk.TclError:
                pass
            self._timer = None


class _WinClipboard:
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        self._ct = ctypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        k = ctypes.WinDLL("kernel32", use_last_error=True)

        u.OpenClipboard.argtypes = [wintypes.HWND]
        u.OpenClipboard.restype = wintypes.BOOL
        u.CloseClipboard.argtypes = []
        u.CloseClipboard.restype = wintypes.BOOL
        u.EmptyClipboard.argtypes = []
        u.EmptyClipboard.restype = wintypes.BOOL
        u.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
        u.SetClipboardData.restype = wintypes.HANDLE
        u.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
        u.RegisterClipboardFormatW.restype = wintypes.UINT
        u.GetClipboardData.argtypes = [wintypes.UINT]
        u.GetClipboardData.restype = wintypes.HANDLE
        u.GetClipboardSequenceNumber.argtypes = []
        u.GetClipboardSequenceNumber.restype = wintypes.DWORD
        k.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        k.GlobalAlloc.restype = wintypes.HGLOBAL
        k.GlobalLock.argtypes = [wintypes.HGLOBAL]
        k.GlobalLock.restype = wintypes.LPVOID
        k.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        k.GlobalUnlock.restype = wintypes.BOOL
        k.GlobalFree.argtypes = [wintypes.HGLOBAL]
        k.GlobalFree.restype = wintypes.HGLOBAL

        self._u, self._k = u, k
        self._fmt_exclude = u.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing")
        self._fmt_history = u.RegisterClipboardFormatW("CanIncludeInClipboardHistory")
        self._fmt_cloud = u.RegisterClipboardFormatW("CanUploadToCloudClipboard")

    def sequence_number(self) -> int:
        return int(self._u.GetClipboardSequenceNumber())

    def set_text(self, text: str) -> int:
        self._open()
        try:
            if not self._u.EmptyClipboard():
                raise OSError("Could not empty the clipboard.")
            self._set(self.CF_UNICODETEXT, self._ct.create_unicode_buffer(text))
            zero = self._ct.c_uint32(0)
            for fmt in (self._fmt_exclude, self._fmt_history, self._fmt_cloud):
                if fmt:
                    self._set(fmt, zero)
        finally:
            self._u.CloseClipboard()
        return self.sequence_number()

    def get_text(self) -> str | None:
        self._open()
        try:
            handle = self._u.GetClipboardData(self.CF_UNICODETEXT)
            if not handle:
                return None
            ptr = self._k.GlobalLock(handle)
            if not ptr:
                return None
            try:
                return self._ct.wstring_at(ptr)
            finally:
                self._k.GlobalUnlock(handle)
        finally:
            self._u.CloseClipboard()

    def clear(self) -> None:
        self._open()
        try:
            self._u.EmptyClipboard()
        finally:
            self._u.CloseClipboard()

    def _open(self) -> None:
        for _ in range(20):  # another program may hold the clipboard briefly
            if self._u.OpenClipboard(None):
                return
            time.sleep(0.01)
        raise OSError("The clipboard is busy. Try again.")

    def _set(self, fmt: int, buf) -> None:
        size = self._ct.sizeof(buf)
        handle = self._k.GlobalAlloc(self.GMEM_MOVEABLE, size)
        if not handle:
            raise OSError("Out of memory.")
        ptr = self._k.GlobalLock(handle)
        if not ptr:
            self._k.GlobalFree(handle)
            raise OSError("Out of memory.")
        self._ct.memmove(ptr, self._ct.addressof(buf), size)
        self._k.GlobalUnlock(handle)
        if not self._u.SetClipboardData(fmt, handle):
            self._k.GlobalFree(handle)
            raise OSError("Could not write to the clipboard.")
