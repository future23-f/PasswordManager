"""Entry list, search and details."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from ..vault import Entry
from .app import CLIPBOARD_CLEAR_MS

HIDDEN = "\u2022" * 10


class MainScreen(ttk.Frame):
    def __init__(self, app):
        super().__init__(app, padding=10)
        self.app = app
        self.selected_id: str | None = None
        self.show_password = False
        self._build_menu()

        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Label(top, text="Search").pack(side="left")
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.refresh())
        search = ttk.Entry(top, textvariable=self.search_var, width=36)
        search.pack(side="left", padx=(6, 12))
        ttk.Button(top, text="Lock", command=app.lock).pack(side="right")
        ttk.Button(top, text="Import…", command=self.import_from_browser).pack(side="right", padx=6)
        ttk.Button(top, text="Add", command=self.add_entry).pack(side="right")

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, pady=(10, 0))
        body.columnconfigure(0, weight=2, uniform="cols")
        body.columnconfigure(1, weight=3, uniform="cols")
        body.rowconfigure(0, weight=1)

        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky="nsew")
        self.tree = ttk.Treeview(left, columns=("title", "username"), show="headings", selectmode="browse")
        self.tree.heading("title", text="Title", anchor="w")
        self.tree.heading("username", text="Username", anchor="w")
        self.tree.column("title", width=160, minwidth=80, stretch=True)
        self.tree.column("username", width=140, minwidth=60, stretch=True)
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._on_select())
        self.tree.bind("<Double-1>", lambda e: self.edit_entry())
        self.tree.bind("<Delete>", lambda e: self.delete_entry())

        self.details = ttk.Frame(body, padding=(16, 0, 0, 0))
        self.details.grid(row=0, column=1, sticky="nsew")
        self._build_details()

        self.status = ttk.Label(self, style="Muted.TLabel")
        self.status.pack(fill="x", pady=(6, 0))
        self._status_timer: str | None = None

        # Replace (not add): a handler from a previous unlock would point at a destroyed widget.
        self.bind_all("<Control-f>", lambda e: search.focus_set())
        self.refresh()
        search.focus_set()

    # --- layout --------------------------------------------------------------

    def _build_menu(self) -> None:
        menu = tk.Menu(self.app)
        file = tk.Menu(menu, tearoff=False)
        file.add_command(label="Add entry", command=self.add_entry)
        file.add_command(label="Import from browser…", command=self.import_from_browser)
        file.add_separator()
        file.add_command(label="Change master password…", command=self.change_master_password)
        file.add_separator()
        file.add_command(label="Lock", command=self.app.lock)
        file.add_command(label="Exit", command=self.app._on_close)
        menu.add_cascade(label="File", menu=file)
        self.app.config(menu=menu)

    def _build_details(self) -> None:
        d = self.details
        d.columnconfigure(1, weight=1)
        self.v_title = tk.StringVar()
        self.v_user = tk.StringVar()
        self.v_pass = tk.StringVar()
        self.v_url = tk.StringVar()
        self.v_dates = tk.StringVar()

        ttk.Label(d, textvariable=self.v_title, style="Heading.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 12)
        )
        rows = [("Username", self.v_user), ("Password", self.v_pass), ("Website", self.v_url)]
        for i, (label, var) in enumerate(rows, start=1):
            ttk.Label(d, text=label, style="Muted.TLabel").grid(row=i, column=0, sticky="w", pady=4)
            ttk.Label(d, textvariable=var, wraplength=320).grid(row=i, column=1, sticky="w", padx=8)

        self.b_copy_user = ttk.Button(d, text="Copy", command=self.copy_username)
        self.b_copy_user.grid(row=1, column=2, sticky="e")
        pw_buttons = ttk.Frame(d)
        pw_buttons.grid(row=2, column=2, sticky="e")
        self.b_show = ttk.Button(pw_buttons, text="Show", width=6, command=self.toggle_show)
        self.b_show.pack(side="left", padx=(0, 4))
        self.b_copy_pass = ttk.Button(pw_buttons, text="Copy", command=self.copy_password)
        self.b_copy_pass.pack(side="left")

        ttk.Label(d, text="Notes", style="Muted.TLabel").grid(row=4, column=0, sticky="nw", pady=4)
        self.notes = tk.Text(
            d, height=8, wrap="word", relief="flat", font="TkDefaultFont",
            background=self.app.cget("background"),
        )
        self.notes.grid(row=4, column=1, columnspan=2, sticky="nsew", padx=8, pady=4)
        self.notes.config(state="disabled")
        d.rowconfigure(4, weight=1)
        ttk.Label(d, textvariable=self.v_dates, style="Muted.TLabel").grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(6, 0)
        )

        actions = ttk.Frame(d)
        actions.grid(row=6, column=0, columnspan=3, sticky="e", pady=(12, 0))
        self.b_edit = ttk.Button(actions, text="Edit", command=self.edit_entry)
        self.b_edit.pack(side="left", padx=(0, 6))
        self.b_delete = ttk.Button(actions, text="Delete", command=self.delete_entry)
        self.b_delete.pack(side="left")

    # --- data ----------------------------------------------------------------

    @property
    def vault(self):
        return self.app.vault

    def refresh(self) -> None:
        if self.vault is None:
            return
        entries = self.vault.search(self.search_var.get())
        self.tree.delete(*self.tree.get_children())
        for e in entries:
            self.tree.insert("", "end", iid=e.id, values=(e.title, e.username))
        if self.selected_id and self.tree.exists(self.selected_id):
            self.tree.selection_set(self.selected_id)
            self.tree.see(self.selected_id)
        else:
            self.selected_id = None
        self._show_details()
        total = len(self.vault.entries)
        shown = len(entries)
        self._default_status = f"{total} entries" if shown == total else f"{shown} of {total} entries"
        if self._status_timer is None:
            self.status.config(text=self._default_status)

    def _current(self) -> Entry | None:
        if self.selected_id is None or self.vault is None:
            return None
        try:
            return self.vault.get(self.selected_id)
        except KeyError:
            return None

    def _on_select(self) -> None:
        sel = self.tree.selection()
        new_id = sel[0] if sel else None
        if new_id != self.selected_id:
            self.show_password = False
        self.selected_id = new_id
        self._show_details()

    def _show_details(self) -> None:
        e = self._current()
        state = "normal" if e else "disabled"
        for b in (self.b_copy_user, self.b_copy_pass, self.b_show, self.b_edit, self.b_delete):
            b.config(state=state)
        self.notes.config(state="normal")
        self.notes.delete("1.0", "end")
        if e is None:
            for v in (self.v_title, self.v_user, self.v_pass, self.v_url, self.v_dates):
                v.set("")
            self.v_title.set("No entry selected")
        else:
            self.v_title.set(e.title)
            self.v_user.set(e.username)
            self.v_pass.set(e.password if self.show_password else (HIDDEN if e.password else ""))
            self.v_url.set(e.url)
            self.v_dates.set(f"Created {e.created[:10]}   ·   Updated {e.updated[:10]}")
            self.notes.insert("1.0", e.notes)
            if not e.username:
                self.b_copy_user.config(state="disabled")
            if not e.password:
                self.b_copy_pass.config(state="disabled")
                self.b_show.config(state="disabled")
        self.b_show.config(text="Hide" if self.show_password else "Show")
        self.notes.config(state="disabled")

    def flash(self, text: str, ms: int = 4000) -> None:
        if self._status_timer is not None:
            self.after_cancel(self._status_timer)
        self.status.config(text=text)

        def reset():
            self._status_timer = None
            self.status.config(text=self._default_status)

        self._status_timer = self.after(ms, reset)

    # --- actions -------------------------------------------------------------

    def toggle_show(self) -> None:
        self.show_password = not self.show_password
        self._show_details()

    def _copy(self, value: str, what: str) -> None:
        try:
            self.app.copy_secret(value)
        except OSError as err:
            messagebox.showerror("Clipboard", str(err), parent=self)
            return
        self.flash(f"{what} copied. The clipboard clears in {CLIPBOARD_CLEAR_MS // 1000} seconds.")

    def copy_username(self) -> None:
        e = self._current()
        if e and e.username:
            self._copy(e.username, "Username")

    def copy_password(self) -> None:
        e = self._current()
        if e and e.password:
            self._copy(e.password, "Password")

    def _save(self, action, success: str) -> bool:
        try:
            action()
        except Exception as err:
            messagebox.showerror("Could not save", f"Nothing was changed.\n\n{err}", parent=self)
            return False
        self.refresh()
        self.flash(success)
        return True

    def add_entry(self) -> None:
        from .entry_dialog import EntryDialog

        def on_save(entry: Entry) -> bool:
            ok = self._save(lambda: self.vault.add(entry), f"Added “{entry.title}”.")
            if ok:
                self.search_var.set("")
                self.selected_id = entry.id
                self.refresh()
            return ok

        EntryDialog(self.app, None, on_save)

    def edit_entry(self) -> None:
        from .entry_dialog import EntryDialog

        e = self._current()
        if e is None:
            return
        EntryDialog(
            self.app, e, lambda entry: self._save(lambda: self.vault.update(entry), f"Saved “{entry.title}”.")
        )

    def delete_entry(self) -> None:
        e = self._current()
        if e is None:
            return
        if messagebox.askyesno("Delete entry", f"Delete “{e.title}”? This can't be undone.", parent=self):
            self._save(lambda: self.vault.delete(e.id), f"Deleted “{e.title}”.")

    def change_master_password(self) -> None:
        from .settings import ChangePasswordDialog

        ChangePasswordDialog(self.app)

    def import_from_browser(self) -> None:
        from .import_dialog import start_import

        start_import(self)
