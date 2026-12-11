"""Logique de synchronisation Local ↔ Cloud avec backups et archives."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Callable

from core.config_manager import expand_env_path
from core.sftp_service import PathMetadata, SftpService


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

    if path.is_file():
        meta.file_count = 1
        meta.total_size = path.stat().st_size
        meta.latest_mtime = path.stat().st_mtime
        return meta

    latest = 0.0
    count = 0
    size = 0
    for file_path in path.rglob("*"):
        if not file_path.is_file():
            continue
        count += 1
        st = file_path.stat()
        size += st.st_size
        if st.st_mtime > latest:
            latest = st.st_mtime

    meta.file_count = count
    meta.total_size = size
    meta.latest_mtime = latest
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
        remote_data = self.sftp.game_data_path(username, game_id)
        cloud_meta = self.sftp.collect_metadata(remote_data)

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

    @staticmethod
    def _metadata_equal(a: PathMetadata, b: PathMetadata) -> bool:
        if a.file_count != b.file_count:
            return False
        if a.total_size != b.total_size:
            return False
        # Tolérance 2s pour les différences de timestamps FS / SFTP
        if abs(a.latest_mtime - b.latest_mtime) > 2.0:
            return False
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

        if archive_existing and self.sftp.exists(remote_data):
            stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            dest = f"{remote_archive}/{stamp}"
            self.sftp.ensure_remote_dir(remote_archive)
            self.sftp.rename(remote_data, dest)
            self._prune_archives(remote_archive, max_archives)

        if local.is_file():
            self.sftp.ensure_remote_dir(remote_data)
            remote_file = f"{remote_data.rstrip('/')}/{local.name}"
            self.sftp.upload_path(str(local), remote_file, progress=progress)
        else:
            # Nettoyer data si un fichier fantôme reste
            if self.sftp.exists(remote_data):
                self.sftp.remove_path(remote_data)
            self.sftp.upload_path(str(local), remote_data, progress=progress)

    def download_cloud_to_local(
        self,
        game_id: str,
        local_save_path: str,
        username: str,
        keep_local_backup: bool = True,
        progress: ProgressCallback | None = None,
    ) -> None:
        remote_data = self.sftp.game_data_path(username, game_id)
        if not self.sftp.exists(remote_data):
            raise FileNotFoundError(f"Sauvegarde Cloud introuvable : {remote_data}")

        local = Path(expand_env_path(local_save_path))
        cloud_meta = self.sftp.collect_metadata(remote_data)

        if local.exists() and keep_local_backup:
            self._backup_local(local)

        if local.exists():
            if local.is_file():
                local.unlink()
            else:
                shutil.rmtree(local)

        # Si le cloud stocke un dossier data/ avec un seul fichier nommé
        if cloud_meta.is_file:
            local.parent.mkdir(parents=True, exist_ok=True)
            self.sftp.download_path(remote_data, str(local), progress=progress)
            return

        # data/ contient le miroir ; si la cible locale est un fichier,
        # on télécharge dans un dossier temporaire puis on mappe.
        listing = self.sftp.listdir(remote_data)
        if local.suffix and len(listing) == 1:
            # Cible fichier unique
            local.parent.mkdir(parents=True, exist_ok=True)
            remote_file = f"{remote_data.rstrip('/')}/{listing[0]}"
            self.sftp.download_path(remote_file, str(local), progress=progress)
        else:
            local.mkdir(parents=True, exist_ok=True)
            self.sftp.download_path(remote_data, str(local), progress=progress)

    def apply_decision(
        self,
        decision: SyncDecision,
        game_id: str,
        local_save_path: str,
        username: str,
        keep_local_backup: bool = True,
        max_archives: int = 5,
        progress: ProgressCallback | None = None,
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
            )
            return "downloaded"
        return "ignored"

    def _prune_archives(self, archive_root: str, max_archives: int) -> None:
        if max_archives <= 0:
            return
        entries = sorted(self.sftp.listdir(archive_root), reverse=True)
        for old in entries[max_archives:]:
            self.sftp.remove_path(f"{archive_root.rstrip('/')}/{old}")

    @staticmethod
    def _backup_local(local: Path) -> None:
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        if local.is_file():
            backup = local.with_name(f"{local.name}_backup_local_{stamp}")
            shutil.copy2(local, backup)
        else:
            backup = local.parent / f"{local.name}_backup_local_{stamp}"
            if backup.exists():
                shutil.rmtree(backup)
            shutil.copytree(local, backup)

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
