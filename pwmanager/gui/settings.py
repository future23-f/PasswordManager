"""Change the master password."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from ..crypto import DecryptionError
from ..vault import MIN_MASTER_LENGTH, WeakPasswordError

BULLET = "\u2022"


class ChangePasswordDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Change master password")
        self.transient(app)
        self.resizable(False, False)
        f = ttk.Frame(self, padding=16)
        f.pack(fill="both", expand=True)

        def field(label):
            ttk.Label(f, text=label).pack(anchor="w", pady=(8, 2))
            e = ttk.Entry(f, show=BULLET, width=40)
            e.pack(fill="x")
            return e

        self.current = field("Current master password")
        self.new1 = field(f"New master password (at least {MIN_MASTER_LENGTH} characters)")
        self.new2 = field("Type the new password again")
        self.error = ttk.Label(f, style="Error.TLabel", wraplength=360)
        self.error.pack(anchor="w", pady=(8, 0))
        buttons = ttk.Frame(f)
        buttons.pack(anchor="e", pady=(10, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="left", padx=(0, 6))
        self.ok = ttk.Button(buttons, text="Change", command=self.submit)
        self.ok.pack(side="left")
        self.bind("<Escape>", lambda e: self.destroy())
        self.new2.bind("<Return>", lambda e: self.submit())
        self.grab_set()
        self.current.focus_set()

    def submit(self) -> None:
        cur, n1, n2 = self.current.get(), self.new1.get(), self.new2.get()
        if len(n1) < MIN_MASTER_LENGTH:
            self.error.config(text=f"Use at least {MIN_MASTER_LENGTH} characters.")
            return
        if n1 != n2:
            self.error.config(text="The new passwords don't match.")
            return
        vault = self.app.vault
        if vault is None:
            self.destroy()
            return
        self.error.config(text="")
        self.ok.config(state="disabled", text="Working…")
        self.app.run_in_background(
            lambda: vault.prepare_master_change(cur, n1), self._prepared, self._failed
        )

    def _prepared(self, prepared) -> None:
        # Back on the UI thread. If the app locked meanwhile, this dialog is gone: do nothing.
        vault = self.app.vault
        if not self.winfo_exists() or vault is None:
            return
        try:
            vault.apply_master_change(prepared)
        except Exception as err:
            self._failed(err)
            return
        self.destroy()
        messagebox.showinfo("Master password changed", "Your new master password is now in use.", parent=self.app)

    def _failed(self, err: Exception) -> None:
        if not self.winfo_exists():
            return
        self.ok.config(state="normal", text="Change")
        if isinstance(err, DecryptionError):
            self.error.config(text="The current master password is wrong.")
        elif isinstance(err, WeakPasswordError):
            self.error.config(text=str(err))
        else:
            self.error.config(text=f"Could not save. Your master password is unchanged.\n{err}")
