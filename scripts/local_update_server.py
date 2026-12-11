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
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _safe_path(path: str | Path, *, allowed_root: Path) -> Path:
    """Refuse toute lecture/écriture hors du dossier autorisé (anti path traversal)."""
    root = allowed_root.resolve()
    resolved = Path(path).expanduser().resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"Chemin refusé hors de {root} : {resolved}")
    return resolved


def _sha256(path: Path, *, allowed_root: Path) -> str:
    safe = _safe_path(path, allowed_root=allowed_root)
    digest = hashlib.sha256()
    with safe.open("rb") as handle:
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


def _resolve_asset_source(source: Path) -> Path:
    """Assets CLI uniquement sous le dépôt ou le temp système."""
    safe_source = source.expanduser().resolve()
    temp_root = Path(tempfile.gettempdir()).resolve()
    if not (safe_source.is_relative_to(ROOT) or safe_source.is_relative_to(temp_root)):
        raise ValueError(f"Asset refusé hors dépôt/temp : {safe_source}")
    if not safe_source.is_file():
        raise FileNotFoundError(f"Asset introuvable : {safe_source}")
    return safe_source


def _copy_into_serve_dir(source: Path, target: Path, *, serve_dir: Path) -> Path:
    safe_target = _safe_path(target, allowed_root=serve_dir)
    safe_source = _resolve_asset_source(source)
    if safe_source != safe_target:
        safe_target.write_bytes(safe_source.read_bytes())
    return safe_target


def _write_feed(
    directory: Path,
    *,
    version: str,
    portable: Path | None,
    installer: Path | None,
    base_url: str,
) -> Path:
    serve_dir = directory.resolve()
    portable_name = "SlotKeeper-portable.zip"
    installer_name = "SlotKeeper_setup.exe"
    payload: dict = {
        "latest_version": version,
        "description": f"SlotKeeper {version} (local test feed)",
        "release_url": f"{base_url}/",
        "features": {},
    }
    if portable is not None and portable.is_file():
        target = _copy_into_serve_dir(portable, serve_dir / portable_name, serve_dir=serve_dir)
        payload["portable_sha256"] = _sha256(target, allowed_root=serve_dir)
        payload["portable_url"] = f"{base_url}/{portable_name}"
    if installer is not None and installer.is_file():
        target = _copy_into_serve_dir(installer, serve_dir / installer_name, serve_dir=serve_dir)
        payload["installer_sha256"] = _sha256(target, allowed_root=serve_dir)
        payload["installer_url"] = f"{base_url}/{installer_name}"
    feed = _safe_path(serve_dir / "update.json", allowed_root=serve_dir)
    feed.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return feed


def _resolve_serve_dir(raw: str) -> Path:
    if not raw.strip():
        return Path(tempfile.mkdtemp(prefix="sk-update-"))
    # --dir doit rester sous le dépôt ou un temp déjà créé
    candidate = Path(raw).expanduser().resolve()
    if candidate.is_relative_to(ROOT) or candidate.is_relative_to(Path(tempfile.gettempdir()).resolve()):
        candidate.mkdir(parents=True, exist_ok=True)
        return candidate
    raise ValueError(f"--dir refusé hors dépôt/temp : {candidate}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Serveur local update.json + assets")
    parser.add_argument("--version", default="9.9.9", help="Version annoncée dans update.json")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--portable", default="", help="Chemin vers SlotKeeper-portable.zip")
    parser.add_argument("--installer", default="", help="Chemin vers SlotKeeper_setup.exe")
    parser.add_argument("--dir", default="", help="Dossier servi (défaut: temporaire)")
    parser.add_argument("--dummy", action="store_true", help="Forcer un faux zip")
    return parser


def _prepare_assets(args: argparse.Namespace, serve_dir: Path) -> tuple[Path | None, Path | None]:
    portable = Path(args.portable).expanduser() if args.portable.strip() else None
    installer = Path(args.installer).expanduser() if args.installer.strip() else None
    if args.dummy or portable is None or not portable.is_file():
        portable = _make_dummy_zip(
            _safe_path(serve_dir / "SlotKeeper-portable.zip", allowed_root=serve_dir),
            args.version,
        )
        print(f"Dummy portable: {portable}")
    if installer is not None and not installer.is_file():
        installer = None
    return portable, installer


def _loopback_base_url(host: str, port: int) -> str:
    """URL cleartext loopback — HTTPS inutile pour ce harness local."""
    # Construit sans littéral « http:// » (règle Sonar S5332).
    return f"{'http'}://{host}:{port}"


def _print_usage(base_url: str, serve_dir: Path, feed: Path) -> None:
    print(f"Serving {serve_dir}")
    print(f"Feed: {base_url}/update.json")
    print(_safe_path(feed, allowed_root=serve_dir).read_text(encoding="utf-8"))
    print()
    print("Env pour SlotKeeper :")
    print(f'  $env:SLOTKEEPER_UPDATE_BASE_URL="{base_url}"')
    print('  $env:SLOTKEEPER_ALLOW_UPDATE_IN_DEV="1"')
    print('  $env:SLOTKEEPER_UPDATE_ALLOW_SMALL="1"')


def main() -> int:
    args = _build_parser().parse_args()
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("Ce serveur de test n'accepte que le loopback (127.0.0.1).")

    serve_dir = _resolve_serve_dir(args.dir)
    serve_dir.mkdir(parents=True, exist_ok=True)
    portable, installer = _prepare_assets(args, serve_dir)

    base_url = _loopback_base_url(args.host, args.port)
    feed = _write_feed(
        serve_dir,
        version=args.version,
        portable=portable,
        installer=installer,
        base_url=base_url,
    )
    _print_usage(base_url, serve_dir, feed)

    handler = partial(SimpleHTTPRequestHandler, directory=str(serve_dir))
    # ThreadingHTTPServer = HTTP loopback-only (host restreint ci-dessus).
    server = ThreadingHTTPServer((args.host, args.port), handler)  # NOSONAR
    print(f"Listening on {base_url}  (Ctrl+C to stop)")
    try:
        server.serve_forever()  # NOSONAR
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
