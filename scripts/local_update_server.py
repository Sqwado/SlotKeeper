"""Serveur HTTP local pour tester les mises à jour sans deploy GitHub.

Usage:
  py -3.13 scripts/local_update_server.py --version 1.0.13 --port 8765
  py -3.13 scripts/local_update_server.py --version 1.0.13 --portable dist/SlotKeeper-portable.zip
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 256)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _make_dummy_zip(dest: Path, version: str, size_mb: float = 1.1) -> Path:
    """Crée un faux package onedir zip (≥1 Mo) pour tests de download/checksum."""
    import zipfile

    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "SlotKeeper"
        root.mkdir()
        exe = root / "SlotKeeper.exe"
        # Contenu factice déterministe
        payload = (f"SlotKeeper-dummy-{version}\n").encode("utf-8") * 64
        need = int(size_mb * 1024 * 1024)
        with exe.open("wb") as handle:
            written = 0
            while written < need:
                chunk = payload if written + len(payload) <= need else payload[: need - written]
                handle.write(chunk)
                written += len(chunk)
        (root / "version.txt").write_text(version + "\n", encoding="utf-8")
        with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for path in root.rglob("*"):
                if path.is_file():
                    zf.write(path, path.relative_to(root.parent).as_posix())
    return dest


def _write_feed(
    directory: Path,
    *,
    version: str,
    portable: Path | None,
    installer: Path | None,
    base_url: str,
) -> Path:
    portable_name = "SlotKeeper-portable.zip"
    installer_name = "SlotKeeper_setup.exe"
    payload: dict = {
        "latest_version": version,
        "description": f"SlotKeeper {version} (local test feed)",
        "release_url": f"{base_url}/",
        "features": {},
    }
    if portable and portable.is_file():
        target = directory / portable_name
        if portable.resolve() != target.resolve():
            target.write_bytes(portable.read_bytes())
        payload["portable_sha256"] = _sha256(target)
        payload["portable_url"] = f"{base_url}/{portable_name}"
    if installer and installer.is_file():
        target = directory / installer_name
        if installer.resolve() != target.resolve():
            target.write_bytes(installer.read_bytes())
        payload["installer_sha256"] = _sha256(target)
        payload["installer_url"] = f"{base_url}/{installer_name}"
    # Pas d'installer_url fantôme → évite un 404 pendant le prepare
    feed = directory / "update.json"
    feed.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return feed


def main() -> int:
    parser = argparse.ArgumentParser(description="Serveur local update.json + assets")
    parser.add_argument("--version", default="9.9.9", help="Version annoncée dans update.json")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--portable", default="", help="Chemin vers SlotKeeper-portable.zip")
    parser.add_argument("--installer", default="", help="Chemin vers SlotKeeper_setup.exe")
    parser.add_argument(
        "--dir",
        default="",
        help="Dossier servi (défaut: temporaire avec dummy zip)",
    )
    parser.add_argument(
        "--dummy",
        action="store_true",
        help="Forcer un faux zip même si --portable est fourni",
    )
    args = parser.parse_args()

    serve_dir = Path(args.dir) if args.dir.strip() else Path(tempfile.mkdtemp(prefix="sk-update-"))
    serve_dir.mkdir(parents=True, exist_ok=True)

    portable = Path(args.portable) if args.portable.strip() else None
    installer = Path(args.installer) if args.installer.strip() else None
    if args.dummy or portable is None or not portable.is_file():
        portable = _make_dummy_zip(serve_dir / "SlotKeeper-portable.zip", args.version)
        print(f"Dummy portable: {portable}")

    base_url = f"http://{args.host}:{args.port}"
    feed = _write_feed(
        serve_dir,
        version=args.version,
        portable=portable,
        installer=installer if installer and installer.is_file() else None,
        base_url=base_url,
    )
    print(f"Serving {serve_dir}")
    print(f"Feed: {base_url}/update.json")
    print(feed.read_text(encoding="utf-8"))
    print()
    print("Env pour SlotKeeper :")
    print(f'  $env:SLOTKEEPER_UPDATE_BASE_URL="{base_url}"')
    print('  $env:SLOTKEEPER_ALLOW_UPDATE_IN_DEV="1"')
    print('  $env:SLOTKEEPER_UPDATE_ALLOW_SMALL="1"')

    handler = partial(SimpleHTTPRequestHandler, directory=str(serve_dir))
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"Listening on {base_url}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
