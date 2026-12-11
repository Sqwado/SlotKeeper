"""Gestion multi-utilisateurs et catalogue distant games_catalog.json."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from core.config_manager import expand_env_path, normalize_to_template
from core.sftp_service import SftpService

HEX_ID_RE = re.compile(r"^[0-9A-Fa-f]{6,16}$")


class CatalogService:
    """Lecture/écriture du catalogue distant et résolution de chemins."""

    def __init__(self, sftp: SftpService) -> None:
        self.sftp = sftp

    def ensure_user_structure(self, username: str) -> None:
        root = self.sftp.user_root(username)
        self.sftp.ensure_remote_dir(f"{root}/games")
        catalog = self.sftp.catalog_path(username)
        if not self.sftp.exists(catalog):
            self.write_catalog(username, {"user": username, "games": {}})

    def list_remote_users(self) -> list[str]:
        users_root = f"{self.sftp.remote_root}/users"
        if not self.sftp.exists(users_root):
            self.sftp.ensure_remote_dir(users_root)
            return []
        return sorted(self.sftp.listdir(users_root))

    def read_catalog(self, username: str) -> dict[str, Any]:
        self.ensure_user_structure(username)
        path = self.sftp.catalog_path(username)
        raw = self.sftp.read_text(path)
        if not raw.strip():
            # Concurrent write possible — ne pas traiter comme catalogue valide
            return {"user": username, "games": {}, "_empty_read": True}
        data = json.loads(raw)
        data.setdefault("user", username)
        data.setdefault("games", {})
        return data

    def _reject_empty_overwrite(self, username: str, catalog: dict[str, Any]) -> None:
        if catalog.get("games"):
            return
        path = self.sftp.catalog_path(username)
        if not self.sftp.exists(path):
            return
        current = self.sftp.read_text(path)
        if not current.strip():
            return
        try:
            existing = json.loads(current)
        except json.JSONDecodeError:
            return
        if existing.get("games"):
            raise RuntimeError(
                "Refus d'écrire un catalogue vide par-dessus un catalogue non vide."
            )

    def write_catalog(self, username: str, catalog: dict[str, Any]) -> None:
        # Refuse d'écraser un catalogue réel avec un snapshot vide issu d'une lecture foireuse
        if catalog.pop("_empty_read", False):
            raise RuntimeError(
                "Catalogue distant temporairement illisible — réessayez dans un instant."
            )
        self._reject_empty_overwrite(username, catalog)
        path = self.sftp.catalog_path(username)
        payload = json.dumps(catalog, indent=2, ensure_ascii=False)
        self.sftp.write_text(path, payload)

    def upsert_game_entry(
        self,
        username: str,
        game_id: str,
        name: str,
        exe_name: str,
        save_template_path: str,
        is_single_file: bool,
        machine_name: str,
    ) -> dict[str, Any]:
        catalog = self.read_catalog(username)
        existing = catalog.get("games", {}).get(game_id, {})
        catalog["games"][game_id] = {
            "name": name,
            "exe_name": exe_name,
            "save_template_path": save_template_path,
            "is_single_file": is_single_file,
            "created_by": existing.get("created_by") or machine_name,
            "updated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        }
        self.write_catalog(username, catalog)
        return catalog["games"][game_id]

    def remove_game_entry(self, username: str, game_id: str) -> None:
        catalog = self.read_catalog(username)
        if game_id in catalog.get("games", {}):
            del catalog["games"][game_id]
            self.write_catalog(username, catalog)

    def get_unlinked_games(
        self,
        username: str,
        installed_game_ids: set[str] | list[str],
        catalog: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        # catalog déjà chargé évite une 2ᵉ lecture SFTP
        data = catalog if catalog is not None else self.read_catalog(username)
        installed = set(installed_game_ids)
        return {
            game_id: info
            for game_id, info in data.get("games", {}).items()
            if game_id not in installed
        }

    @staticmethod
    def build_template_from_local(local_save_path: str) -> tuple[str, bool]:
        path = Path(expand_env_path(local_save_path))
        is_file = path.is_file()
        template = normalize_to_template(str(path))
        return template, is_file

    @staticmethod
    def expand_template(template_path: str) -> str:
        return expand_env_path(template_path)

    @staticmethod
    def _unique_paths(paths: list[str]) -> list[str]:
        seen: set[str] = set()
        unique: list[str] = []
        for item in paths:
            key = item.lower()
            if key in seen:
                continue
            seen.add(key)
            unique.append(item)
        return unique

    @staticmethod
    def _hex_id_parent_suffix(parts: list[str], idx: int) -> tuple[Path, Path] | None:
        parent = Path(*parts[:idx]) if idx > 0 else Path(parts[0])
        if not parent.exists() or not parent.is_dir():
            return None
        suffix = Path(*parts[idx + 1 :]) if idx + 1 < len(parts) else Path()
        return parent, suffix

    @staticmethod
    def _hex_candidates_at(parent: Path, suffix: Path) -> list[str]:
        found: list[str] = []
        for child in parent.iterdir():
            if not child.is_dir() or not HEX_ID_RE.match(child.name):
                continue
            candidate = child / suffix if str(suffix) else child
            if candidate.exists():
                found.append(str(candidate))
        return found

    @staticmethod
    def _hex_profile_alternatives(path: Path) -> list[str]:
        parts = list(path.parts)
        alternatives: list[str] = []
        for idx, part in enumerate(parts):
            if not HEX_ID_RE.match(part):
                continue
            pair = CatalogService._hex_id_parent_suffix(parts, idx)
            if pair is None:
                continue
            parent, suffix = pair
            alternatives.extend(CatalogService._hex_candidates_at(parent, suffix))
        return CatalogService._unique_paths(alternatives)

    @staticmethod
    def _fallback_missing_path(path: Path, result: dict[str, Any]) -> dict[str, Any]:
        parent = path.parent
        result["missing_parents"] = not path.exists()
        result["suggested"] = str(path)
        if parent.exists() or any(
            Path(expand_env_path(f"%{var}%")).exists()
            for var in ("LOCALAPPDATA", "APPDATA", "USERPROFILE")
        ):
            result["candidates"] = [str(path)]
        return result

    @staticmethod
    def resolve_save_candidates(template_path: str) -> dict[str, Any]:
        """Résout intelligemment un save_template_path sur le PC local."""
        path = Path(expand_env_path(template_path))
        result: dict[str, Any] = {
            "expanded": str(path),
            "exists": path.exists(),
            "candidates": [],
            "missing_parents": False,
            "suggested": str(path),
        }
        if path.exists():
            result["candidates"] = [str(path)]
            result["suggested"] = str(path)
            return result

        unique = CatalogService._hex_profile_alternatives(path)
        result["candidates"] = unique
        if unique:
            result["suggested"] = unique[0]
            result["exists"] = True
            return result
        return CatalogService._fallback_missing_path(path, result)

    @staticmethod
    def create_local_save_path(target: str, is_single_file: bool) -> str:
        path = Path(expand_env_path(target))
        if is_single_file:
            # Ne jamais créer un fichier save vide (crash jeux / upload 0 octet)
            path.parent.mkdir(parents=True, exist_ok=True)
        else:
            path.mkdir(parents=True, exist_ok=True)
        return str(path)
