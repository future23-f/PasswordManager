"""First-run (create vault) and unlock screens."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..crypto import DecryptionError, VaultFormatError
from ..vault import MIN_MASTER_LENGTH, Vault, backup_path

BULLET = "\u2022"


class _Screen(ttk.Frame):
    def __init__(self, app):
        super().__init__(app, padding=40)
        self.app = app
        self.box = ttk.Frame(self)
        self.box.place(relx=0.5, rely=0.42, anchor="center")
        self.error = ttk.Label(self.box, style="Error.TLabel", wraplength=420, justify="left")

    def _password_field(self, label: str) -> ttk.Entry:
        ttk.Label(self.box, text=label).pack(anchor="w", pady=(10, 2))
        e = ttk.Entry(self.box, show=BULLET, width=44)
        e.pack(fill="x")
        return e

    def _busy(self, button: ttk.Button, busy: bool, text: str) -> None:
        button.config(state="disabled" if busy else "normal", text=text)
        self.config(cursor="watch" if busy else "")


class CreateScreen(_Screen):
    def __init__(self, app):
        super().__init__(app)
        ttk.Label(self.box, text="Create your vault", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(
            self.box,
            wraplength=420,
            justify="left",
            text=(
                f"Choose a master password of at least {MIN_MASTER_LENGTH} characters. "
                "A few unrelated words make a strong, memorable one.\n\n"
                "There is no way to recover a forgotten master password. "
                "If you forget it, everything in the vault is lost."
            ),
        ).pack(anchor="w", pady=(6, 4))
        self.pw1 = self._password_field("Master password")
        self.pw2 = self._password_field("Type it again")
        self.error.pack(anchor="w", pady=(8, 0))
        self.button = ttk.Button(self.box, text="Create vault", command=self.submit)
        self.button.pack(anchor="e", pady=(12, 0))
        ttk.Label(self.box, text=f"Vault file: {app.vault_path}", style="Muted.TLabel").pack(
            anchor="w", pady=(16, 0)
        )
        self.pw2.bind("<Return>", lambda e: self.submit())
        self.pw1.focus_set()

    def submit(self) -> None:
        pw1, pw2 = self.pw1.get(), self.pw2.get()
        if len(pw1) < MIN_MASTER_LENGTH:
            self.error.config(text=f"Use at least {MIN_MASTER_LENGTH} characters.")
            return
        if pw1 != pw2:
            self.error.config(text="The two passwords don't match.")
            return
        self.error.config(text="")
        self._busy(self.button, True, "Creating…")
        path, n = self.app.vault_path, self.app.kdf_n
        self.pw1.delete(0, "end")
        self.pw2.delete(0, "end")
        self.app.run_in_background(
            lambda: Vault.create(path, pw1, kdf_n=n), self.app.on_unlocked, self._failed
        )

    def _failed(self, err: Exception) -> None:
        self._busy(self.button, False, "Create vault")
        self.error.config(text=f"Could not create the vault: {err}")


class UnlockScreen(_Screen):
    def __init__(self, app):
        super().__init__(app)
        ttk.Label(self.box, text="Unlock your vault", style="Heading.TLabel").pack(anchor="w")
        self.pw = self._password_field("Master password")
        self.error.pack(anchor="w", pady=(8, 0))
        self.button = ttk.Button(self.box, text="Unlock", command=self.submit)
        self.button.pack(anchor="e", pady=(12, 0))
        ttk.Label(self.box, text=f"Vault file: {app.vault_path}", style="Muted.TLabel").pack(
            anchor="w", pady=(16, 0)
        )
        self.pw.bind("<Return>", lambda e: self.submit())
        self.pw.focus_set()

    def submit(self) -> None:
        pw = self.pw.get()
        if not pw:
            return
        self.error.config(text="")
        self._busy(self.button, True, "Unlocking…")
        path = self.app.vault_path
        self.app.run_in_background(lambda: Vault.open(path, pw), self._opened, self._failed)

    def _opened(self, vault: Vault) -> None:
        self.pw.delete(0, "end")
        self.app.on_unlocked(vault)

    def _failed(self, err: Exception) -> None:
        self._busy(self.button, False, "Unlock")
        if isinstance(err, DecryptionError):
            msg = "Wrong master password, or the vault is damaged."
        elif isinstance(err, VaultFormatError):
            msg = f"The vault file can't be read: {err}"
            bak = backup_path(self.app.vault_path)
            if bak.exists():
                msg += (
                    f"\n\nA copy of the previous version is at:\n{bak}\n"
                    "Nothing has been overwritten. Close the app, keep a copy of both files, "
                    "then replace vault.pwm with the backup to try it."
                )
        else:
            msg = f"Could not open the vault: {err}"
        self.error.config(text=msg)
        self.pw.select_range(0, "end")
        self.pw.focus_set()
