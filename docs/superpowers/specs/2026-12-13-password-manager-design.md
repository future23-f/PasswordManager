# Local Password Manager — Design

Date: 2026-12-13
Status: approved 2026-12-14 (includes browser import)

## Intent

A desktop password manager, written in Python, that the owner will use for
their **real passwords** on their own Windows PC. The source code will be
published on **GitHub** before it is put into use, so the code must be safe to
read publicly: security rests entirely on the master password and standard
cryptography, never on secrecy of the code.

## Goals

- Store login entries in one encrypted vault file, unlocked by a master password.
- A desktop window (Tkinter) to unlock, search, view, add, edit and delete entries.
- Copy username/password to the clipboard without showing it; clear it automatically.
- Generate strong random passwords.
- Import existing passwords from a browser's password manager (CSV export).
- Never lose the vault because of a crash or power cut mid-save.
- Code small and clear enough that a reader on GitHub can audit it.

## Non-goals

- Syncing between devices, cloud storage, mobile apps.
- Browser autofill or browser extensions.
- Multiple users or shared vaults.
- Importing from dedicated password managers (Bitwarden, LastPass, 1Password, KeePass) or encrypted export formats. Only browser CSV exports are supported.
- Password recovery: a forgotten master password means the vault is unrecoverable. This is stated plainly in the app and README.

## Anti-goals (would be a failure even if it "works")

- The vault file, a backup of it, or any real data ending up in the git repository.
- Any plaintext password written to disk (logs, temp files, config, crash dumps we control).
- Home-made cryptography, or crypto parameters weak enough to make guessing cheap.
- A failed save that corrupts or truncates the only copy of the vault.
- Passwords displayed on screen by default.
- An import that copies the plaintext export file anywhere, or half-imports into the vault on failure.

## Constraints

- Windows 11, Python 3.12, Tkinter 8.6 (all present).
- One third-party runtime dependency: `cryptography` (installed, v50). `pytest` for tests.
- Python cannot reliably wipe strings from memory. We minimise how long secrets
  live (drop references on lock) but do not claim memory protection. Documented as a known limitation.
- Windows clipboard history (Win+V) and clipboard-sync tools may keep copies of
  copied passwords. Documented; see "Left to the builder" for an optional mitigation.

## Approaches considered

1. **Command-line tool** — smallest and easiest to audit; less pleasant for daily use.
2. **Desktop window app with Tkinter** — same crypto core, plus a GUI. More code, nicer daily use. **Chosen by the owner.**
3. **KeePass file format via `pykeepass`** — interoperable with KeePassXC/mobile apps and a proven format, but most of the important logic is a third-party library, leaving little of the owner's own code to show.

The core (crypto, vault, generator) is kept separate from the GUI, so a CLI
could be added later without changes to the core.

## Design

### Project layout

```
PasswordMANAGER/
  pwmanager/
    __init__.py
    __main__.py        # `python -m pwmanager` launches the GUI
    crypto.py          # key derivation, encrypt/decrypt
    vault.py           # Vault + Entry model, load/save, atomic write, backup
    generator.py       # password generator
    importer.py        # parse browser CSV exports into Entry objects
    config.py          # where the vault lives (path resolution)
    gui/
      app.py           # Tk root, screen switching, idle auto-lock
      unlock.py        # create-vault and unlock screens
      main_window.py   # entry list, search, detail pane, copy buttons
      entry_dialog.py  # add/edit entry dialog (with generator)
      import_dialog.py # pick file, preview, duplicates choice, delete-export prompt
      settings.py      # change master password
  tests/
    test_crypto.py
    test_vault.py
    test_generator.py
    test_importer.py
    fixtures/          # small made-up browser CSV samples (no real data)
  README.md
  requirements.txt     # cryptography
  requirements-dev.txt # pytest
  .gitignore
```

### Where the vault lives

- Default: `%USERPROFILE%\.pwmanager\vault.pwm` (outside the project folder).
- Override with environment variable `PWMANAGER_VAULT` (used by tests and for custom locations).
- `.gitignore` also blocks `*.pwm`, `*.pwm.bak`, `*.pwm.tmp` as a second safety net.

### Cryptography

- **Key derivation:** scrypt from `cryptography` (`n=2**17, r=8, p=1`, 32-byte key, 16-byte random salt). Parameters are stored in the file header so they can be raised later without breaking old vaults.
- **Encryption:** AES-256-GCM (`AESGCM`), 12-byte random nonce, fresh nonce on every save.
- **Authenticated header:** the header bytes are passed as GCM associated data, so tampering with salt/params/version is detected.
- **Wrong password detection:** a GCM authentication failure → "Wrong master password or the vault is damaged." No separate password hash is stored.
- The derived key is kept in memory while unlocked so saves don't re-run scrypt; it is dropped on lock.

### Vault file format

UTF-8 JSON, one object:

```json
{
  "format": "pwmanager-vault",
  "version": 1,
  "kdf": {"name": "scrypt", "n": 131072, "r": 8, "p": 1, "salt": "<base64>"},
  "cipher": {"name": "AES-256-GCM", "nonce": "<base64>"},
  "ciphertext": "<base64>"
}
```

The associated data is the canonical JSON (sorted keys, no whitespace) of
`format`, `version` and `kdf`. Plaintext inside is JSON:

```json
{"entries": [ {Entry}, ... ]}
```

**Entry:** `id` (uuid4 string), `title`, `username`, `password`, `url`,
`notes`, `created`, `updated` (ISO-8601 UTC). Only `title` is required.

### Saving safely

1. Encrypt the whole vault into bytes.
2. Write to `vault.pwm.tmp` in the same folder, flush and `os.fsync`.
3. If `vault.pwm` exists, copy it to `vault.pwm.bak` (one previous version kept).
4. `os.replace(tmp, vault.pwm)` (atomic on the same volume).

Every change (add, edit, delete, change master password) saves immediately.
On load, if `vault.pwm` fails to parse (not wrong password, but malformed JSON),
the app tells the user a backup exists and does not overwrite anything.

### GUI behaviour

- **First run** (no vault file): "Create vault" screen. Master password entered
  twice; must be at least 12 characters; a plain warning that it cannot be recovered.
- **Unlock screen:** master password field + Unlock. Key derivation runs in a
  background thread so the window doesn't freeze (~0.5 s).
- **Main window:** search box (filters by title, username, url as you type),
  list of entries on the left (sorted by title, case-insensitive; duplicate
  titles allowed), details on the right. Password shown as `••••••`
  with a "Show" toggle. Buttons: Copy username, Copy password, Add, Edit, Delete
  (with confirm), Lock.
- **Add/Edit dialog:** fields for every Entry property; password field with
  Show toggle and a "Generate" button (length 8–64, default 20; toggles for
  upper, lower, digits, symbols; at least one character from each chosen set;
  uses `secrets`).
- **Clipboard:** copying uses Tk's clipboard. After 20 s it is cleared, but only
  if it still holds the value we put there (don't wipe something the user copied since).
  Also cleared on lock and on exit.
- **Auto-lock:** after 5 minutes without keyboard/mouse activity in the app, and
  when the window is minimised. Locking drops the key and entries and returns to the unlock screen.
- **Settings:** change master password (asks for current one, re-encrypts with a new salt).

### Importing from a browser

Supported exports (detected from the CSV header row, not the file name):

| Browser | Header columns |
|---|---|
| Chrome, Edge, Brave, Opera, Vivaldi (Chromium) | `name,url,username,password` and optionally `note` |
| Firefox | `url,username,password,httpRealm,formActionOrigin,guid,timeCreated,timeLastUsed,timePasswordChanged` |

Any other header → a clear error naming the supported browsers. Nothing is imported.

Mapping to Entry:
- `title`: Chromium `name` if not empty, otherwise the host of `url` without a leading `www.`; Firefox always uses the host.
- `username`, `password`, `url` map directly; Chromium `note` → `notes`.
- `created`: Firefox `timeCreated` (ms since epoch) when present, otherwise the import time. `updated` = import time.
- Rows skipped: no username and no password; Firefox internal URLs (`chrome://...`).

Behaviour:
- **File → Import from browser…** opens a file picker (`*.csv`). The file is read into memory
  once (`utf-8-sig`, `newline=''`) and never copied, cached or logged.
- **Preview:** "Found 214 logins from Chrome. 12 are already in your vault." A duplicate is the same
  host (case-insensitive, `www.` ignored) and the same username, either already in the vault or earlier in the same file.
  Choice: **Skip duplicates** (default) or **Import all**. Then Import or Cancel.
- **One save** for the whole import, using the normal atomic save. On any error the vault is unchanged.
- **Afterwards:** "This file holds all your passwords unencrypted. Delete it now?" Yes → `os.remove`
  (skips the Recycle Bin). No → a reminder to delete it yourself. The app never deletes it without a Yes.

The README tells the user how to export from Chrome/Edge and Firefox, to save the export
outside cloud-synced folders, and that deleting it isn't a secure wipe on SSDs.

### Testing

`pytest`, focused on the core (GUI tested manually):

- encrypt/decrypt round trip; wrong password fails; tampered ciphertext fails; tampered header fails.
- vault save/load round trip; add/edit/delete; change master password.
- atomic save: `.bak` created; existing vault untouched if writing fails mid-way (simulated).
- `PWMANAGER_VAULT` override; tests never touch the real vault.
- generator: length, chosen sets present, excluded sets absent, rejects bad input.
- importer: Chromium (with and without `note`) and Firefox fixtures parse correctly; BOM handled;
  unknown header rejected; empty rows skipped; duplicate detection against vault and within file;
  a failed save during import leaves the vault unchanged.
- Tests use small scrypt parameters via an injectable setting so they run fast.

### README

What it is, how to install and run, where the vault is stored, threat model
(what it protects against and what it doesn't: malware on the PC, keyloggers,
memory inspection, clipboard history), no-recovery warning, backup advice
(copy `vault.pwm` somewhere safe; it is useless without the master password).

## Decisions — owner vs builder

Decided by the owner:
- Real-use password manager, code published on GitHub.
- Python desktop GUI app (approach B, Tkinter).
- Import from other password managers; specifically from a browser's built-in password manager.

Calls made by Claude (open to correction):
- scrypt + AES-256-GCM via `cryptography`; parameters above.
- Vault in `%USERPROFILE%\.pwmanager\`, outside the repo; `.gitignore` safety net.
- 20 s clipboard clear, 5 min idle auto-lock, lock on minimise.
- Minimum master password length 12.
- One `.bak` previous version kept.
- No license file added; the owner picks a license when publishing.
- Import covers both Chromium browsers and Firefox (both are simple CSVs); no manual column-mapping screen.
- Duplicates = same host + same username; skipped by default.
- Offer to delete the export after import, only on the user's Yes.

## Left to the builder

- Exact widget layout and styling (use `ttk` for a native look).
- Optional: on Windows, mark clipboard copies as excluded from clipboard
  history via the `ExcludeClipboardContentFromMonitorProcessing` format using
  `ctypes`, if it can be done simply and reliably; otherwise leave documented.
- Error message wording.
