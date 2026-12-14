import os
from pathlib import Path

import pytest

from conftest import FAST_N, MASTER
from pwmanager import config
from pwmanager.crypto import DecryptionError, VaultFormatError, read_header
from pwmanager.vault import (
    Entry,
    Vault,
    VaultExistsError,
    WeakPasswordError,
    backup_path,
)


def make(path):
    return Vault.create(path, MASTER, kdf_n=FAST_N)


def test_vault_path_env_override(vault_path):
    assert config.vault_path() == vault_path


def test_vault_path_default(monkeypatch):
    monkeypatch.delenv("PWMANAGER_VAULT")
    assert config.vault_path() == Path.home() / ".pwmanager" / "vault.pwm"


def test_create_and_open(vault_path):
    make(vault_path)
    assert vault_path.exists()
    v = Vault.open(vault_path, MASTER)
    assert v.entries == []


def test_create_refuses_existing(vault_path):
    make(vault_path)
    with pytest.raises(VaultExistsError):
        make(vault_path)


def test_short_master_rejected(vault_path):
    with pytest.raises(WeakPasswordError):
        Vault.create(vault_path, "short123456", kdf_n=FAST_N)  # 11 chars
    assert not vault_path.exists()
    Vault.create(vault_path, "x" * 12, kdf_n=FAST_N)  # 12 is enough


def test_wrong_password(vault_path):
    make(vault_path)
    with pytest.raises(DecryptionError):
        Vault.open(vault_path, "not the right password")


def test_add_edit_delete_persist(vault_path):
    v = make(vault_path)
    e = Entry.new("GitHub", username="me", password="pw1", url="https://github.com", notes="n")
    v.add(e)
    assert [x.title for x in Vault.open(vault_path, MASTER).entries] == ["GitHub"]

    e2 = Entry.from_dict(e.to_dict())
    e2.password = "pw2"
    v.update(e2)
    loaded = Vault.open(vault_path, MASTER).entries[0]
    assert loaded.password == "pw2" and loaded.username == "me" and loaded.notes == "n"

    v.delete(e.id)
    assert Vault.open(vault_path, MASTER).entries == []


def test_update_sets_updated_timestamp(vault_path):
    v = make(vault_path)
    e = Entry.new("A", created="2020-01-01T00:00:00+00:00")
    v.add(e)
    e2 = Entry.from_dict(e.to_dict())
    e2.title = "B"
    v.update(e2)
    got = Vault.open(vault_path, MASTER).entries[0]
    assert got.created == "2020-01-01T00:00:00+00:00"
    assert got.updated > "2020"
    assert got.updated != e.updated or got.updated >= e.updated


def test_update_unknown_id_raises(vault_path):
    v = make(vault_path)
    with pytest.raises(KeyError):
        v.update(Entry.new("ghost"))


def test_entry_requires_title():
    with pytest.raises(ValueError):
        Entry.new("   ")


def test_change_master_password(vault_path):
    v = make(vault_path)
    v.add(Entry.new("A", password="p"))
    salt_before = read_header(vault_path.read_bytes()).salt
    with pytest.raises(DecryptionError):
        v.change_master_password("wrong current password", "a brand new password")
    with pytest.raises(WeakPasswordError):
        v.change_master_password(MASTER, "short")
    v.change_master_password(MASTER, "a brand new password")
    assert read_header(vault_path.read_bytes()).salt != salt_before
    with pytest.raises(DecryptionError):
        Vault.open(vault_path, MASTER)
    assert Vault.open(vault_path, "a brand new password").entries[0].password == "p"


def test_backup_created_on_second_save(vault_path):
    v = make(vault_path)
    assert not backup_path(vault_path).exists()
    first = vault_path.read_bytes()
    v.add(Entry.new("A"))
    assert backup_path(vault_path).read_bytes() == first


def test_failed_save_leaves_vault_untouched(vault_path, monkeypatch):
    v = make(vault_path)
    v.add(Entry.new("A"))
    before = vault_path.read_bytes()

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        v.add(Entry.new("B"))
    assert vault_path.read_bytes() == before
    assert [e.title for e in v.entries] == ["A"]
    assert not vault_path.with_name("vault.pwm.tmp").exists()

    with pytest.raises(OSError):
        v.delete(v.entries[0].id)
    assert [e.title for e in v.entries] == ["A"]


def test_add_many_single_save(vault_path, monkeypatch):
    v = make(vault_path)
    calls = []
    real = v.save
    monkeypatch.setattr(v, "save", lambda: (calls.append(1), real())[1])
    v.add_many([Entry.new("A"), Entry.new("B"), Entry.new("C")])
    assert len(calls) == 1
    assert len(Vault.open(vault_path, MASTER).entries) == 3


def test_search_and_sort(vault_path):
    v = make(vault_path)
    v.add_many([
        Entry.new("zeta", username="bob"),
        Entry.new("Alpha", url="https://example.com"),
        Entry.new("beta", username="ALICE"),
    ])
    assert [e.title for e in v.search("")] == ["Alpha", "beta", "zeta"]
    assert [e.title for e in v.search("alice")] == ["beta"]
    assert [e.title for e in v.search("EXAMPLE")] == ["Alpha"]
    assert v.search("nothing-matches") == []


def test_unicode_round_trip(vault_path):
    pw = "pässwörd-Пароль-🔐-long"
    v = Vault.create(vault_path, pw, kdf_n=FAST_N)
    v.add(Entry.new("Café ☕", username="José", password="密码🔑", notes="línea\nдва"))
    got = Vault.open(vault_path, pw).entries[0]
    assert (got.title, got.username, got.password, got.notes) == ("Café ☕", "José", "密码🔑", "línea\nдва")


def test_create_makes_parent_folder(tmp_path):
    path = tmp_path / "does" / "not" / "exist" / "vault.pwm"
    make(path)
    assert path.exists()


def test_save_overwrites_stale_tmp(vault_path):
    v = make(vault_path)
    vault_path.with_name("vault.pwm.tmp").write_bytes(b"leftover from a crash")
    v.add(Entry.new("A"))
    assert Vault.open(vault_path, MASTER).entries[0].title == "A"
    assert not vault_path.with_name("vault.pwm.tmp").exists()


def test_open_malformed_raises_format_error(vault_path):
    vault_path.write_bytes(b"\x00garbage")
    with pytest.raises(VaultFormatError):
        Vault.open(vault_path, MASTER)


def test_lock_drops_secrets(vault_path):
    v = make(vault_path)
    v.add(Entry.new("A", password="p"))
    v.lock()
    assert v.entries == []
    assert v.is_locked
    with pytest.raises(RuntimeError):
        v.add(Entry.new("B"))


def test_prepare_master_change_has_no_side_effects(vault_path):
    v = make(vault_path)
    v.add(Entry.new("A"))
    before = vault_path.read_bytes()
    prepared = v.prepare_master_change(MASTER, "a brand new password")
    assert vault_path.read_bytes() == before
    with pytest.raises(DecryptionError):
        v.prepare_master_change("wrong current password", "a brand new password")
    v.apply_master_change(prepared)
    assert Vault.open(vault_path, "a brand new password").entries[0].title == "A"


def test_apply_master_change_after_lock_refuses(vault_path):
    v = make(vault_path)
    v.add(Entry.new("A"))
    prepared = v.prepare_master_change(MASTER, "a brand new password")
    v.lock()
    with pytest.raises(RuntimeError):
        v.apply_master_change(prepared)
    assert Vault.open(vault_path, MASTER).entries[0].title == "A"
