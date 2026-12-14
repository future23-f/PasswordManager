from pathlib import Path

import pytest

from pwmanager.importer import (
    UnsupportedFormatError,
    dedupe_key,
    parse_browser_csv,
    read_browser_csv,
    split_duplicates,
)
from pwmanager.vault import Entry

FIX = Path(__file__).parent / "fixtures"


def by_user(result):
    return {e.username: e for e in result.entries}


def test_chromium_with_note():
    r = read_browser_csv(FIX / "chrome.csv")
    assert r.source == "Chrome / Edge / Chromium"
    gh = by_user(r)["alice"]
    assert (gh.title, gh.url, gh.password, gh.notes) == (
        "github.com", "https://github.com/login", "gh-Secret1", "")


def test_chromium_quoted_fields():
    r = read_browser_csv(FIX / "chrome.csv")
    users = by_user(r)
    assert users["alice@example.com"].password == 'pa,ss"word'
    assert users["bob"].notes == 'line one, with comma\nline two "quoted"'


def test_chromium_title_falls_back_to_host():
    r = read_browser_csv(FIX / "chrome.csv")
    assert by_user(r)["bob"].title == "news.example.org"


def test_chromium_android_entry():
    r = read_browser_csv(FIX / "chrome.csv")
    assert by_user(r)["carol"].title == "androidapp"


def test_chromium_without_note():
    r = read_browser_csv(FIX / "chrome_no_note.csv")
    assert r.source == "Chrome / Edge / Chromium"
    assert [e.title for e in r.entries] == ["github.com", "mail.example"]
    assert all(e.notes == "" for e in r.entries)


def test_skips_rows_without_username_and_password():
    r = read_browser_csv(FIX / "chrome.csv")
    assert len(r.entries) == 4
    assert r.skipped == 1


def test_firefox():
    r = read_browser_csv(FIX / "firefox.csv")
    assert r.source == "Firefox"
    gh = by_user(r)["alice"]
    assert (gh.title, gh.url, gh.password) == ("github.com", "https://www.github.com", "ff-pass")
    assert gh.created.startswith("2020-01-01T00:00:00")


def test_firefox_skips_internal_urls():
    r = read_browser_csv(FIX / "firefox.csv")
    assert sorted(by_user(r)) == ["alice", "eve"]
    assert r.skipped == 1


def test_firefox_bad_timestamp_falls_back():
    text = ('url,username,password,httpRealm,formActionOrigin,guid,timeCreated,timeLastUsed,timePasswordChanged\n'
            'https://a.example,u,p,,,{g},notanumber,,\n')
    e = parse_browser_csv(text).entries[0]
    assert e.created > "2025"


def test_bom_handled(tmp_path):
    p = tmp_path / "bom.csv"
    p.write_bytes("\ufeffname,url,username,password,note\nx,https://x.example/,u,p,\n".encode("utf-8"))
    assert read_browser_csv(p).entries[0].username == "u"


def test_header_case_and_space_insensitive():
    r = parse_browser_csv("Name, URL ,Username,Password\nx,https://x.example,u,p\n")
    assert r.entries[0].url == "https://x.example"


@pytest.mark.parametrize("text", [
    "title,login,secret\na,b,c\n",
    "url,username\nhttps://a,b\n",
])
def test_unknown_header_rejected(text):
    with pytest.raises(UnsupportedFormatError):
        parse_browser_csv(text)


@pytest.mark.parametrize("text", ["", "\n\n"])
def test_empty_file_rejected(text):
    with pytest.raises(UnsupportedFormatError):
        parse_browser_csv(text)


def test_dedupe_key():
    a = Entry.new("x", username="Alice", url="https://WWW.GitHub.com/login")
    b = Entry.new("y", username="alice", url="http://github.com")
    assert dedupe_key(a) == dedupe_key(b) == ("github.com", "alice")


def test_split_duplicates_against_vault_and_within_file():
    existing = [Entry.new("GitHub", username="alice", url="https://github.com")]
    new = [
        Entry.new("github.com", username="alice", url="https://www.github.com/login"),  # dup of vault
        Entry.new("shop", username="eve", url="https://shop.example.net"),
        Entry.new("shop", username="EVE", url="https://shop.example.net/x"),  # dup within file
        Entry.new("shop", username="frank", url="https://shop.example.net"),
    ]
    unique, dups = split_duplicates(new, existing)
    assert [e.username for e in unique] == ["eve", "frank"]
    assert [e.username for e in dups] == ["alice", "EVE"]
