import json

import pytest

from pwmanager.crypto import (
    DecryptionError,
    KdfParams,
    VaultFormatError,
    decrypt_vault,
    derive_key,
    encrypt_vault,
    read_header,
)

PW = "correct horse battery staple"


def _make(plaintext=b'{"entries": []}', password=PW):
    params = KdfParams.new(n=2**10)
    key = derive_key(password, params)
    return encrypt_vault(key, params, plaintext), params


def test_round_trip():
    data, _ = _make(b"secret stuff")
    params = read_header(data)
    assert decrypt_vault(data, derive_key(PW, params)) == b"secret stuff"


def test_wrong_password_fails():
    data, _ = _make()
    params = read_header(data)
    with pytest.raises(DecryptionError):
        decrypt_vault(data, derive_key("wrong password here", params))


def test_tampered_ciphertext_fails():
    data, params = _make(b"secret stuff")
    doc = json.loads(data)
    ct = bytearray(__import__("base64").b64decode(doc["ciphertext"]))
    ct[0] ^= 1
    doc["ciphertext"] = __import__("base64").b64encode(bytes(ct)).decode()
    tampered = json.dumps(doc).encode()
    with pytest.raises(DecryptionError):
        decrypt_vault(tampered, derive_key(PW, params))


def test_tampered_header_fails():
    data, params = _make()
    key = derive_key(PW, params)
    doc = json.loads(data)
    doc["kdf"]["n"] = 2**11  # header change must break authentication
    with pytest.raises(DecryptionError):
        decrypt_vault(json.dumps(doc).encode(), key)


def test_fresh_nonce_each_save():
    params = KdfParams.new(n=2**10)
    key = derive_key(PW, params)
    a = json.loads(encrypt_vault(key, params, b"x"))
    b = json.loads(encrypt_vault(key, params, b"x"))
    assert a["cipher"]["nonce"] != b["cipher"]["nonce"]
    assert a["ciphertext"] != b["ciphertext"]


@pytest.mark.parametrize("bad", [b"{not json", b"", b"[]", b'{"format": "other", "version": 1}'])
def test_malformed_file_raises_format_error(bad):
    with pytest.raises(VaultFormatError):
        read_header(bad)
    with pytest.raises(VaultFormatError):
        decrypt_vault(bad, b"\0" * 32)


def test_truncated_file_raises_format_error():
    data, _ = _make()
    with pytest.raises(VaultFormatError):
        read_header(data[: len(data) // 2])


def test_header_fields():
    data, params = _make()
    doc = json.loads(data)
    assert doc["format"] == "pwmanager-vault"
    assert doc["version"] == 1
    assert doc["kdf"]["name"] == "scrypt"
    assert (doc["kdf"]["n"], doc["kdf"]["r"], doc["kdf"]["p"]) == (2**10, 8, 1)
    assert doc["cipher"]["name"] == "AES-256-GCM"
    assert len(params.salt) == 16
    assert read_header(data) == params


def test_default_params():
    p = KdfParams.new()
    assert (p.n, p.r, p.p) == (2**17, 8, 1)
    assert len(derive_key(PW, KdfParams.new(n=2**10))) == 32
