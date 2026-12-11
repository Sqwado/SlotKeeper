"""Prépare les sources + update.json pour une release CI."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from bump_version import bump_all, normalize_version  # noqa: E402

VERSION_FILE = ROOT / "core" / "version.py"


def patch_github_repo(repo: str) -> None:
    """Fige owner/repo dans version.py pour l'auto-update du binaire."""
    text = VERSION_FILE.read_text(encoding="utf-8")
    text, n = re.subn(
        r"^_DEFAULT_GITHUB_REPO\s*=\s*[^\n]*$",
        f'_DEFAULT_GITHUB_REPO = "{repo}"',
        text,
        count=1,
        flags=re.MULTILINE,
    )
    if n != 1:
        # Ancien format (une seule ligne GITHUB_REPO = ...)
        text, n = re.subn(
            r"^GITHUB_REPO\s*=\s*[^\n]*$",
            f'_DEFAULT_GITHUB_REPO = "{repo}"\n'
            f"GITHUB_REPO = (\n"
            f'    os.environ.get("SLOTKEEPER_GITHUB_REPO", _DEFAULT_GITHUB_REPO).strip() '
            f"or _DEFAULT_GITHUB_REPO\n"
            f")",
            text,
            count=1,
            flags=re.MULTILINE,
        )
    if n != 1:
        raise RuntimeError("GITHUB_REPO / _DEFAULT_GITHUB_REPO introuvable dans core/version.py")
    VERSION_FILE.write_text(text, encoding="utf-8", newline="\n")


def _safe_path_under_root(path: str | Path, *, allowed_root: Path | None = None) -> Path:
    """Refuse toute écriture hors du dépôt (anti path traversal)."""
    root = (allowed_root or ROOT).resolve()
    resolved = Path(path).expanduser().resolve()
    if not resolved.is_relative_to(root):
        raise ValueError(f"Chemin refusé hors du dépôt : {resolved}")
    return resolved


def _sha256(path: Path) -> str:
    import hashlib

    safe = _safe_path_under_root(path)
    digest = hashlib.sha256()
    with safe.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 256)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def write_update_json(
    version: str,
    repo: str,
    tag: str,
    changelog: str,
    output: Path,
    *,
    installer_path: Path | None = None,
    portable_path: Path | None = None,
) -> None:
    installer_url = (
        f"https://github.com/{repo}/releases/download/{tag}/SlotKeeper_setup.exe"
    )
    portable_url = (
        f"https://github.com/{repo}/releases/download/{tag}/SlotKeeper-portable.zip"
    )
    payload: dict = {
        "latest_version": version,
        "description": changelog.strip() or f"SlotKeeper {version}",
        "installer_url": installer_url,
        "portable_url": portable_url,
        "release_url": f"https://github.com/{repo}/releases/tag/{tag}",
        "features": {},
    }
    if installer_path and installer_path.is_file():
        payload["installer_sha256"] = _sha256(installer_path)
    if portable_path and portable_path.is_file():
        payload["portable_sha256"] = _sha256(portable_path)
    safe_output = _safe_path_under_root(output)
    safe_output.parent.mkdir(parents=True, exist_ok=True)
    safe_output.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True)
    parser.add_argument("--repo", required=True, help="owner/repo")
    parser.add_argument("--tag", default="")
    parser.add_argument("--changelog", default="")
    parser.add_argument(
        "--update-json",
        default=str(ROOT / "dist" / "update.json"),
    )
    parser.add_argument("--installer", default="", help="Chemin local setup pour sha256")
    parser.add_argument("--portable", default="", help="Chemin local SlotKeeper-portable.zip pour sha256")
    parser.add_argument(
        "--json-only",
        action="store_true",
        help="N'écrit que update.json (pas de bump sources)",
    )
    args = parser.parse_args()

    version = normalize_version(args.version)
    tag = args.tag.strip() or f"v{version}"
    repo = args.repo.strip()
    output = _safe_path_under_root(args.update_json)

    touched: list[str] = []
    if not args.json_only:
        touched = bump_all(version)
        patch_github_repo(repo)
    installer = (
        _safe_path_under_root(args.installer) if args.installer.strip() else None
    )
    portable = (
        _safe_path_under_root(args.portable) if args.portable.strip() else None
    )
    write_update_json(
        version=version,
        repo=repo,
        tag=tag,
        changelog=args.changelog,
        output=output,
        installer_path=installer,
        portable_path=portable,
    )

    print(f"Prepared version={version} repo={repo} tag={tag}")
    for path in touched:
        print(f"  - {path}")
    print(f"  - {args.update_json}")
    _ = os
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
