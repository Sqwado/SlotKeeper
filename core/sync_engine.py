"""Logique de synchronisation Local ↔ Cloud avec backups et archives."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Callable

from core.config_manager import expand_env_path
from core.sftp_service import PathMetadata, SftpService, content_signature

# Noms exclus du contenu « save active » à la racine d'un jeu
_ROOT_EXCLUDED = frozenset({"archive", "data"})


class SyncDecision(str, Enum):
    KEEP_LOCAL = "keep_local"
    TAKE_CLOUD = "take_cloud"
    IGNORE = "ignore"


class CompareResult(str, Enum):
    EQUAL = "equal"
    DIFFERENT = "different"
    LOCAL_ONLY = "local_only"
    CLOUD_ONLY = "cloud_only"
    MISSING_BOTH = "missing_both"


@dataclass
class SyncComparison:
    game_id: str
    local: PathMetadata
    cloud: PathMetadata
    result: CompareResult

    def needs_user_choice(self) -> bool:
        return self.result == CompareResult.DIFFERENT


ProgressCallback = Callable[[str, int, int], None]


def collect_local_metadata(local_path: str) -> PathMetadata:
    path = Path(expand_env_path(local_path))
    meta = PathMetadata(path=str(path))
    if not path.exists():
        return meta

    meta.exists = True
    meta.is_file = path.is_file()
    entries: list[tuple[str, int]] = []

    if path.is_file():
        try:
            st = path.stat()
        except OSError:
            return meta
        meta.file_count = 1
        meta.total_size = st.st_size
        meta.latest_mtime = st.st_mtime
        meta.content_sig = content_signature([(path.name, st.st_size)])
        return meta

    latest = 0.0
    count = 0
    size = 0
    for file_path in path.rglob("*"):
        try:
            if not file_path.is_file():
                continue
            st = file_path.stat()
        except OSError:
            continue
        count += 1
        size += st.st_size
        if st.st_mtime > latest:
            latest = st.st_mtime
        rel = file_path.relative_to(path).as_posix()
        entries.append((rel, st.st_size))

    meta.file_count = count
    meta.total_size = size
    meta.latest_mtime = latest
    meta.content_sig = content_signature(entries)
    return meta


def format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} o"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} Ko"
    return f"{num_bytes / (1024 * 1024):.2f} Mo"


def format_mtime(mtime: float) -> str:
    if not mtime:
        return "—"
    return datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")


class SyncEngine:
    """Compare et synchronise les sauvegardes locales et distantes."""

    def __init__(self, sftp: SftpService) -> None:
        self.sftp = sftp

    def compare(
        self,
        game_id: str,
        local_save_path: str,
        username: str,
    ) -> SyncComparison:
        local_meta = collect_local_metadata(local_save_path)
        remote_data = self.resolve_remote_save_path(username, game_id)
        if remote_data:
            cloud_meta = self._cloud_metadata_for_compare(remote_data, username, game_id)
        else:
            cloud_meta = PathMetadata(path=self.sftp.game_data_path(username, game_id))

        if not local_meta.exists and not cloud_meta.exists:
            result = CompareResult.MISSING_BOTH
        elif local_meta.exists and not cloud_meta.exists:
            result = CompareResult.LOCAL_ONLY
        elif cloud_meta.exists and not local_meta.exists:
            result = CompareResult.CLOUD_ONLY
        elif self._metadata_equal(local_meta, cloud_meta):
            result = CompareResult.EQUAL
        else:
            result = CompareResult.DIFFERENT

        return SyncComparison(
            game_id=game_id,
            local=local_meta,
            cloud=cloud_meta,
            result=result,
        )

    def _cloud_metadata_for_compare(
        self,
        remote_path: str,
        username: str,
        game_id: str,
    ) -> PathMetadata:
        """Métadonnées Cloud sans compter archive/ (évite des conflits faux)."""
        game_dir = self.sftp.game_dir_path(username, game_id).rstrip("/")
        if remote_path.rstrip("/") != game_dir:
            return self.sftp.collect_metadata(remote_path)
        return self._metadata_excluding_names(remote_path, set(_ROOT_EXCLUDED) - {"data"})

    @staticmethod
    def _metadata_equal(a: PathMetadata, b: PathMetadata) -> bool:
        """Égalité sur empreinte contenu (chemins + tailles), pas seulement totaux."""
        if a.file_count != b.file_count:
            return False
        if a.total_size != b.total_size:
            return False
        if a.content_sig and b.content_sig:
            return a.content_sig == b.content_sig
        return True

    def upload_local_to_cloud(
        self,
        game_id: str,
        local_save_path: str,
        username: str,
        max_archives: int = 5,
        progress: ProgressCallback | None = None,
        archive_existing: bool = True,
    ) -> None:
        local = Path(expand_env_path(local_save_path))
        if not local.exists():
            raise FileNotFoundError(f"Sauvegarde locale introuvable : {local}")

        remote_data = self.sftp.game_data_path(username, game_id)
        remote_archive = self.sftp.game_archive_path(username, game_id)
        game_dir = self.sftp.game_dir_path(username, game_id)

        # Upload atomique : staging → archive ancien data/ → promote
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")
        remote_tmp = f"{remote_data.rstrip('/')}.tmp-{stamp}"

        if self.sftp.exists(remote_tmp):
            self.sftp.remove_path(remote_tmp)

        try:
            if local.is_file():
                self.sftp.ensure_remote_dir(remote_tmp)
                remote_file = f"{remote_tmp.rstrip('/')}/{local.name}"
                self.sftp.upload_path(str(local), remote_file, progress=progress)
            else:
                self.sftp.upload_path(str(local), remote_tmp, progress=progress)

            if archive_existing:
                self._archive_existing_cloud_save(
                    game_dir=game_dir,
                    remote_data=remote_data,
                    remote_archive=remote_archive,
                    max_archives=max_archives,
                )
            elif self.sftp.exists(remote_data):
                self.sftp.remove_path(remote_data)

            self.sftp.rename(remote_tmp, remote_data)
        except Exception:
            if self.sftp.exists(remote_tmp):
                try:
                    self.sftp.remove_path(remote_tmp)
                except Exception:  # noqa: BLE001
                    pass
            raise

    def _archive_existing_cloud_save(
        self,
        game_dir: str,
        remote_data: str,
        remote_archive: str,
        max_archives: int,
    ) -> None:
        """Archive data/ ou, à défaut, le contenu legacy à la racine du jeu."""
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")
        dest = f"{remote_archive.rstrip('/')}/{stamp}"

        if self.sftp.exists(remote_data) and (
            self._remote_has_files(remote_data) or self.sftp.listdir(remote_data)
        ):
            self.sftp.ensure_remote_dir(remote_archive)
            self.sftp.rename(remote_data, dest)
            self._prune_archives(remote_archive, max_archives)
            return

        if not self.sftp.exists(game_dir):
            return
        root_names = [
            n
            for n in self.sftp.listdir(game_dir)
            if n.lower() not in _ROOT_EXCLUDED
        ]
        if not root_names:
            return
        self.sftp.ensure_remote_dir(dest)
        for name in root_names:
            src = f"{game_dir.rstrip('/')}/{name}"
            self.sftp.rename(src, f"{dest.rstrip('/')}/{name}")
        self._prune_archives(remote_archive, max_archives)

    def _remote_has_files(self, remote_path: str) -> bool:
        meta = self.sftp.collect_metadata(remote_path)
        return bool(meta.exists and (meta.is_file or meta.file_count > 0))

    def _metadata_excluding_names(self, remote_dir: str, excluded: set[str]) -> PathMetadata:
        meta = PathMetadata(path=remote_dir)
        if not self.sftp.exists(remote_dir):
            return meta
        excluded_l = {n.lower() for n in excluded}
        latest = 0.0
        count = 0
        size = 0
        entries: list[tuple[str, int]] = []
        any_entry = False
        for name in self.sftp.listdir(remote_dir):
            if name.lower() in excluded_l:
                continue
            any_entry = True
            child = f"{remote_dir.rstrip('/')}/{name}"
            child_meta = self.sftp.collect_metadata(child)
            if child_meta.is_file:
                count += 1
                sz = int(child_meta.total_size or 0)
                size += sz
                latest = max(latest, float(child_meta.latest_mtime or 0))
                entries.append((name, sz))
            else:
                count += int(child_meta.file_count or 0)
                size += int(child_meta.total_size or 0)
                latest = max(latest, float(child_meta.latest_mtime or 0))
                for rel, sz in self.sftp.list_file_entries(child):
                    entries.append((f"{name}/{rel}", sz))
        if not any_entry and count == 0:
            return meta
        meta.exists = count > 0
        meta.file_count = count
        meta.total_size = size
        meta.latest_mtime = latest
        meta.content_sig = content_signature(entries)
        return meta

    def resolve_remote_save_path(self, username: str, game_id: str) -> str | None:
        """Chemin distant utilisable : data/, racine du jeu, ou dernière archive."""
        game_dir = self.sftp.game_dir_path(username, game_id)
        remote_data = f"{game_dir.rstrip('/')}/data"

        if self.sftp.exists(remote_data) and self._remote_has_files(remote_data):
            return remote_data

        if self.sftp.exists(remote_data) and self.sftp.listdir(remote_data):
            return remote_data

        if self.sftp.exists(game_dir):
            root_meta = self._metadata_excluding_names(game_dir, set(_ROOT_EXCLUDED))
            if root_meta.exists and root_meta.file_count > 0:
                return game_dir

        archive_root = f"{game_dir.rstrip('/')}/archive"
        if not self.sftp.exists(archive_root):
            return None
        entries = sorted(self.sftp.listdir(archive_root), reverse=True)
        for name in entries:
            candidate = f"{archive_root.rstrip('/')}/{name}"
            if self._remote_has_files(candidate) or bool(self.sftp.listdir(candidate)):
                return candidate
        return None

    def cloud_save_exists(self, username: str, game_id: str) -> bool:
        return self.resolve_remote_save_path(username, game_id) is not None

    def download_cloud_to_local(
        self,
        game_id: str,
        local_save_path: str,
        username: str,
        keep_local_backup: bool = True,
        progress: ProgressCallback | None = None,
        is_single_file: bool | None = None,
    ) -> None:
        remote_data = self.resolve_remote_save_path(username, game_id)
        if not remote_data:
            game_dir = self.sftp.game_dir_path(username, game_id)
            listing = ""
            if self.sftp.exists(game_dir):
                try:
                    listing = ", ".join(self.sftp.listdir(game_dir)) or "(vide)"
                except Exception:  # noqa: BLE001
                    listing = "(lecture impossible)"
            else:
                listing = "(dossier jeu absent via SFTP)"
            raise FileNotFoundError(
                "Sauvegarde Cloud introuvable pour ce jeu.\n"
                f"Remote root : {self.sftp.remote_root}\n"
                f"Dossier jeu : {game_dir}\n"
                f"Contenu vu via SFTP : {listing}\n"
                "Si le dossier apparaît bien sur Z:\\ mais pas ici, le Remote root "
                "SFTP ne pointe probablement pas vers le même emplacement que le partage."
            )

        local = Path(expand_env_path(local_save_path))
        cloud_meta = self.sftp.collect_metadata(remote_data)
        game_dir = self.sftp.game_dir_path(username, game_id)
        from_game_root = remote_data.rstrip("/") == game_dir.rstrip("/")

        # Mémoriser le type AVANT toute suppression (H2)
        was_file = local.is_file() if local.exists() else None
        if is_single_file is not None:
            prefer_as_file = bool(is_single_file)
        elif was_file is not None:
            prefer_as_file = was_file
        else:
            prefer_as_file = bool(local.suffix)

        if local.exists() and keep_local_backup:
            self._backup_local(local)

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        staging = local.parent / f".slotkeeper_dl_{local.name}_{stamp}"
        if staging.exists():
            if staging.is_file():
                staging.unlink()
            else:
                shutil.rmtree(staging)

        try:
            # Racine jeu : préférer data/ si présent
            if from_game_root:
                data_path = f"{remote_data.rstrip('/')}/data"
                if self.sftp.exists(data_path) and self._remote_has_files(data_path):
                    remote_data = data_path
                    from_game_root = False
                    cloud_meta = self.sftp.collect_metadata(remote_data)

            if cloud_meta.is_file:
                staging.parent.mkdir(parents=True, exist_ok=True)
                self.sftp.download_path(remote_data, str(staging), progress=progress)
            else:
                listing = [
                    name
                    for name in self.sftp.listdir(remote_data)
                    if not (from_game_root and name.lower() in _ROOT_EXCLUDED)
                ]
                if prefer_as_file and len(listing) == 1:
                    staging.parent.mkdir(parents=True, exist_ok=True)
                    remote_file = f"{remote_data.rstrip('/')}/{listing[0]}"
                    self.sftp.download_path(remote_file, str(staging), progress=progress)
                else:
                    staging.mkdir(parents=True, exist_ok=True)
                    if from_game_root:
                        self._download_game_root(remote_data, str(staging), progress=progress)
                    else:
                        self.sftp.download_path(remote_data, str(staging), progress=progress)

            # Remplacement atomique une fois le staging complet
            if local.exists():
                if local.is_file():
                    local.unlink()
                else:
                    shutil.rmtree(local)
            staging.replace(local)
        except Exception:
            if staging.exists():
                try:
                    if staging.is_file():
                        staging.unlink()
                    else:
                        shutil.rmtree(staging)
                except OSError:
                    pass
            raise

    def _download_game_root(
        self,
        remote_game_dir: str,
        local_path: str,
        progress: ProgressCallback | None = None,
    ) -> None:
        """Télécharge la racine d'un jeu en ignorant archive/ (et data/ vide)."""
        local = Path(local_path)
        local.mkdir(parents=True, exist_ok=True)
        names = [
            n
            for n in self.sftp.listdir(remote_game_dir)
            if n.lower() != "archive"
        ]
        if any(n.lower() == "data" for n in names):
            data_path = f"{remote_game_dir.rstrip('/')}/data"
            if self._remote_has_files(data_path):
                self.sftp.download_path(data_path, str(local), progress=progress)
                return
            names = [n for n in names if n.lower() != "data"]

        total = len(names)
        for index, name in enumerate(names, start=1):
            remote_child = f"{remote_game_dir.rstrip('/')}/{name}"
            local_child = str(local / name)
            self.sftp.download_path(remote_child, local_child, progress=None)
            if progress:
                progress(name, index, total)

    def apply_decision(
        self,
        decision: SyncDecision,
        game_id: str,
        local_save_path: str,
        username: str,
        keep_local_backup: bool = True,
        max_archives: int = 5,
        progress: ProgressCallback | None = None,
        is_single_file: bool | None = None,
    ) -> str:
        if decision == SyncDecision.IGNORE:
            return "ignored"
        if decision == SyncDecision.KEEP_LOCAL:
            self.upload_local_to_cloud(
                game_id=game_id,
                local_save_path=local_save_path,
                username=username,
                max_archives=max_archives,
                progress=progress,
                archive_existing=True,
            )
            return "uploaded"
        if decision == SyncDecision.TAKE_CLOUD:
            self.download_cloud_to_local(
                game_id=game_id,
                local_save_path=local_save_path,
                username=username,
                keep_local_backup=keep_local_backup,
                progress=progress,
                is_single_file=is_single_file,
            )
            return "downloaded"
        return "ignored"

    def _prune_archives(self, archive_root: str, max_archives: int) -> None:
        # 0 = purger toutes les archives ; <0 = ne jamais purger
        if max_archives < 0:
            return
        entries = sorted(self.sftp.listdir(archive_root), reverse=True)
        for old in entries[max_archives:]:
            self.sftp.remove_path(f"{archive_root.rstrip('/')}/{old}")

    @staticmethod
    def _backup_local(local: Path, keep: int = 3) -> None:
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")
        if local.is_file():
            backup = local.with_name(f"{local.name}_backup_local_{stamp}")
            shutil.copy2(local, backup)
            pattern = f"{local.name}_backup_local_"
            siblings = sorted(
                (p for p in local.parent.glob(f"{local.name}_backup_local_*") if p.is_file()),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for old in siblings[keep:]:
                try:
                    old.unlink()
                except OSError:
                    pass
            _ = pattern
        else:
            backup = local.parent / f"{local.name}_backup_local_{stamp}"
            if backup.exists():
                shutil.rmtree(backup)
            shutil.copytree(local, backup)
            siblings = sorted(
                (
                    p
                    for p in local.parent.glob(f"{local.name}_backup_local_*")
                    if p.is_dir()
                ),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for old in siblings[keep:]:
                try:
                    shutil.rmtree(old)
                except OSError:
                    pass

    @staticmethod
    def comparison_to_dict(comparison: SyncComparison) -> dict[str, Any]:
        return {
            "game_id": comparison.game_id,
            "result": comparison.result.value,
            "local": comparison.local.to_dict(),
            "cloud": comparison.cloud.to_dict(),
            "local_size_label": format_size(comparison.local.total_size),
            "cloud_size_label": format_size(comparison.cloud.total_size),
            "local_mtime_label": format_mtime(comparison.local.latest_mtime),
            "cloud_mtime_label": format_mtime(comparison.cloud.latest_mtime),
        }
