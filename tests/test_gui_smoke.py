import tkinter as tk

import pytest

from conftest import FAST_N, MASTER
from pwmanager.vault import Entry, Vault


@pytest.fixture
def app(vault_path):
    from pwmanager.gui.app import App
    try:
        a = App(vault_path=vault_path, kdf_n=FAST_N)
    except tk.TclError:
        pytest.skip("no display")
    a.withdraw()
    yield a
    a.destroy()


def test_first_run_shows_create_then_main_then_lock(app, vault_path):
    from pwmanager.gui.main_window import MainScreen
    from pwmanager.gui.unlock import CreateScreen, UnlockScreen

    assert isinstance(app.screen, CreateScreen)
    v = Vault.create(vault_path, MASTER, kdf_n=FAST_N)
    v.add(Entry.new("GitHub", username="alice", password="pw"))
    app.on_unlocked(v)
    assert isinstance(app.screen, MainScreen)
    assert app.screen.tree.get_children() == (v.entries[0].id,)

    app.screen.search_var.set("nomatch")
    app.update()
    assert app.screen.tree.get_children() == ()

    app.lock()
    assert app.vault is None
    assert v.is_locked
    assert isinstance(app.screen, UnlockScreen)


def test_idle_lock(app, vault_path):
    v = Vault.create(vault_path, MASTER, kdf_n=FAST_N)
    app.on_unlocked(v)
    app._last_activity -= app.IDLE_LOCK_SECONDS + 1
    app._idle_check()
    assert app.vault is None


def test_ctrl_f_after_relock_does_not_error(app, vault_path):
    errors = []
    app.report_callback_exception = lambda *exc: errors.append(exc)
    v = Vault.create(vault_path, MASTER, kdf_n=FAST_N)
    app.on_unlocked(v)
    app.lock()
    app.on_unlocked(Vault.open(vault_path, MASTER))
    app.deiconify()
    app.update()
    app.screen.tree.focus_force()
    app.update()
    app.screen.tree.event_generate("<Control-f>", when="now")
    app.update()
    app.withdraw()
    assert errors == []
