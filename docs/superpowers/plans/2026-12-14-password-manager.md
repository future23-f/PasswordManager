# Local Password Manager Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Tkinter desktop password manager with an encrypted local vault and browser CSV import.

**Architecture:** A GUI-free core package (`crypto`, `vault`, `generator`, `importer`, `config`, `clipboard`) fully covered by pytest, and a thin `gui/` package on top of it that is tested by hand.

**Tech Stack:** Python 3.12, Tkinter/ttk 8.6, `cryptography` (scrypt, AESGCM), pytest.

**Spec:** `docs/superpowers/specs/2026-12-13-password-manager-design.md`

## Global Constraints

- Runtime dependency: only `cryptography`. Dev: `pytest`.
- scrypt `n=2**17, r=8, p=1`, 32-byte key, 16-byte salt; AES-256-GCM, 12-byte nonce, fresh per save; header (`format`, `version`, `kdf`) as canonical JSON (sorted keys, `separators=(",", ":")`) is the GCM associated data.
- Vault default `%USERPROFILE%\.pwmanager\vault.pwm`; override `PWMANAGER_VAULT`. Tests never touch the real vault.
- No plaintext secret written to disk or logged, ever. The import file is read once, never copied.
- Master password minimum 12 characters. Clipboard clear 20 s. Idle auto-lock 5 min; lock on minimise.
- Generator: length 8–64, default 20; `secrets`; at least one char from each chosen set.
- `.gitignore` blocks `*.pwm`, `*.pwm.bak`, `*.pwm.tmp`.
- Folder is not a git repo; commit steps are skipped until the owner initialises one.

## Review Focus

1. Non-ASCII master passwords and entry fields (é, emoji, Cyrillic) must round-trip exactly. → Task 2 `test_unicode_round_trip`.
2. First run when `%USERPROFILE%\.pwmanager\` does not exist: create must make the folder. → Task 2 `test_create_makes_parent_folder`.
3. Browser CSV notes containing commas, quotes and newlines must import intact. → Task 4 `test_chromium_quoted_fields`.
4. A leftover `vault.pwm.tmp` from an earlier crash must not block saving or opening. → Task 2 `test_save_overwrites_stale_tmp`.
5. A truncated or non-JSON vault file must raise `VaultFormatError` (GUI then mentions `.bak`), never a raw traceback. → Task 1 `test_malformed_file_raises_format_error`.

---

### Task 1: Project scaffold + crypto

**Files:**
- Create: `pwmanager/__init__.py`, `pwmanager/crypto.py`, `requirements.txt`, `requirements-dev.txt`, `.gitignore`, `pytest.ini`
- Test: `tests/test_crypto.py`

**Interfaces:**
- Produces:
  - `KdfParams(n: int, r: int, p: int, salt: bytes)` frozen dataclass; `KdfParams.new(n: int = 2**17) -> KdfParams` (random salt, r=8, p=1)
  - `derive_key(password: str, params: KdfParams) -> bytes` (32 bytes)
  - `encrypt_vault(key: bytes, params: KdfParams, plaintext: bytes) -> bytes` (file bytes)
  - `read_header(data: bytes) -> KdfParams` (raises `VaultFormatError`)
  - `decrypt_vault(data: bytes, key: bytes) -> bytes` (raises `DecryptionError`, `VaultFormatError`)
  - Exceptions `VaultFormatError(Exception)`, `DecryptionError(Exception)`

- [ ] Step 1: tests — `test_round_trip`, `test_wrong_password_fails` (DecryptionError), `test_tampered_ciphertext_fails`, `test_tampered_header_fails` (change `kdf.n` in JSON → DecryptionError), `test_fresh_nonce_each_save` (two encryptions differ), `test_malformed_file_raises_format_error` (`b"{not json"`, truncated file, wrong `format`), `test_header_fields` (format `pwmanager-vault`, version 1, kdf name `scrypt`, cipher `AES-256-GCM`). Tests use `KdfParams.new(n=2**10)`.
- [ ] Step 2: run `python -m pytest tests/test_crypto.py -v` → fails (import error).
- [ ] Step 3: implement per spec "Vault file format".
- [ ] Step 4: run → all pass.

### Task 2: Config + vault model with atomic save

**Files:**
- Create: `pwmanager/config.py`, `pwmanager/vault.py`
- Test: `tests/test_vault.py`, `tests/conftest.py` (fixture sets `PWMANAGER_VAULT` to `tmp_path`)

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `config.vault_path() -> Path`
  - `Entry` dataclass: `id, title, username="", password="", url="", notes="", created, updated` (ISO-8601 UTC strings); `Entry.new(title, username="", password="", url="", notes="", created: str | None = None) -> Entry`; `to_dict()/from_dict()`
  - `MIN_MASTER_LENGTH = 12`; `WeakPasswordError(ValueError)`; `VaultExistsError(Exception)`
  - `Vault.create(path: Path, master_password: str, kdf_n: int = 2**17) -> Vault`
  - `Vault.open(path: Path, master_password: str) -> Vault` (wrong password → `DecryptionError`)
  - `vault.entries -> list[Entry]`; `vault.search(query: str) -> list[Entry]` (title/username/url substring, case-insensitive; sorted by title casefold)
  - `vault.add(entry)`, `vault.update(entry)`, `vault.delete(entry_id: str)`, `vault.add_many(entries: list[Entry])`, `vault.change_master_password(current: str, new: str)` — each saves once; if the save raises, in-memory state is restored and the error re-raised
  - `vault.lock()` drops key and entries
  - `backup_path(path) -> Path`

- [ ] Step 1: tests — `test_create_and_open`, `test_create_refuses_existing`, `test_short_master_rejected`, `test_wrong_password`, `test_add_edit_delete_persist`, `test_change_master_password` (old fails, new works, salt differs), `test_backup_created_on_second_save`, `test_failed_save_leaves_vault_untouched` (monkeypatch `os.replace` to raise; file bytes unchanged; in-memory entries unchanged; no `.tmp` left), `test_add_many_single_save`, `test_search_and_sort`, `test_unicode_round_trip`, `test_create_makes_parent_folder`, `test_save_overwrites_stale_tmp`, `test_vault_path_env_override`, `test_update_sets_updated_timestamp`.
- [ ] Step 2: run → fail.
- [ ] Step 3: implement. Save: encrypt → write `.tmp` (`wb`), flush, `os.fsync` → `shutil.copy2(vault, .bak)` if vault exists → `os.replace(tmp, vault)`; remove `.tmp` on failure.
- [ ] Step 4: run → pass.

### Task 3: Password generator

**Files:** Create `pwmanager/generator.py`; Test `tests/test_generator.py`

**Interfaces:** Produces `generate_password(length: int = 20, upper=True, lower=True, digits=True, symbols=True) -> str`; `SYMBOLS = "!@#$%^&*()-_=+[]{};:,.?/~"`; `MIN_LENGTH = 8`, `MAX_LENGTH = 64`.

- [ ] Step 1: tests — default length 20; each of 8 and 64 OK; 7 and 65 → `ValueError`; no sets → `ValueError`; each chosen set present across 200 runs; excluded sets absent.
- [ ] Step 2: fail. Step 3: implement (one from each set, fill with `secrets.choice`, shuffle with `secrets.SystemRandom().shuffle`). Step 4: pass.

### Task 4: Browser CSV importer

**Files:** Create `pwmanager/importer.py`, `tests/fixtures/chrome.csv`, `tests/fixtures/chrome_no_note.csv`, `tests/fixtures/firefox.csv`; Test `tests/test_importer.py`

**Interfaces:**
- Consumes: `Entry.new` (Task 2).
- Produces:
  - `ImportResult(source: str, entries: list[Entry], skipped: int)`; `source` is `"Chrome / Edge / Chromium"` or `"Firefox"`
  - `UnsupportedFormatError(ValueError)`
  - `parse_browser_csv(text: str) -> ImportResult`; `read_browser_csv(path: Path) -> ImportResult` (`encoding="utf-8-sig"`, `newline=""`)
  - `dedupe_key(entry: Entry) -> tuple[str, str]` (host casefold without `www.`, username casefold)
  - `split_duplicates(new: list[Entry], existing: list[Entry]) -> tuple[list[Entry], list[Entry]]` (unique, duplicates; also within the new list)

- [ ] Step 1: tests — `test_chromium_with_note`, `test_chromium_without_note`, `test_chromium_title_falls_back_to_host`, `test_firefox` (title = host, `created` from `timeCreated` ms), `test_firefox_skips_internal_urls`, `test_skips_rows_without_username_and_password` (counted in `skipped`), `test_bom_handled`, `test_unknown_header_rejected`, `test_empty_file_rejected`, `test_chromium_quoted_fields`, `test_split_duplicates_against_vault_and_within_file`.
- [ ] Step 2: fail. Step 3: implement. Detection on lowercased header: Firefox if `formactionorigin` and `guid` present; Chromium if `name,url,username,password` present. Step 4: pass.

### Task 5: Clipboard helper

**Files:** Create `pwmanager/clipboard.py`; Test `tests/test_clipboard.py`

**Interfaces:** `SecureClipboard(tk_root)` with `copy(text: str, clear_after_ms: int = 20000)`, `clear_if_ours()`. On Windows uses `ctypes` user32 to set `CF_UNICODETEXT` plus `ExcludeClipboardContentFromMonitorProcessing` and `CanIncludeInClipboardHistory`=0, and records `GetClipboardSequenceNumber()`; clears only if the sequence number is unchanged. Elsewhere falls back to Tk clipboard and compares contents.

- [ ] Step 1: test (Windows only, skipped elsewhere) — copy then read back via Tk equals text; `clear_if_ours` empties it; after a foreign copy, `clear_if_ours` leaves it.
- [ ] Step 2–4: fail, implement, pass.

### Task 6: GUI

**Files:** Create `pwmanager/__main__.py`, `pwmanager/gui/__init__.py`, `gui/app.py`, `gui/unlock.py`, `gui/main_window.py`, `gui/entry_dialog.py`, `gui/settings.py`, `gui/import_dialog.py`

**Interfaces:** Consumes everything above. `App(tk.Tk)` owns `vault: Vault | None`, `clipboard: SecureClipboard`, `show_unlock()`, `show_main()`, `lock()`.

Behaviour exactly as the spec's "GUI behaviour" and "Importing from a browser" sections: scrypt runs in a `threading.Thread` polled with `after`; idle timer reset by `bind_all` on key/mouse events; `<Unmap>` + `state() == "iconic"` locks; `WM_DELETE_WINDOW` clears clipboard then exits; malformed vault → message naming the `.bak` file, no overwrite.

- [ ] Step 1: smoke test `tests/test_gui_smoke.py` — build `App` against a temp vault with Tk, create vault, add entry, lock; skipped if no display.
- [ ] Step 2: manual check — create vault, add/edit/delete, copy + 20 s clear, generator, import a fixture CSV (preview counts, skip duplicates, delete prompt), change master password, auto-lock on minimise.

### Task 7: README

**Files:** Create `README.md` — install, run (`python -m pwmanager`), vault location, browser export steps (Chrome/Edge: Settings → Passwords → Export; Firefox: about:logins → ⋯ → Export), threat model, no-recovery warning, backup advice, delete-export advice (not a secure wipe on SSDs).
