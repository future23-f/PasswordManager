"""Import from a browser CSV export: pick file, preview, import, offer to delete the file."""

from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from ..importer import UnsupportedFormatError, read_browser_csv, split_duplicates


def start_import(screen) -> None:
    app = screen.app
    name = filedialog.askopenfilename(
        parent=app,
        title="Choose your browser's password export",
        filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
    )
    if not name or app.vault is None:
        return
    path = Path(name)
    try:
        result = read_browser_csv(path)
    except UnsupportedFormatError as err:
        messagebox.showerror("Can't import this file", str(err), parent=app)
        return
    except UnicodeDecodeError:
        messagebox.showerror("Can't import this file", "The file isn't UTF-8 text.", parent=app)
        return
    except OSError as err:
        messagebox.showerror("Can't open the file", str(err), parent=app)
        return

    if not result.entries:
        messagebox.showinfo("Nothing to import", "No logins were found in this file.", parent=app)
        _offer_delete(app, path)
        return
    ImportPreview(screen, path, result)


class ImportPreview(tk.Toplevel):
    def __init__(self, screen, path: Path, result):
        app = screen.app
        super().__init__(app)
        self.screen, self.app, self.path = screen, app, path
        self.unique, self.dups = split_duplicates(result.entries, app.vault.entries)
        self.title("Import from browser")
        self.transient(app)
        self.resizable(False, False)

        f = ttk.Frame(self, padding=18)
        f.pack(fill="both", expand=True)
        total = len(result.entries)
        ttk.Label(f, text=f"Found {_n(total, 'login')}", style="Heading.TLabel").pack(anchor="w")
        lines = [f"From: {result.source} export ({path.name})"]
        if self.dups:
            d = len(self.dups)
            lines.append(
                f"{_n(d, 'login')} {'is' if d == 1 else 'are'} already in your vault or repeated "
                "in the file (same website and username)."
            )
        if result.skipped:
            lines.append(
                f"{_n(result.skipped, 'row')} had no username or password and will be skipped."
            )
        ttk.Label(f, text="\n".join(lines), wraplength=440, justify="left").pack(anchor="w", pady=(8, 8))

        self.mode = tk.StringVar(value="skip")
        if self.dups:
            ttk.Radiobutton(
                f, text=f"Skip duplicates (import {len(self.unique)})", variable=self.mode, value="skip"
            ).pack(anchor="w")
            ttk.Radiobutton(f, text=f"Import all {total}", variable=self.mode, value="all").pack(anchor="w")

        buttons = ttk.Frame(f)
        buttons.pack(anchor="e", pady=(14, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="Import", command=self.do_import).pack(side="left")
        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()

    def do_import(self) -> None:
        vault = self.app.vault
        if vault is None:
            self.destroy()
            return
        chosen = self.unique + (self.dups if self.mode.get() == "all" else [])
        try:
            if chosen:
                vault.add_many(chosen)
        except Exception as err:
            messagebox.showerror("Import failed", f"Nothing was imported.\n\n{err}", parent=self)
            return
        self.destroy()
        self.unique = self.dups = []
        self.screen.refresh()
        self.screen.flash(f"Imported {_n(len(chosen), 'login')}.")
        _offer_delete(self.app, self.path)


def _n(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _offer_delete(app, path: Path) -> None:
    if not path.exists():
        return
    delete = messagebox.askyesno(
        "Delete the export file?",
        f"{path}\n\nThis file holds your passwords unencrypted. Anyone or anything that can "
        "read it can read your passwords.\n\nDelete it now? (It will not go to the Recycle Bin.)",
        icon="warning",
        parent=app,
    )
    if delete:
        try:
            os.remove(path)
        except OSError as err:
            messagebox.showerror("Could not delete the file", f"{err}\n\nPlease delete it yourself.", parent=app)
            return
        messagebox.showinfo("Deleted", "The export file was deleted.", parent=app)
    else:
        messagebox.showinfo(
            "Remember to delete it",
            f"Please delete the export file yourself when you're done:\n{path}",
            parent=app,
        )
