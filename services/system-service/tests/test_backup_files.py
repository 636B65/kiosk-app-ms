import os

import pytest

from system_service import backups


def test_backup_names_and_pruning(tmp_path):
    for name in ("kiosk-20260101-000000.tar.gz", "kiosk-20260102-000000.tar.gz", "kiosk-20260102-000000-1.tar.gz", "notes.txt"):
        (tmp_path / name).write_bytes(b"x")
    items = backups.list_backups(str(tmp_path))
    assert [i["name"] for i in items] == [
        "kiosk-20260102-000000-1.tar.gz", "kiosk-20260102-000000.tar.gz", "kiosk-20260101-000000.tar.gz",
    ]
    assert backups.backup_path(str(tmp_path), "../notes.txt") is None
    assert backups.prune(str(tmp_path), keep=1) == ["kiosk-20260102-000000.tar.gz", "kiosk-20260101-000000.tar.gz"]
    assert os.path.exists(tmp_path / "notes.txt")


def test_settings_bounds():
    assert backups.interval_hours({"backup_interval_hours": "0"}) == 0
    assert backups.interval_hours({"backup_interval_hours": "oops"}) == 24
    assert backups.keep_count({"backup_keep": "0"}) == 1
    assert backups.keep_count({"backup_keep": "9999"}) == backups.MAX_KEEP


def test_supported_requires_known_urls():
    assert backups.supported({}) is False
    assert backups.supported({"a": "mysql://x"}) is False
    assert backups.supported({"a": "sqlite:///x.db"}) is True


def _fake_pg_dump(tmp_path, monkeypatch, body: str) -> None:
    script = tmp_path / "bin" / "pg_dump"
    script.parent.mkdir()
    script.write_text(f"#!/bin/sh\n{body}\n")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{script.parent}{os.pathsep}{os.environ['PATH']}")


# As created by `openssl rand -base64 24` in the README: "/" ends the host part of a
# libpq URI, so a password in the URI made such backups fail.
PG_URL = "postgresql://kiosk:se/cr+et=@postgres:5432/orders"


def test_pg_dump_gets_the_password_from_the_environment(tmp_path, monkeypatch):
    _fake_pg_dump(tmp_path, monkeypatch, 'for a; do last=$a; done; printf "%s|%s" "$*" "$PGPASSWORD" > "$last"')
    target = backups._dump_one("orders", PG_URL, str(tmp_path))
    with open(target, encoding="utf-8") as f:
        arguments, password = f.read().split("|")
    assert password == "se/cr+et="
    assert "--dbname=postgresql://kiosk@postgres:5432/orders" in arguments
    assert "se/cr" not in arguments


def test_failed_pg_dump_reports_the_reason_without_the_password(tmp_path, monkeypatch):
    _fake_pg_dump(tmp_path, monkeypatch, 'echo "connection refused" >&2; exit 1')
    with pytest.raises(RuntimeError, match="connection refused") as error:
        backups._dump_one("orders", PG_URL, str(tmp_path))
    assert "se/cr" not in str(error.value)
