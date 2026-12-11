"""Tests unitaires du système de mise à jour (sans deploy GitHub)."""

from __future__ import annotations

import json
import os
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from core import updater
from core.version import (
    is_newer,
    is_valid_version,
    normalize_semver,
    parse_version,
)


def test_parse_and_compare_versions() -> None:
    assert parse_version("v1.2.3") == (1, 2, 3)
    assert is_newer("1.0.13", "1.0.12")
    assert not is_newer("1.0.12", "1.0.12")
    assert is_valid_version("1.0.12")
    assert not is_valid_version("latest")
    assert normalize_semver("v2.0.0-rc1") == "2.0.0"


def test_info_from_update_json_rejects_bad_version() -> None:
    assert updater._info_from_update_json(
        {"latest_version": "../evil", "installer_url": "https://x/a.exe"}
    ) is None
    info = updater._info_from_update_json(
        {
            "latest_version": "1.2.3",
            "installer_url": "https://example.com/SlotKeeper_setup.exe",
            "portable_url": "https://example.com/SlotKeeper-portable.zip",
            "installer_sha256": "abc",
            "portable_sha256": "def",
            "description": "hi",
        }
    )
    assert info is not None
    assert info.latest_version == "1.2.3"
    assert info.portable_url.endswith("SlotKeeper-portable.zip")


def test_validate_download_checksum(tmp_path: Path) -> None:
    path = tmp_path / "f.bin"
    path.write_bytes(b"hello-slotkeeper")
    digest = updater._sha256_file(path)
    updater._validate_download(path, total=16, done=16, expected_sha256=digest)
    with pytest.raises(RuntimeError, match="Checksum"):
        updater._validate_download(path, total=16, done=16, expected_sha256="00" * 32)
    with pytest.raises(RuntimeError, match="tronqué"):
        updater._validate_download(path, total=99, done=16, expected_sha256="")


def test_write_apply_script_fast_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    monkeypatch.setenv("SLOTKEEPER_UPDATE_TARGET_DIR", str(tmp_path / "app"))
    (tmp_path / "app").mkdir(parents=True)
    prepared = tmp_path / "prepared"
    prepared.mkdir()
    (prepared / "SlotKeeper.exe").write_bytes(b"new")

    script = updater._write_apply_script(
        prepared_dir=prepared,
        staged_setup=None,
        target_exe=tmp_path / "app" / "SlotKeeper.exe",
        app_pid=4242,
        new_version="1.0.99",
    )
    text = script.read_text(encoding="mbcs", errors="replace")
    assert "robocopy" in text.lower()
    assert "DisplayVersion" in text
    assert "1.0.99" in text
    assert "timeout /t 5" not in text.lower()
    assert "timeout /t 2" not in text.lower()
    assert "4242" in text
    assert ":relaunch" in text


def test_write_apply_script_rejects_unsafe_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    with pytest.raises(ValueError):
        updater._write_apply_script(
            prepared_dir=tmp_path,
            staged_setup=None,
            target_exe=tmp_path / "SlotKeeper.exe",
            app_pid=1,
            new_version="1.0.0 & calc.exe",
        )


def test_fetch_update_info_local_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    feed = {
        "latest_version": "9.9.9",
        "description": "local",
        "installer_url": "http://127.0.0.1:0/SlotKeeper_setup.exe",
        "portable_url": "http://127.0.0.1:0/SlotKeeper-portable.zip",
        "portable_sha256": "a" * 64,
    }
    (tmp_path / "update.json").write_text(json.dumps(feed), encoding="utf-8")
    handler = partial(SimpleHTTPRequestHandler, directory=str(tmp_path))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        monkeypatch.setenv("SLOTKEEPER_UPDATE_BASE_URL", base)
        # Réécrit les URLs du feed
        info = updater.fetch_update_info()
        assert info is not None
        assert info.latest_version == "9.9.9"
        assert info.portable_url.startswith(base)
    finally:
        server.shutdown()


def test_extract_zip_to_prepared(tmp_path: Path) -> None:
    import zipfile

    zip_path = tmp_path / "p.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("SlotKeeper/SlotKeeper.exe", b"binary")
        zf.writestr("SlotKeeper/data.txt", b"x")
    prepared = tmp_path / "prepared-1.0.0"
    root = updater._extract_zip_to_prepared(zip_path, prepared)
    assert (root / "SlotKeeper.exe").is_file()


def test_pending_update_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    info = updater.UpdateInfo(
        latest_version="1.0.50",
        installer_url="",
        portable_url="http://x/z.zip",
    )
    script = tmp_path / "apply_update.cmd"
    script.write_text("@echo off\n", encoding="utf-8")
    updater.write_pending_update(info, script)
    loaded = updater.load_pending_update()
    assert loaded is not None
    assert loaded["latest_version"] == "1.0.50"
    updater.clear_pending_update()
    assert updater.load_pending_update() is None
