"""Version applicative et endpoints de mise à jour GitHub Releases."""

from __future__ import annotations

import os
import re

# Bumpée par la CI à chaque tag vX.Y.Z (ne pas y mettre d'infos perso).
APP_VERSION = "1.0.24"

# Défaut figé dans le binaire (CI peut surcharger via SLOTKEEPER_GITHUB_REPO).
_DEFAULT_GITHUB_REPO = "Sqwado/SlotKeeper"
GITHUB_REPO = (
    os.environ.get("SLOTKEEPER_GITHUB_REPO", _DEFAULT_GITHUB_REPO).strip() or _DEFAULT_GITHUB_REPO
)

# Noms d'assets publiés sur chaque Release GitHub
INSTALLER_ASSET_NAME = "SlotKeeper_setup.exe"
PORTABLE_ZIP_ASSET_NAME = "SlotKeeper-portable.zip"
UPDATE_JSON_ASSET_NAME = "update.json"

_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")


def update_base_url() -> str:
    """Base HTTP optionnelle pour tests locaux (ex. http://127.0.0.1:8765)."""
    return os.environ.get("SLOTKEEPER_UPDATE_BASE_URL", "").strip().rstrip("/")


def allow_update_in_dev() -> bool:
    """Autorise check/prepare hors binaire frozen (tests locaux)."""
    return os.environ.get("SLOTKEEPER_ALLOW_UPDATE_IN_DEV", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def is_valid_version(value: str) -> bool:
    cleaned = value.strip().lstrip("vV")
    for sep in ("-", "+"):
        if sep in cleaned:
            cleaned = cleaned.split(sep, 1)[0]
    return bool(_VERSION_RE.match(cleaned))


def normalize_semver(value: str) -> str:
    cleaned = value.strip().lstrip("vV")
    for sep in ("-", "+"):
        if sep in cleaned:
            cleaned = cleaned.split(sep, 1)[0]
    if not _VERSION_RE.match(cleaned):
        raise ValueError(f"Version invalide : {value!r}")
    return cleaned


def github_api_latest_release_url(repo: str | None = None) -> str:
    repo = (repo or GITHUB_REPO).strip()
    return f"https://api.github.com/repos/{repo}/releases/latest"


def github_latest_update_json_url(repo: str | None = None) -> str:
    base = update_base_url()
    if base:
        return f"{base}/{UPDATE_JSON_ASSET_NAME}"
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
