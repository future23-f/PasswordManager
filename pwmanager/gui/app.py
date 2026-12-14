"""Main window: switches screens, auto-locks, runs slow work off the UI thread."""

from __future__ import annotations

import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from .. import config, crypto
from ..clipboard import SecureClipboard
from ..vault import Vault

CLIPBOARD_CLEAR_MS = 20_000


class App(tk.Tk):
    IDLE_LOCK_SECONDS = 5 * 60

    def __init__(self, vault_path: Path | None = None, kdf_n: int = crypto.DEFAULT_N):
        super().__init__()
        self.title("Password Manager")
        self.geometry("920x580")
        self.minsize(720, 440)
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Heading.TLabel", font=("Segoe UI", 16, "bold"))
        style.configure("Error.TLabel", foreground="#b00020")
        style.configure("Muted.TLabel", foreground="#555555")

        self.vault_path = Path(vault_path) if vault_path else config.vault_path()
        self.kdf_n = kdf_n
        self.vault: Vault | None = None
        self.clipboard = SecureClipboard(self)
        self.screen: ttk.Frame | None = None
        self._last_activity = time.monotonic()

        for seq in ("<KeyPress>", "<Button>", "<MouseWheel>", "<Motion>"):
            self.bind_all(seq, self._touch, add="+")
        self.bind("<Unmap>", self._on_unmap, add="+")
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(1000, self._idle_loop)
        self.show_start()

    # --- screens -------------------------------------------------------------

    def _set_screen(self, frame: ttk.Frame) -> None:
        if self.screen is not None:
            self.screen.destroy()
        self.screen = frame
        frame.pack(fill="both", expand=True)

    def show_start(self) -> None:
        from .unlock import CreateScreen, UnlockScreen

        self.config(menu="")
        if self.vault_path.exists():
            self._set_screen(UnlockScreen(self))
        else:
            self._set_screen(CreateScreen(self))

    def on_unlocked(self, vault: Vault) -> None:
        from .main_window import MainScreen

        self.vault = vault
        self._touch()
        self._set_screen(MainScreen(self))

    def lock(self) -> None:
        self.clipboard.clear_if_ours()
        for w in self.winfo_children():
            if isinstance(w, tk.Toplevel):
                w.destroy()
        if self.vault is not None:
            self.vault.lock()
        self.vault = None
        self.show_start()

    def copy_secret(self, text: str) -> None:
        self.clipboard.copy(text, clear_after_ms=CLIPBOARD_CLEAR_MS)

    # --- auto-lock -------------------------------------------------------------

    def _touch(self, _event=None) -> None:
        self._last_activity = time.monotonic()

    def _idle_check(self) -> None:
        if self.vault is not None and time.monotonic() - self._last_activity > self.IDLE_LOCK_SECONDS:
            self.lock()

    def _idle_loop(self) -> None:
        self._idle_check()
        self.after(1000, self._idle_loop)

    def _on_unmap(self, event) -> None:
        if event.widget is self and self.vault is not None and self.state() == "iconic":
            self.lock()

    def _on_close(self) -> None:
        self.clipboard.clear_if_ours()
        if self.vault is not None:
            self.vault.lock()
        self.destroy()

    # --- background work -------------------------------------------------------

    def run_in_background(self, work, on_done, on_error) -> None:
        """Run ``work()`` in a thread (scrypt takes ~0.5 s) and report back on the UI thread."""
        result: dict = {}

        def target():
            try:
                result["ok"] = work()
            except Exception as e:  # reported to the UI below
                result["err"] = e

        thread = threading.Thread(target=target, daemon=True)
        thread.start()

        def poll():
            if thread.is_alive():
                self.after(30, poll)
            elif "err" in result:
                on_error(result["err"])
            else:
                on_done(result["ok"])

        self.after(30, poll)
