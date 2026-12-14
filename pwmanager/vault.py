"""The vault: a list of entries, encrypted into one file."""

from __future__ import annotations

import copy
import hmac
import json
import os
import shutil
import uuid
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path

from . import crypto
from .crypto import KdfParams

MIN_MASTER_LENGTH = 12


class WeakPasswordError(ValueError):
    pass


class VaultExistsError(Exception):
    pass


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def backup_path(path: Path) -> Path:
    return path.with_name(path.name + ".bak")


def _tmp_path(path: Path) -> Path:
    return path.with_name(path.name + ".tmp")


def check_master_password(password: str) -> None:
    if len(password) < MIN_MASTER_LENGTH:
        raise WeakPasswordError(
            f"The master password must be at least {MIN_MASTER_LENGTH} characters."
        )


@dataclass
class Entry:
    title: str
    username: str = ""
    password: str = ""
    url: str = ""
    notes: str = ""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created: str = field(default_factory=now_iso)
    updated: str = field(default_factory=now_iso)

    @classmethod
    def new(
        cls,
        title: str,
        username: str = "",
        password: str = "",
        url: str = "",
        notes: str = "",
        created: str | None = None,
    ) -> "Entry":
        title = title.strip()
        if not title:
            raise ValueError("Title is required.")
        e = cls(title=title, username=username, password=password, url=url, notes=notes)
        if created:
            e.created = created
        return e

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Entry":
        known = {f.name for f in fields(cls)}
        values = {k: v for k, v in d.items() if k in known}
        for k, v in values.items():
            if not isinstance(v, str):
                raise crypto.VaultFormatError(f"Vault entry field {k!r} is not text.")
        if "title" not in values:
            raise crypto.VaultFormatError("Vault entry has no title.")
        return cls(**values)


class Vault:
    """An unlocked vault. Every change is saved to disk immediately."""

    def __init__(self, path: Path, key: bytes, params: KdfParams, entries: list[Entry]):
        self.path = Path(path)
        self._key: bytes | None = key
        self._params = params
        self._entries: list[Entry] = entries

    # --- opening -----------------------------------------------------------

    @classmethod
    def create(cls, path: Path, master_password: str, kdf_n: int = crypto.DEFAULT_N) -> "Vault":
        path = Path(path)
        check_master_password(master_password)
        if path.exists():
            raise VaultExistsError(f"A vault already exists at {path}.")
        params = KdfParams.new(n=kdf_n)
        vault = cls(path, crypto.derive_key(master_password, params), params, [])
        vault.save()
        return vault

    @classmethod
    def open(cls, path: Path, master_password: str) -> "Vault":
        path = Path(path)
        data = path.read_bytes()
        params = crypto.read_header(data)
        key = crypto.derive_key(master_password, params)
        plaintext = crypto.decrypt_vault(data, key)
        try:
            doc = json.loads(plaintext.decode("utf-8"))
            raw_entries = doc["entries"]
            if not isinstance(raw_entries, list):
                raise TypeError
            entries = [Entry.from_dict(d) for d in raw_entries]
        except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, AttributeError):
            raise crypto.VaultFormatError("Vault contents are damaged.") from None
        return cls(path, key, params, entries)

    # --- state -------------------------------------------------------------

    @property
    def is_locked(self) -> bool:
        return self._key is None

    @property
    def entries(self) -> list[Entry]:
        return list(self._entries)

    def lock(self) -> None:
        """Forget the key and entries. (Python cannot wipe memory; see README.)"""
        self._key = None
        self._entries = []

    def _require_unlocked(self) -> bytes:
        if self._key is None:
            raise RuntimeError("Vault is locked.")
        return self._key

    def search(self, query: str) -> list[Entry]:
        q = query.strip().casefold()
        found = [
            e
            for e in self._entries
            if not q
            or q in e.title.casefold()
            or q in e.username.casefold()
            or q in e.url.casefold()
        ]
        return sorted(found, key=lambda e: e.title.casefold())

    def get(self, entry_id: str) -> Entry:
        for e in self._entries:
            if e.id == entry_id:
                return e
        raise KeyError(entry_id)

    # --- changes (each saves once, and rolls back memory if saving fails) ---

    def _change(self, mutate) -> None:
        self._require_unlocked()
        snapshot = copy.deepcopy(self._entries)
        try:
            mutate()
            self.save()
        except BaseException:
            self._entries = snapshot
            raise

    def add(self, entry: Entry) -> None:
        self._change(lambda: self._entries.append(entry))

    def add_many(self, entries: list[Entry]) -> None:
        self._change(lambda: self._entries.extend(entries))

    def update(self, entry: Entry) -> None:
        def mutate():
            for i, e in enumerate(self._entries):
                if e.id == entry.id:
                    entry.updated = now_iso()
                    self._entries[i] = entry
                    return
            raise KeyError(entry.id)

        self._change(mutate)

    def delete(self, entry_id: str) -> None:
        def mutate():
            before = len(self._entries)
            self._entries = [e for e in self._entries if e.id != entry_id]
            if len(self._entries) == before:
                raise KeyError(entry_id)

        self._change(mutate)

    def prepare_master_change(self, current: str, new: str) -> tuple[KdfParams, bytes]:
        """Slow part (two scrypt runs). Changes nothing; safe to run off the UI thread."""
        key, params = self._require_unlocked(), self._params
        if not hmac.compare_digest(crypto.derive_key(current, params), key):
            raise crypto.DecryptionError("The current master password is wrong.")
        check_master_password(new)
        new_params = KdfParams.new(n=params.n)
        return new_params, crypto.derive_key(new, new_params)

    def apply_master_change(self, prepared: tuple[KdfParams, bytes]) -> None:
        """Fast part: re-encrypt with the new key and save. Refuses if locked meanwhile."""
        self._require_unlocked()
        old_key, old_params = self._key, self._params
        self._params, self._key = prepared
        try:
            self.save()
        except BaseException:
            self._key, self._params = old_key, old_params
            raise

    def change_master_password(self, current: str, new: str) -> None:
        self.apply_master_change(self.prepare_master_change(current, new))

    # --- saving ------------------------------------------------------------

    def save(self) -> None:
        """Encrypt and write atomically: tmp file + fsync, keep .bak, then replace."""
        key = self._require_unlocked()
        plaintext = json.dumps(
            {"entries": [e.to_dict() for e in self._entries]}, ensure_ascii=False
        ).encode("utf-8")
        data = crypto.encrypt_vault(key, self._params, plaintext)

        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = _tmp_path(self.path)
        try:
            with open(tmp, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            if self.path.exists():
                shutil.copy2(self.path, backup_path(self.path))
            os.replace(tmp, self.path)
        except BaseException:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise
