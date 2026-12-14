# pwmanager

A small, local password manager for Windows, written in Python with a Tkinter
window. Your passwords live in one encrypted file on your own PC. There is no
account, no cloud and no network access.

The code is meant to be read: the security rests on your master password and
standard cryptography, not on keeping the code secret.

## Install and run

Needs Python 3.12+ (with Tkinter, included in the python.org installer).

```
pip install -r requirements.txt
python -m pwmanager
```

On first run you choose a master password (at least 12 characters).

> **There is no password recovery.** If you forget the master password, the
> vault cannot be opened by anyone, including you.

## Features

- Search, add, edit and delete logins (title, username, password, website, notes).
- Passwords are hidden until you click **Show**.
- **Copy** puts the username or password on the clipboard and clears it after
  20 seconds (only if you haven't copied something else since). On Windows it
  also asks Windows not to keep it in clipboard history (Win+V) or sync it to
  the cloud clipboard.
- Password generator: length 8–64 (default 20), choose upper/lower case,
  digits and symbols.
- Locks itself after 5 minutes without activity, and when you minimise it.
- **File → Change master password**.
- **Import…** from a browser's password manager (see below).

## Where your data is

`%USERPROFILE%\.pwmanager\vault.pwm` (for example `C:\Users\you\.pwmanager\vault.pwm`).
Set the environment variable `PWMANAGER_VAULT` to use another path.

Every change is saved immediately. Saving writes a temporary file, flushes it to
disk and then swaps it in, so a crash or power cut can't leave a half-written
vault. The previous version is kept as `vault.pwm.bak`.

**Back up** `vault.pwm` regularly, for example to a USB stick. The file is
useless without your master password, so it is safe to store copies.

## Importing from your browser

1. Export your passwords:
   - **Chrome / Edge / Brave / Opera / Vivaldi:** Settings → Passwords (Google
     Password Manager in Chrome) → Export passwords. In Edge: Settings →
     Passwords → ⋯ → Export passwords.
   - **Firefox:** open `about:logins` → ⋯ (top right) → Export Logins.
2. Save the file somewhere that is **not** synced to the cloud (not OneDrive,
   Dropbox or Google Drive folders).
3. In pwmanager click **Import…** and choose the file. You'll see how many
   logins were found and how many you already have (same website and username).
   Duplicates are skipped by default.
4. Afterwards the app offers to delete the export file. Say yes. The export
   holds every password in plain text.

Deleting a file doesn't overwrite it on disk. On an SSD there is no reliable
way to securely wipe a single file. Turning on BitLocker (or Device
Encryption) protects deleted data too.

After importing, consider turning off password saving in the browser and
deleting the passwords stored there.

## How it works

| What | How |
|---|---|
| Key derivation | scrypt (n = 2^17, r = 8, p = 1), 16-byte random salt |
| Encryption | AES-256-GCM, fresh 12-byte random nonce on every save |
| Integrity | The file header (format, version, scrypt parameters and salt) is authenticated as GCM associated data. Any change to the file is detected. |
| Wrong password | Detected by GCM authentication failure. No password hash is stored. |
| Library | [`cryptography`](https://cryptography.io/) (no home-made crypto) |

The vault file is JSON:

```json
{
  "format": "pwmanager-vault",
  "version": 1,
  "kdf": {"name": "scrypt", "n": 131072, "r": 8, "p": 1, "salt": "..."},
  "cipher": {"name": "AES-256-GCM", "nonce": "..."},
  "ciphertext": "..."
}
```

## Threat model

**Protects against:** someone who gets a copy of your vault file (stolen laptop
without disk encryption, a backup or USB stick). They have to guess your master
password, and scrypt makes each guess slow and memory-hungry. A long master
password, for example four or five random words, makes that impractical.

**Does not protect against:**

- Malware or a keylogger on your PC while you use the vault.
- Someone using your PC while the vault is unlocked (it auto-locks after 5 minutes).
- Reading the app's memory: Python cannot reliably wipe strings, so decrypted
  data may stay in RAM until it is reused. Locking drops the app's references to it.
- Clipboard tools that ignore Windows' "don't record" flags.
- A weak or reused master password.

## Development

```
pip install -r requirements-dev.txt
python -m pytest
```

Tests use a temporary vault (via `PWMANAGER_VAULT`) and never touch your real
one. The browser CSV samples in `tests/fixtures/` are made up.

Layout:

```
pwmanager/
  crypto.py      key derivation, encrypt/decrypt, file format
  vault.py       entries, load/save, atomic write + backup
  generator.py   password generator
  importer.py    browser CSV import
  clipboard.py   copy + auto-clear, Windows history exclusion
  config.py      vault location
  gui/           Tkinter screens and dialogs
tests/
```

`.gitignore` blocks `*.pwm`, `*.pwm.bak`, `*.pwm.tmp` and `*.csv` (except the
test fixtures), so vaults and exports can't be committed by accident.
