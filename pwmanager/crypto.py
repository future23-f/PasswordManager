"""Key derivation and vault encryption.

File format (UTF-8 JSON):

    {
      "format": "pwmanager-vault",
      "version": 1,
      "kdf": {"name": "scrypt", "n": ..., "r": ..., "p": ..., "salt": "<b64>"},
      "cipher": {"name": "AES-256-GCM", "nonce": "<b64>"},
      "ciphertext": "<b64>"
    }

The canonical JSON of ``format``, ``version`` and ``kdf`` is authenticated as
GCM associated data, so any change to the header is detected on decryption.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

FORMAT_NAME = "pwmanager-vault"
FORMAT_VERSION = 1
DEFAULT_N = 2**17
DEFAULT_R = 8
DEFAULT_P = 1
SALT_BYTES = 16
NONCE_BYTES = 12
KEY_BYTES = 32

# Upper bounds stop a crafted header from making scrypt use absurd memory/CPU.
_MAX_N = 2**22
_MAX_R = 32
_MAX_P = 16


class VaultFormatError(Exception):
    """The file is not a readable vault (damaged, truncated or not a vault)."""


class DecryptionError(Exception):
    """Wrong master password, or the vault contents were modified."""


@dataclass(frozen=True)
class KdfParams:
    n: int
    r: int
    p: int
    salt: bytes

    @classmethod
    def new(cls, n: int = DEFAULT_N) -> "KdfParams":
        return cls(n=n, r=DEFAULT_R, p=DEFAULT_P, salt=os.urandom(SALT_BYTES))

    def to_dict(self) -> dict:
        return {
            "name": "scrypt",
            "n": self.n,
            "r": self.r,
            "p": self.p,
            "salt": _b64e(self.salt),
        }


def derive_key(password: str, params: KdfParams) -> bytes:
    kdf = Scrypt(salt=params.salt, length=KEY_BYTES, n=params.n, r=params.r, p=params.p)
    return kdf.derive(password.encode("utf-8"))


def encrypt_vault(key: bytes, params: KdfParams, plaintext: bytes) -> bytes:
    header = _header(params)
    nonce = os.urandom(NONCE_BYTES)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, _aad(header))
    doc = dict(header)
    doc["cipher"] = {"name": "AES-256-GCM", "nonce": _b64e(nonce)}
    doc["ciphertext"] = _b64e(ciphertext)
    return json.dumps(doc, indent=2).encode("utf-8")


def read_header(data: bytes) -> KdfParams:
    return _parse(data)[0]


def decrypt_vault(data: bytes, key: bytes) -> bytes:
    params, nonce, ciphertext = _parse(data)
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, _aad(_header(params)))
    except InvalidTag:
        raise DecryptionError("Wrong master password, or the vault is damaged.") from None


# --- helpers ---------------------------------------------------------------


def _header(params: KdfParams) -> dict:
    return {"format": FORMAT_NAME, "version": FORMAT_VERSION, "kdf": params.to_dict()}


def _aad(header: dict) -> bytes:
    return json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _b64e(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _b64d(s: object) -> bytes:
    if not isinstance(s, str):
        raise VaultFormatError("Vault file is damaged (bad encoding).")
    try:
        return base64.b64decode(s, validate=True)
    except (binascii.Error, ValueError):
        raise VaultFormatError("Vault file is damaged (bad encoding).") from None


def _parse(data: bytes) -> tuple[KdfParams, bytes, bytes]:
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise VaultFormatError("Vault file is damaged or is not a vault.") from None
    if not isinstance(doc, dict) or doc.get("format") != FORMAT_NAME:
        raise VaultFormatError("This file is not a pwmanager vault.")
    if doc.get("version") != FORMAT_VERSION:
        raise VaultFormatError(f"Unsupported vault version: {doc.get('version')!r}.")
    try:
        kdf = doc["kdf"]
        cipher = doc["cipher"]
        if kdf["name"] != "scrypt" or cipher["name"] != "AES-256-GCM":
            raise VaultFormatError("Vault uses an unsupported algorithm.")
        n, r, p = kdf["n"], kdf["r"], kdf["p"]
        if not all(type(v) is int for v in (n, r, p)):
            raise VaultFormatError("Vault file is damaged (bad parameters).")
        if not (2 <= n <= _MAX_N and n & (n - 1) == 0 and 1 <= r <= _MAX_R and 1 <= p <= _MAX_P):
            raise VaultFormatError("Vault file has out-of-range key parameters.")
        params = KdfParams(n=n, r=r, p=p, salt=_b64d(kdf["salt"]))
        nonce = _b64d(cipher["nonce"])
        ciphertext = _b64d(doc["ciphertext"])
    except (KeyError, TypeError):
        raise VaultFormatError("Vault file is damaged (missing fields).") from None
    if len(nonce) != NONCE_BYTES or len(params.salt) < SALT_BYTES:
        raise VaultFormatError("Vault file is damaged (bad nonce or salt).")
    return params, nonce, ciphertext
