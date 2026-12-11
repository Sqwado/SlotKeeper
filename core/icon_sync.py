"""Sync des icônes de jeux via SFTP (fichier icon.* dans le dossier jeu distant)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from core.config_manager import (
    ConfigManager,
    delete_stored_game_icon,
    get_icons_dir,
    persist_game_icon,
)
from core.sftp_service import SftpService

logger = logging.getLogger("slotkeeper.icon_sync")

_REMOTE_ICON_STEM = "icon"
_ICON_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".ico", ".gif"}


def _safe_stem(game_id: str) -> str:
    import re

    stem = re.sub(r"[^a-zA-Z0-9._-]+", "-", (game_id or "game").strip()) or "game"
    return stem[:80]


def _clear_icon_cache() -> None:
    try:
        from ui.game_icons import clear_icon_cache

        clear_icon_cache()
    except Exception:
        pass


def find_stored_game_icon(game_id: str) -> str:
    """Chemin AppData de l'icône locale, ou ""."""
    stem = _safe_stem(game_id)
    for path in sorted(get_icons_dir().glob(f"{stem}.*")):
        if path.suffix.lower() in _ICON_SUFFIXES and path.is_file():
            return str(path.resolve())
    return ""


def game_icon_remote_path(
    sftp: SftpService, username: str, game_id: str, icon_file: str
) -> str:
    name = Path(str(icon_file or "").strip()).name
    if not name:
        name = f"{_REMOTE_ICON_STEM}.png"
    return f"{sftp.game_dir_path(username, game_id).rstrip('/')}/{name}"


def _list_remote_icon_names(sftp: SftpService, username: str, game_id: str) -> list[str]:
    game_dir = sftp.game_dir_path(username, game_id)
    if not sftp.exists(game_dir):
        return []
    found: list[str] = []
    try:
        names = sftp.listdir(game_dir)
    except Exception:  # noqa: BLE001
        return []
    for name in names:
        path = Path(name)
        if path.stem.lower() != _REMOTE_ICON_STEM:
            continue
        if path.suffix.lower() not in _ICON_SUFFIXES:
            continue
        found.append(name)
    return found


def remove_remote_game_icons(
    sftp: SftpService, username: str, game_id: str
) -> None:
    game_dir = sftp.game_dir_path(username, game_id)
    for name in _list_remote_icon_names(sftp, username, game_id):
        remote = f"{game_dir.rstrip('/')}/{name}"
        try:
            sftp.remove_path(remote)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Suppression icône distante %s : %s", remote, exc)


def upload_game_icon(
    sftp: SftpService,
    username: str,
    game_id: str,
    local_icon_path: str,
) -> str:
    """
    Pousse l'icône locale vers {game_dir}/icon.ext.
    Retourne le nom de fichier distant (ex. icon.png), ou "" si aucune icône.
    """
    source = str(local_icon_path or "").strip()
    if not source:
        remove_remote_game_icons(sftp, username, game_id)
        return ""

    local = Path(source)
    if not local.is_file():
        remove_remote_game_icons(sftp, username, game_id)
        return ""

    suffix = local.suffix.lower()
    if suffix not in _ICON_SUFFIXES:
        raise ValueError(f"Format d'icône non supporté : {suffix or '(sans extension)'}")

    game_dir = sftp.game_dir_path(username, game_id)
    sftp.ensure_remote_dir(game_dir)
    remove_remote_game_icons(sftp, username, game_id)
    icon_file = f"{_REMOTE_ICON_STEM}{suffix}"
    remote = f"{game_dir.rstrip('/')}/{icon_file}"
    sftp.upload_path(str(local), remote)
    return icon_file


def resolve_remote_icon_file(
    sftp: SftpService,
    username: str,
    game_id: str,
    preferred: str = "",
) -> str:
    """Nom de fichier distant (icon.ext) : catalogue, sinon scan du dossier jeu."""
    name = Path(str(preferred or "").strip()).name
    if name:
        remote = game_icon_remote_path(sftp, username, game_id, name)
        if sftp.exists(remote):
            return name
    found = _list_remote_icon_names(sftp, username, game_id)
    if not found:
        return ""
    # Préférer png puis le premier trouvé
    for candidate in found:
        if candidate.lower().endswith(".png"):
            return candidate
    return found[0]


def _local_needs_refresh(local: Path, remote_mtime: float, remote_size: int) -> bool:
    if not local.is_file():
        return True
    try:
        st = local.stat()
    except OSError:
        return True
    if remote_size > 0 and int(st.st_size) != int(remote_size):
        return True
    if remote_mtime and st.st_mtime < remote_mtime - 1:
        return True
    return False


def download_game_icon(
    sftp: SftpService,
    username: str,
    game_id: str,
    icon_file: str = "",
    *,
    force: bool = False,
) -> str:
    """Télécharge / rafraîchit l'icône Cloud → AppData (jeux liés ou non)."""
    name = resolve_remote_icon_file(sftp, username, game_id, icon_file)
    if not name:
        return find_stored_game_icon(game_id)

    remote = game_icon_remote_path(sftp, username, game_id, name)
    if not sftp.exists(remote):
        return find_stored_game_icon(game_id)

    suffix = Path(name).suffix.lower()
    if suffix not in _ICON_SUFFIXES:
        return find_stored_game_icon(game_id)

    stem = _safe_stem(game_id)
    dest = get_icons_dir() / f"{stem}{suffix}"

    remote_mtime = 0.0
    remote_size = 0
    try:
        attrs = sftp.stat(remote)
        remote_mtime = float(getattr(attrs, "st_mtime", 0) or 0)
        remote_size = int(getattr(attrs, "st_size", 0) or 0)
    except Exception:  # noqa: BLE001
        pass

    if not force and not _local_needs_refresh(dest, remote_mtime, remote_size):
        return str(dest.resolve())

    for old in get_icons_dir().glob(f"{stem}.*"):
        if old.resolve() == dest.resolve():
            continue
        if old.suffix.lower() in _ICON_SUFFIXES:
            try:
                old.unlink(missing_ok=True)
            except OSError:
                pass

    sftp.download_path(remote, str(dest))
    _clear_icon_cache()
    return str(dest.resolve())


def sync_icons_from_catalog(
    sftp: SftpService,
    config: ConfigManager,
    catalog: dict[str, Any],
    username: str,
) -> dict[str, str]:
    """
    Pour TOUS les jeux du catalogue (liés ou Cloud-only) :
    - récupère / met à jour l'icône en AppData
    - backfill icon_file catalogue si découvert sur le serveur
    - pousse les icônes locales liées encore absentes du Cloud
    Retourne {game_id: chemin_local}.
    """
    games = catalog.get("games") or {}
    if not isinstance(games, dict):
        return {}

    icon_paths: dict[str, str] = {}
    installed = config.get_installed_games(username)
    dirty_local = False
    dirty_catalog = False

    for game_id, entry in games.items():
        if not isinstance(entry, dict):
            continue
        preferred = str(entry.get("icon_file") or "").strip()
        try:
            # Résout icon_file catalogue OU scan icon.* distant (jeu non lié inclus)
            local = download_game_icon(sftp, username, game_id, preferred)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Download icône %s : %s", game_id, exc)
            continue
        if not local:
            continue

        icon_paths[game_id] = local

        # Backfill catalogue si icon_file manquant mais fichier présent sur le serveur
        if not preferred:
            discovered = resolve_remote_icon_file(sftp, username, game_id, "")
            if discovered:
                entry["icon_file"] = discovered
                dirty_catalog = True

        local_game = installed.get(game_id)
        if isinstance(local_game, dict):
            if str(local_game.get("icon_path") or "").strip() != local:
                local_game["icon_path"] = local
                dirty_local = True

    # Migration : icône locale liée sans icon_file catalogue → upload
    for game_id, local_game in installed.items():
        if not isinstance(local_game, dict):
            continue
        entry = games.get(game_id)
        if not isinstance(entry, dict):
            continue
        if str(entry.get("icon_file") or "").strip():
            continue
        local_icon = str(local_game.get("icon_path") or "").strip() or find_stored_game_icon(
            game_id
        )
        if not local_icon or not Path(local_icon).is_file():
            continue
        try:
            icon_file = push_icon_for_game(sftp, username, game_id, local_icon)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Upload icône %s : %s", game_id, exc)
            continue
        if not icon_file:
            continue
        entry["icon_file"] = icon_file
        icon_paths[game_id] = find_stored_game_icon(game_id) or local_icon
        dirty_catalog = True

    if dirty_local:
        config.save()
        _clear_icon_cache()
    if dirty_catalog:
        from core.catalog_service import CatalogService

        CatalogService(sftp).write_catalog(username, catalog)
    return icon_paths


def push_icon_for_game(
    sftp: SftpService,
    username: str,
    game_id: str,
    local_icon_path: str | None = None,
) -> str:
    """
    Upload depuis le chemin fourni, ou depuis AppData si omis.
    Retourne icon_file catalogue.
    """
    path = str(local_icon_path or "").strip() or find_stored_game_icon(game_id)
    if not path:
        remove_remote_game_icons(sftp, username, game_id)
        delete_stored_game_icon(game_id)
        return ""
    # Garantit la copie AppData avant upload
    stored = persist_game_icon(game_id, path)
    return upload_game_icon(sftp, username, game_id, stored)
