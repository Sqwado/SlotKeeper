"""Lecture/écriture de local_machine.json et normalisation des chemins Windows."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import socket
import threading
from copy import deepcopy
from pathlib import Path
from typing import Any

APP_NAME = "SlotKeeper"
CONFIG_FILENAME = "local_machine.json"
_ICON_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".ico", ".gif"}

logger = logging.getLogger("slotkeeper.config")

ENV_VARS = (
    "LOCALAPPDATA",
    "APPDATA",
    "USERPROFILE",
    "PUBLIC",
    "TEMP",
    "TMP",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "PROGRAMDATA",
)

DEFAULT_CONFIG: dict[str, Any] = {
    "machine_name": "",
    "active_user": "",
    "sftp": {
        "host": "",
        "port": 22,
        "username": "",
        "private_key_path": "",
        "passphrase": "",
        "remote_root": "/saves",
    },
    "app_settings": {
        "start_with_windows": False,
        "start_minimized_to_tray": False,
        "sync_on_app_startup": True,
        "check_updates_on_startup": True,
        "keep_local_backup": True,
        "max_remote_archives": 5,
        "theme": "system",
        "language": "system",
    },
    "user_profiles": {},
}

_SAVE_LOCK = threading.Lock()


def get_config_path() -> Path:
    """Chemin de config : APPDATA\\SlotKeeper, sinon à côté de l'exécutable."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        path = Path(appdata) / APP_NAME / CONFIG_FILENAME
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    base = Path(__file__).resolve().parent.parent
    return base / CONFIG_FILENAME


def get_app_data_dir() -> Path:
    return get_config_path().parent


def get_icons_dir() -> Path:
    path = get_app_data_dir() / "icons"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _safe_icon_stem(game_id: str) -> str:
    stem = re.sub(r"[^a-zA-Z0-9._-]+", "-", (game_id or "game").strip()) or "game"
    return stem[:80]


def is_stored_game_icon(path: str | Path) -> bool:
    try:
        resolved = Path(expand_env_path(str(path))).resolve()
        return resolved.is_relative_to(get_icons_dir().resolve())
    except (OSError, ValueError):
        return False


def _clear_icon_ui_cache() -> None:
    try:
        from ui.game_icons import clear_icon_cache

        clear_icon_cache()
    except Exception:
        pass


def delete_stored_game_icon(game_id: str) -> None:
    """Supprime les copies d'icône AppData pour ce jeu."""
    stem = _safe_icon_stem(game_id)
    icons = get_icons_dir()
    for path in icons.glob(f"{stem}.*"):
        if path.suffix.lower() in _ICON_SUFFIXES:
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                logger.warning("Impossible de supprimer l'icône %s : %s", path, exc)
    _clear_icon_ui_cache()


def _resolve_icon_source(source_path: str) -> Path:
    source = Path(expand_env_path(source_path))
    if not source.is_file():
        raise FileNotFoundError(f"Image d'icône introuvable : {source}")
    suffix = source.suffix.lower()
    if suffix not in _ICON_SUFFIXES:
        raise ValueError(f"Format d'icône non supporté : {suffix or '(sans extension)'}")
    return source


def _unlink_icon_siblings(stem: str, *, keep: Path) -> None:
    """Supprime les autres copies AppData du même jeu (sans clear cache)."""
    keep_resolved = keep.resolve()
    for path in get_icons_dir().glob(f"{stem}.*"):
        if path.suffix.lower() not in _ICON_SUFFIXES:
            continue
        if path.resolve() == keep_resolved:
            continue
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("Impossible de supprimer l'icône %s : %s", path, exc)


def persist_game_icon(game_id: str, source_path: str) -> str:
    """
    Copie l'image dans %APPDATA%\\SlotKeeper\\icons\\{game_id}.ext.
    Retourne le chemin stocké (absolu), ou "" si source vide.
    """
    source_raw = str(source_path or "").strip()
    if not source_raw:
        delete_stored_game_icon(game_id)
        return ""

    source = _resolve_icon_source(source_raw)
    stem = _safe_icon_stem(game_id)

    # Déjà la copie AppData de ce jeu → garder
    if is_stored_game_icon(source) and source.stem == stem:
        return str(source.resolve())

    _unlink_icon_siblings(stem, keep=source)
    dest = get_icons_dir() / f"{stem}{source.suffix.lower()}"
    if source.resolve() != dest.resolve():
        shutil.copy2(source, dest)
    _clear_icon_ui_cache()
    return str(dest.resolve())


def expand_env_path(path: str) -> str:
    """Développe %VAR% et ~ dans un chemin Windows."""
    if not path:
        return path

    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        value = os.environ.get(name) or os.environ.get(name.upper()) or os.environ.get(name.lower())
        return value if value else match.group(0)

    expanded = re.sub(r"%([^%]+)%", _replace, path)
    expanded = os.path.expanduser(expanded)
    expanded = os.path.expandvars(expanded)
    return str(Path(expanded))


def normalize_to_template(path: str) -> str:
    """Remplace les préfixes utilisateur connus par des variables %ENV%."""
    if not path:
        return path

    resolved = str(Path(expand_env_path(path)))
    candidates: list[tuple[str, str]] = []

    for var in ENV_VARS:
        value = os.environ.get(var)
        if not value:
            continue
        prefix = str(Path(value))
        candidates.append((prefix, f"%{var}%"))

    candidates.sort(key=lambda item: len(item[0]), reverse=True)

    for prefix, token in candidates:
        if resolved.lower().startswith(prefix.lower()):
            remainder = resolved[len(prefix) :]
            if remainder.startswith(("\\", "/")):
                remainder = remainder[1:]
            return str(Path(token) / remainder) if remainder else token

    return resolved


def slugify_game_id(name: str) -> str:
    """Génère un identifiant de jeu stable à partir du nom affiché."""
    slug = name.strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", slug)
    slug = slug.strip("-")
    return slug or "game"


def unique_game_id(name: str, existing: set[str] | list[str]) -> str:
    """Slug unique — évite les collisions (noms non latins → « game », doublons)."""
    base = slugify_game_id(name)
    taken = {e.lower() for e in existing}
    if base.lower() not in taken:
        return base
    for index in range(2, 10_000):
        candidate = f"{base}-{index}"
        if candidate.lower() not in taken:
            return candidate
    return f"{base}-{os.getpid()}"


class ConfigManager:
    """Gestionnaire de configuration locale (local_machine.json)."""

    def __init__(self, config_path: Path | None = None) -> None:
        self.path = config_path or get_config_path()
        self.data: dict[str, Any] = deepcopy(DEFAULT_CONFIG)
        self.load()

    def load(self) -> dict[str, Any]:
        if not self.path.exists():
            return self._reset_default_config(save=True)
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                loaded = json.load(handle)
            self.data = self._merge_defaults(loaded)
            return self.data
        except (json.JSONDecodeError, OSError, TypeError) as exc:
            logger.exception("Config corrompue (%s) — restauration", exc)
            return self._restore_from_backup_or_default()

    def _reset_default_config(self, *, save: bool) -> dict[str, Any]:
        self.data = deepcopy(DEFAULT_CONFIG)
        if not self.data["machine_name"]:
            self.data["machine_name"] = socket.gethostname()
        if save:
            self.save()
        return self.data

    def _restore_from_backup_or_default(self) -> dict[str, Any]:
        backup = self.path.with_suffix(".json.bak")
        try:
            if self.path.exists():
                self.path.replace(backup)
        except OSError:
            pass
        if backup.exists():
            try:
                with backup.open("r", encoding="utf-8") as handle:
                    loaded = json.load(handle)
                self.data = self._merge_defaults(loaded)
                self.save()
                return self.data
            except (json.JSONDecodeError, OSError, TypeError):
                pass
        return self._reset_default_config(save=True)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.data, indent=2, ensure_ascii=False) + "\n"
        tmp = self.path.with_suffix(".json.tmp")
        with _SAVE_LOCK:
            with tmp.open("w", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            # Backup de la version précédente
            if self.path.exists():
                bak = self.path.with_suffix(".json.bak")
                try:
                    self.path.replace(bak)
                except OSError:
                    pass
            os.replace(tmp, self.path)

    def _merge_defaults(self, loaded: dict[str, Any]) -> dict[str, Any]:
        merged = deepcopy(DEFAULT_CONFIG)
        for key, value in loaded.items():
            if key in ("sftp", "app_settings") and isinstance(value, dict):
                merged[key].update(value)
            else:
                merged[key] = value
        if not merged.get("machine_name"):
            merged["machine_name"] = socket.gethostname()
        return merged

    # --- Accesseurs ---

    @property
    def machine_name(self) -> str:
        return self.data.get("machine_name") or socket.gethostname()

    @property
    def active_user(self) -> str:
        return self.data.get("active_user", "")

    @active_user.setter
    def active_user(self, value: str) -> None:
        cleaned = value.strip()
        self.data["active_user"] = cleaned
        if cleaned and cleaned not in self.data["user_profiles"]:
            self.data["user_profiles"][cleaned] = {"installed_games": {}}
        self.save()

    @property
    def sftp(self) -> dict[str, Any]:
        return self.data["sftp"]

    @property
    def app_settings(self) -> dict[str, Any]:
        return self.data["app_settings"]

    def update_sftp(self, **kwargs: Any) -> None:
        self.data["sftp"].update(kwargs)
        self.save()

    def update_app_settings(self, **kwargs: Any) -> None:
        self.data["app_settings"].update(kwargs)
        self.save()

    def list_users(self) -> list[str]:
        return sorted(self.data.get("user_profiles", {}).keys())

    def ensure_user(self, username: str) -> None:
        username = username.strip()
        if not username:
            return
        profiles = self.data.setdefault("user_profiles", {})
        if username not in profiles:
            profiles[username] = {"installed_games": {}}
            self.save()

    def get_installed_games(self, user: str | None = None) -> dict[str, Any]:
        user = user or self.active_user
        if not user:
            return {}
        profile = self.data.get("user_profiles", {}).get(user, {})
        return profile.get("installed_games", {})

    def get_game(self, game_id: str, user: str | None = None) -> dict[str, Any] | None:
        return self.get_installed_games(user).get(game_id)

    @staticmethod
    def _normalize_path_list(
        primary: str,
        extras: list[str] | tuple[str, ...] | None,
    ) -> list[str]:
        """Déduplique une liste de chemins et exclut le principal."""
        primary_key = expand_env_path(primary).strip().lower()
        seen: set[str] = {primary_key} if primary_key else set()
        cleaned: list[str] = []
        for raw in extras or []:
            path = str(raw or "").strip()
            if not path:
                continue
            key = expand_env_path(path).strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            cleaned.append(path)
        return cleaned

    @staticmethod
    def normalize_save_mirrors(
        primary: str,
        mirrors: list[str] | tuple[str, ...] | None,
    ) -> list[str]:
        """Déduplique les miroirs de save et exclut le chemin principal."""
        return ConfigManager._normalize_path_list(primary, mirrors)

    @staticmethod
    def normalize_extra_exes(
        primary: str,
        extras: list[str] | tuple[str, ...] | None,
    ) -> list[str]:
        """Déduplique les exe additionnels (même jeu, autres launchers)."""
        return ConfigManager._normalize_path_list(primary, extras)

    @staticmethod
    def game_save_mirrors(game: dict[str, Any] | None) -> list[str]:
        if not game:
            return []
        primary = str(game.get("local_save_path") or "")
        return ConfigManager.normalize_save_mirrors(primary, game.get("local_save_mirrors") or [])

    @staticmethod
    def game_extra_exes(game: dict[str, Any] | None) -> list[str]:
        if not game:
            return []
        primary = str(game.get("exe_path") or "")
        return ConfigManager.normalize_extra_exes(primary, game.get("extra_exes") or [])

    @staticmethod
    def game_all_save_paths(game: dict[str, Any] | None) -> list[str]:
        """Chemin principal + miroirs (ordre : primary d'abord)."""
        if not game:
            return []
        primary = str(game.get("local_save_path") or "").strip()
        paths: list[str] = []
        if primary:
            paths.append(primary)
        paths.extend(ConfigManager.game_save_mirrors(game))
        return paths

    @staticmethod
    def game_all_exe_paths(game: dict[str, Any] | None) -> list[str]:
        """Tous les exe du même jeu (primary + launchers additionnels)."""
        if not game:
            return []
        primary = str(game.get("exe_path") or "").strip()
        paths: list[str] = []
        if primary:
            paths.append(primary)
        paths.extend(ConfigManager.game_extra_exes(game))
        return paths

    @staticmethod
    def normalize_tags(raw: Any) -> list[str]:
        if not raw:
            return []
        if isinstance(raw, str):
            parts = [p.strip() for p in raw.replace(";", ",").split(",")]
        elif isinstance(raw, (list, tuple)):
            parts = [str(p).strip() for p in raw]
        else:
            return []
        seen: set[str] = set()
        out: list[str] = []
        for part in parts:
            if not part:
                continue
            key = part.lower()
            if key in seen:
                continue
            seen.add(key)
            out.append(part[:40])
        return out[:12]

    def upsert_game(
        self,
        game_id: str,
        exe_path: str,
        local_save_path: str,
        user: str | None = None,
        local_save_mirrors: list[str] | None = None,
        extra_exes: list[str] | None = None,
        icon_path: str | None = None,
        tags: list[str] | None = None,
    ) -> None:
        user = user or self.active_user
        if not user:
            raise ValueError("Aucun utilisateur actif.")
        self.ensure_user(user)
        games = self.data["user_profiles"][user].setdefault("installed_games", {})
        previous = games.get(game_id) or {}
        mirrors = self.normalize_save_mirrors(local_save_path, local_save_mirrors)
        exes = self.normalize_extra_exes(exe_path, extra_exes)
        entry: dict[str, Any] = {
            "exe_path": exe_path,
            "local_save_path": local_save_path,
        }
        if mirrors:
            entry["local_save_mirrors"] = mirrors
        if exes:
            entry["extra_exes"] = exes
        stored_icon = persist_game_icon(game_id, str(icon_path or "").strip())
        if stored_icon:
            entry["icon_path"] = stored_icon
        tag_list = self.normalize_tags(
            tags if tags is not None else previous.get("tags")
        )
        if tag_list:
            entry["tags"] = tag_list
        games[game_id] = entry
        self.save()

    def remove_game(self, game_id: str, user: str | None = None) -> None:
        user = user or self.active_user
        games = self.get_installed_games(user)
        if game_id in games:
            delete_stored_game_icon(game_id)
            del self.data["user_profiles"][user]["installed_games"][game_id]
            self.save()

    def get_expanded_private_key_path(self) -> str:
        return expand_env_path(self.sftp.get("private_key_path", ""))

    def get_expanded_save_path(self, path: str) -> str:
        return expand_env_path(path)
