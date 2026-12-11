"""Sync des icônes de jeux via SFTP (fichier icon.* dans le dossier jeu distant)."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from core.config_manager import (
    ConfigManager,
    delete_stored_game_icon,
    get_icons_dir,
    persist_game_icon,
)
from core.sftp_service import DEFAULT_GAME_ICON_FILE, SftpService

logger = logging.getLogger("slotkeeper.icon_sync")

_REMOTE_ICON_STEM = "icon"
_ICON_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".ico", ".gif"}


def _safe_stem(game_id: str) -> str:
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
    name = Path(str(icon_file or "").strip()).name or DEFAULT_GAME_ICON_FILE
    return f"{sftp.game_dir_path(username, game_id).rstrip('/')}/{name}"


def _list_remote_icon_names(sftp: SftpService, username: str, game_id: str) -> list[str]:
    game_dir = sftp.game_dir_path(username, game_id)
    if not sftp.exists(game_dir):
        return []
    try:
        names = sftp.listdir(game_dir)
    except Exception:  # noqa: BLE001
        return []
    found: list[str] = []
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
    local = Path(source) if source else None
    if local is None or not local.is_file():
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
    if name and sftp.exists(game_icon_remote_path(sftp, username, game_id, name)):
        return name
    found = _list_remote_icon_names(sftp, username, game_id)
    if not found:
        return ""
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
    return bool(remote_mtime and st.st_mtime < remote_mtime - 1)


def _remote_file_meta(sftp: SftpService, remote: str) -> tuple[float, int]:
    try:
        attrs = sftp.stat(remote)
        return (
            float(getattr(attrs, "st_mtime", 0) or 0),
            int(getattr(attrs, "st_size", 0) or 0),
        )
    except Exception:  # noqa: BLE001
        return 0.0, 0


def _purge_other_local_icons(stem: str, keep: Path) -> None:
    keep_resolved = keep.resolve()
    for old in get_icons_dir().glob(f"{stem}.*"):
        if old.suffix.lower() not in _ICON_SUFFIXES:
            continue
        if old.resolve() == keep_resolved:
            continue
        try:
            old.unlink(missing_ok=True)
        except OSError:
            pass


def download_game_icon(
    sftp: SftpService,
    username: str,
    game_id: str,
    icon_file: str = "",
    *,
    force: bool = False,
) -> str:
    """Télécharge / rafraîchit l'icône Cloud → AppData (jeux liés ou non)."""
    fallback = find_stored_game_icon(game_id)
    name = resolve_remote_icon_file(sftp, username, game_id, icon_file)
    if not name:
        return fallback

    remote = game_icon_remote_path(sftp, username, game_id, name)
    suffix = Path(name).suffix.lower()
    if suffix not in _ICON_SUFFIXES or not sftp.exists(remote):
        return fallback

    stem = _safe_stem(game_id)
    dest = get_icons_dir() / f"{stem}{suffix}"
    remote_mtime, remote_size = _remote_file_meta(sftp, remote)
    if not force and not _local_needs_refresh(dest, remote_mtime, remote_size):
        return str(dest.resolve())

    _purge_other_local_icons(stem, dest)
    sftp.download_path(remote, str(dest))
    _clear_icon_cache()
    return str(dest.resolve())


def _apply_local_icon_path(
    installed: dict[str, Any], game_id: str, local: str
) -> bool:
    local_game = installed.get(game_id)
    if not isinstance(local_game, dict):
        return False
    if str(local_game.get("icon_path") or "").strip() == local:
        return False
    local_game["icon_path"] = local
    return True


def _backfill_catalog_icon_file(
    sftp: SftpService,
    username: str,
    game_id: str,
    entry: dict[str, Any],
    preferred: str,
) -> bool:
    if preferred:
        return False
    discovered = resolve_remote_icon_file(sftp, username, game_id, "")
    if not discovered:
        return False
    entry["icon_file"] = discovered
    return True


def _pull_catalog_icons(
    sftp: SftpService,
    username: str,
    games: dict[str, Any],
    installed: dict[str, Any],
) -> tuple[dict[str, str], bool, bool]:
    """Download Cloud → AppData pour chaque entrée catalogue."""
    icon_paths: dict[str, str] = {}
    dirty_local = False
    dirty_catalog = False

    for game_id, entry in games.items():
        if not isinstance(entry, dict):
            continue
        preferred = str(entry.get("icon_file") or "").strip()
        try:
            local = download_game_icon(sftp, username, game_id, preferred)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Download icône %s : %s", game_id, exc)
            continue
        if not local:
            continue
        icon_paths[game_id] = local
        if _backfill_catalog_icon_file(sftp, username, game_id, entry, preferred):
            dirty_catalog = True
        if _apply_local_icon_path(installed, game_id, local):
            dirty_local = True
    return icon_paths, dirty_local, dirty_catalog


def _local_icon_candidate(local_game: dict[str, Any], game_id: str) -> str:
    path = str(local_game.get("icon_path") or "").strip() or find_stored_game_icon(
        game_id
    )
    if path and Path(path).is_file():
        return path
    return ""


def _try_push_missing_icon(
    sftp: SftpService,
    username: str,
    game_id: str,
    local_game: dict[str, Any],
    entry: dict[str, Any],
    icon_paths: dict[str, str],
) -> bool:
    if str(entry.get("icon_file") or "").strip():
        return False
    local_icon = _local_icon_candidate(local_game, game_id)
    if not local_icon:
        return False
    try:
        icon_file = push_icon_for_game(sftp, username, game_id, local_icon)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Upload icône %s : %s", game_id, exc)
        return False
    if not icon_file:
        return False
    entry["icon_file"] = icon_file
    icon_paths[game_id] = find_stored_game_icon(game_id) or local_icon
    return True


def _push_missing_local_icons(
    sftp: SftpService,
    username: str,
    games: dict[str, Any],
    installed: dict[str, Any],
    icon_paths: dict[str, str],
) -> bool:
    """Upload des icônes locales liées encore absentes du catalogue."""
    dirty_catalog = False
    for game_id, local_game in installed.items():
        if not isinstance(local_game, dict):
            continue
        entry = games.get(game_id)
        if not isinstance(entry, dict):
            continue
        if _try_push_missing_icon(
            sftp, username, game_id, local_game, entry, icon_paths
        ):
            dirty_catalog = True
    return dirty_catalog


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

    installed = config.get_installed_games(username)
    icon_paths, dirty_local, dirty_catalog = _pull_catalog_icons(
        sftp, username, games, installed
    )
    if _push_missing_local_icons(sftp, username, games, installed, icon_paths):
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
    stored = persist_game_icon(game_id, path)
    return upload_game_icon(sftp, username, game_id, stored)
