"""Version applicative et endpoints de mise à jour GitHub Releases."""

from __future__ import annotations

import os

# Bumpée par la CI à chaque tag vX.Y.Z (ne pas y mettre d'infos perso).
APP_VERSION = "1.0.11"

# Défaut figé dans le binaire (CI peut surcharger via SLOTKEEPER_GITHUB_REPO).
_DEFAULT_GITHUB_REPO = "Sqwado/SlotKeeper"
GITHUB_REPO = (
    os.environ.get("SLOTKEEPER_GITHUB_REPO", _DEFAULT_GITHUB_REPO).strip() or _DEFAULT_GITHUB_REPO
)

# Noms d'assets publiés sur chaque Release GitHub
INSTALLER_ASSET_NAME = "SlotKeeper_setup.exe"
UPDATE_JSON_ASSET_NAME = "update.json"


def github_api_latest_release_url(repo: str | None = None) -> str:
    repo = (repo or GITHUB_REPO).strip()
    return f"https://api.github.com/repos/{repo}/releases/latest"


def github_latest_update_json_url(repo: str | None = None) -> str:
    repo = (repo or GITHUB_REPO).strip()
    return f"https://github.com/{repo}/releases/latest/download/{UPDATE_JSON_ASSET_NAME}"


def parse_version(value: str) -> tuple[int, ...]:
    """Parse 'v1.2.3' / '1.2.3' en tuple comparable (ignore suffixe -rc / +meta)."""
    cleaned = value.strip().lstrip("vV")
    for sep in ("-", "+"):
        if sep in cleaned:
            cleaned = cleaned.split(sep, 1)[0]
    parts: list[int] = []
    for chunk in cleaned.split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:4])


def is_newer(remote: str, local: str = APP_VERSION) -> bool:
    return parse_version(remote) > parse_version(local)
