"""Add / edit an entry, with the password generator."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..generator import DEFAULT_LENGTH, MAX_LENGTH, MIN_LENGTH, generate_password
from ..vault import Entry

BULLET = "\u2022"


class EntryDialog(tk.Toplevel):
    def __init__(self, app, entry: Entry | None, on_save):
        super().__init__(app)
        self.app = app
        self.original = entry
        self.on_save = on_save
        self.title("Edit entry" if entry else "Add entry")
        self.transient(app)
        self.resizable(True, False)

        f = ttk.Frame(self, padding=16)
        f.pack(fill="both", expand=True)
        f.columnconfigure(1, weight=1)

        self.title_var = tk.StringVar(value=entry.title if entry else "")
        self.user_var = tk.StringVar(value=entry.username if entry else "")
        self.pass_var = tk.StringVar(value=entry.password if entry else "")
        self.url_var = tk.StringVar(value=entry.url if entry else "")

        def row(r, label, widget):
            ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", pady=4, padx=(0, 10))
            widget.grid(row=r, column=1, sticky="ew", pady=4)

        self.title_entry = ttk.Entry(f, textvariable=self.title_var, width=44)
        row(0, "Title *", self.title_entry)
        row(1, "Username", ttk.Entry(f, textvariable=self.user_var))

        pw = ttk.Frame(f)
        pw.columnconfigure(0, weight=1)
        self.pass_entry = ttk.Entry(pw, textvariable=self.pass_var, show=BULLET)
        self.pass_entry.grid(row=0, column=0, sticky="ew")
        self.show_btn = ttk.Button(pw, text="Show", width=6, command=self.toggle_show)
        self.show_btn.grid(row=0, column=1, padx=(6, 0))
        row(2, "Password", pw)

        gen = ttk.LabelFrame(f, text="Generate a password", padding=8)
        gen.grid(row=3, column=1, sticky="ew", pady=(2, 6))
        self.len_var = tk.IntVar(value=DEFAULT_LENGTH)
        self.sets = {k: tk.BooleanVar(value=True) for k in ("upper", "lower", "digits", "symbols")}
        ttk.Label(gen, text="Length").grid(row=0, column=0, sticky="w")
        ttk.Spinbox(gen, from_=MIN_LENGTH, to=MAX_LENGTH, textvariable=self.len_var, width=5).grid(
            row=0, column=1, sticky="w", padx=(4, 12)
        )
        labels = {"upper": "A–Z", "lower": "a–z", "digits": "0–9", "symbols": "!@#"}
        for i, (k, var) in enumerate(self.sets.items()):
            ttk.Checkbutton(gen, text=labels[k], variable=var).grid(row=0, column=2 + i, padx=4)
        ttk.Button(gen, text="Generate", command=self.generate).grid(row=0, column=6, padx=(12, 0))

        row(4, "Website", ttk.Entry(f, textvariable=self.url_var))
        ttk.Label(f, text="Notes").grid(row=5, column=0, sticky="nw", pady=4)
        self.notes = tk.Text(f, height=5, width=44, wrap="word", font="TkDefaultFont")
        self.notes.grid(row=5, column=1, sticky="ew", pady=4)
        if entry:
            self.notes.insert("1.0", entry.notes)

        self.error = ttk.Label(f, style="Error.TLabel")
        self.error.grid(row=6, column=0, columnspan=2, sticky="w")
        buttons = ttk.Frame(f)
        buttons.grid(row=7, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="Save", command=self.save).pack(side="left")

        self.bind("<Escape>", lambda e: self.destroy())
        self.grab_set()
        self.title_entry.focus_set()

    def toggle_show(self) -> None:
        hidden = self.pass_entry.cget("show") != ""
        self.pass_entry.config(show="" if hidden else BULLET)
        self.show_btn.config(text="Hide" if hidden else "Show")

    def generate(self) -> None:
        try:
            length = int(self.len_var.get())
            pw = generate_password(length, **{k: v.get() for k, v in self.sets.items()})
        except (ValueError, tk.TclError) as err:
            msg = str(err) if isinstance(err, ValueError) and str(err) else (
                f"Length must be between {MIN_LENGTH} and {MAX_LENGTH}."
            )
            self.error.config(text=msg)
            return
        self.error.config(text="")
        self.pass_var.set(pw)

    def save(self) -> None:
        title = self.title_var.get().strip()
        if not title:
            self.error.config(text="Title is required.")
            self.title_entry.focus_set()
            return
        notes = self.notes.get("1.0", "end-1c")
        if self.original is None:
            entry = Entry.new(title, self.user_var.get(), self.pass_var.get(), self.url_var.get().strip(), notes)
        else:
            entry = Entry.from_dict(self.original.to_dict())
            entry.title = title
            entry.username = self.user_var.get()
            entry.password = self.pass_var.get()
            entry.url = self.url_var.get().strip()
            entry.notes = notes
        if self.on_save(entry):
            self.destroy()
