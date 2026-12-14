"""Import logins from a browser's password export (CSV).

Supported:
  * Chromium browsers (Chrome, Edge, Brave, Opera, Vivaldi):
      name,url,username,password[,note]
  * Firefox:
      url,username,password,httpRealm,formActionOrigin,guid,timeCreated,...

The file is read into memory once. It is never copied, cached or logged.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from .vault import Entry

CHROMIUM = "Chrome / Edge / Chromium"
FIREFOX = "Firefox"

_CHROMIUM_COLS = {"name", "url", "username", "password"}
_FIREFOX_COLS = {"url", "username", "password", "formactionorigin", "guid"}


class UnsupportedFormatError(ValueError):
    pass


@dataclass
class ImportResult:
    source: str
    entries: list[Entry]
    skipped: int  # rows with nothing to import (no username and no password, or browser-internal)


def read_browser_csv(path: Path) -> ImportResult:
    with open(path, encoding="utf-8-sig", newline="") as f:
        text = f.read()
    return parse_browser_csv(text)


def parse_browser_csv(text: str) -> ImportResult:
    text = text.lstrip("﻿")
    reader = csv.reader(io.StringIO(text, newline=""))
    header = next((row for row in reader if any(c.strip() for c in row)), None)
    if header is None:
        raise UnsupportedFormatError("The file is empty.")
    cols = [c.strip().lower() for c in header]
    colset = set(cols)

    if _FIREFOX_COLS <= colset:
        source = FIREFOX
    elif _CHROMIUM_COLS <= colset:
        source = CHROMIUM
    else:
        raise UnsupportedFormatError(
            "This doesn't look like a browser password export. Supported: "
            "Chrome, Edge, Brave, Opera, Vivaldi and Firefox (CSV export)."
        )

    entries: list[Entry] = []
    skipped = 0
    for row in reader:
        if not any(c.strip() for c in row):
            continue
        rec = {cols[i]: row[i] if i < len(row) else "" for i in range(len(cols))}
        url = rec.get("url", "").strip()
        username = rec.get("username", "")
        password = rec.get("password", "")
        if (not username and not password) or url.lower().startswith("chrome://"):
            skipped += 1
            continue
        if source == CHROMIUM:
            title = rec.get("name", "").strip() or _host(url) or url or "(untitled)"
            notes = rec.get("note", "").replace("\r\n", "\n")
            created = None
        else:
            title = _host(url) or url or "(untitled)"
            notes = ""
            created = _ms_to_iso(rec.get("timecreated", ""))
        entries.append(
            Entry.new(title, username=username, password=password, url=url, notes=notes, created=created)
        )
    return ImportResult(source=source, entries=entries, skipped=skipped)


def dedupe_key(entry: Entry) -> tuple[str, str]:
    """Same site (host, case-insensitive, ``www.`` ignored) + same username."""
    host = _host(entry.url) or entry.url.strip().casefold()
    return host, entry.username.casefold()


def split_duplicates(new: list[Entry], existing: list[Entry]) -> tuple[list[Entry], list[Entry]]:
    seen = {dedupe_key(e) for e in existing}
    unique: list[Entry] = []
    dups: list[Entry] = []
    for e in new:
        k = dedupe_key(e)
        if k in seen:
            dups.append(e)
        else:
            seen.add(k)
            unique.append(e)
    return unique, dups


def _host(url: str) -> str:
    try:
        host = urlsplit(url.strip()).hostname or ""
    except ValueError:
        return ""
    host = host.casefold()
    return host[4:] if host.startswith("www.") else host


def _ms_to_iso(value: str) -> str | None:
    try:
        ms = int(value.strip())
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat(timespec="seconds")
    except (ValueError, OverflowError, OSError):
        return None
