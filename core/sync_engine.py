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


def _is_reserved_game_root_name(name: str) -> bool:
    """Ignore data/, archive/ et les dossiers de staging data.tmp-*."""
    lowered = name.lower()
    if lowered in _ROOT_EXCLUDED:
        return True
    return lowered.startswith("data.tmp")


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


def pick_newest_local_save(
    paths: list[str] | tuple[str, ...] | None,
) -> tuple[str | None, PathMetadata]:
    """Parmi plusieurs dossiers/fichiers locaux, choisit la save la plus récente."""
    best_path: str | None = None
    best_meta = PathMetadata(path="")
    for raw in paths or []:
        path = str(raw or "").strip()
        if not path:
            continue
        meta = collect_local_metadata(path)
        if not meta.exists:
            continue
        if best_path is None:
            best_path, best_meta = path, meta
            continue
        # Contenu plus récent d'abord ; à mtime égal, signature différente = on garde le 1er
        if meta.latest_mtime > best_meta.latest_mtime:
            best_path, best_meta = path, meta
            continue
        if (
            meta.latest_mtime == best_meta.latest_mtime
            and meta.content_sig
            and best_meta.content_sig
            and meta.content_sig != best_meta.content_sig
            and meta.total_size >= best_meta.total_size
        ):
            best_path, best_meta = path, meta
    return best_path, best_meta


def collect_local_variants(
    paths: list[str] | tuple[str, ...] | None,
) -> list[dict[str, Any]]:
    """Métadonnées par chemin local (pour choix sync si les copies divergent)."""
    variants: list[dict[str, Any]] = []
    for raw in paths or []:
        path = str(raw or "").strip()
        if not path:
            continue
        meta = collect_local_metadata(path)
        variants.append(
            {
                "path": path,
                "exists": meta.exists,
                "latest_mtime": meta.latest_mtime,
                "mtime_label": format_mtime(meta.latest_mtime),
                "total_size": meta.total_size,
                "size_label": format_size(meta.total_size),
                "file_count": meta.file_count,
                "content_sig": meta.content_sig,
            }
        )
    return variants


def locals_diverge(variants: list[dict[str, Any]] | None) -> bool:
    """True si au moins deux copies locales existent avec des signatures différentes."""
    sigs = {
        str(v.get("content_sig") or "")
        for v in (variants or [])
        if v.get("exists") and v.get("content_sig")
    }
    return len(sigs) > 1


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
        local_meta: PathMetadata | None = None,
    ) -> SyncComparison:
        # local_meta peut être précalculé avant sftp.connect() pour réduire la session ouverte
        if local_meta is None:
            local_meta = collect_local_metadata(local_save_path)
        remote_data = self.resolve_remote_save_path(username, game_id)
        if remote_data:
            cloud_meta = self._cloud_metadata_for_compare(remote_data, username, game_id)
        else:
            cloud_meta = PathMetadata(path=self.sftp.game_data_path(username, game_id))

        return SyncComparison(
            game_id=game_id,
            local=local_meta,
            cloud=cloud_meta,
            result=self._compare_result(local_meta, cloud_meta),
        )

    def _compare_result(
        self, local_meta: PathMetadata, cloud_meta: PathMetadata
    ) -> CompareResult:
        if not local_meta.exists and not cloud_meta.exists:
            return CompareResult.MISSING_BOTH
        if local_meta.exists and not cloud_meta.exists:
            return CompareResult.LOCAL_ONLY
        # À ce stade cloud existe forcément (les cas sans cloud sont déjà retournés).
        if not local_meta.exists:
            return CompareResult.CLOUD_ONLY
        if self._metadata_equal(local_meta, cloud_meta):
            return CompareResult.EQUAL
        return CompareResult.DIFFERENT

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

        # Orphelins data.tmp-* > 2h (crash) — ne touche pas un upload concurrent récent
        self._cleanup_stale_remote_staging(game_dir)

        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")
        remote_tmp = f"{remote_data.rstrip('/')}.tmp-{stamp}"

        try:
            self._upload_into_tmp(local, remote_tmp, progress=progress)
            self._promote_tmp_data(
                remote_tmp=remote_tmp,
                remote_data=remote_data,
                game_dir=game_dir,
                remote_archive=remote_archive,
                max_archives=max_archives,
                archive_existing=archive_existing,
            )
        except Exception:
            if self.sftp.exists(remote_tmp):
                try:
                    self.sftp.remove_path(remote_tmp)
                except OSError:
                    pass
            raise

    def _cleanup_stale_remote_staging(
        self,
        game_dir: str,
        max_age_seconds: int = 7200,
    ) -> None:
        """Supprime les data.tmp-* dont le stamp dépasse max_age (défaut 2h)."""
        if not self.sftp.exists(game_dir):
            return
        now = datetime.now()
        prefix = "data.tmp-"
        for name in self.sftp.listdir(game_dir):
            if not name.lower().startswith(prefix):
                continue
            stamp_raw = name[len(prefix) :]
            try:
                created = datetime.strptime(stamp_raw, "%Y-%m-%d_%H-%M-%S_%f")
            except ValueError:
                continue
            if (now - created).total_seconds() < max_age_seconds:
                continue
            try:
                self.sftp.remove_path(f"{game_dir.rstrip('/')}/{name}")
            except OSError:
                pass

    def _upload_into_tmp(
        self,
        local: Path,
        remote_tmp: str,
        progress: ProgressCallback | None,
    ) -> None:
        if local.is_file():
            self.sftp.ensure_remote_dir(remote_tmp)
            remote_file = f"{remote_tmp.rstrip('/')}/{local.name}"
            self.sftp.upload_path(str(local), remote_file, progress=progress)
            return
        self.sftp.upload_path(str(local), remote_tmp, progress=progress)

    def _promote_tmp_data(
        self,
        *,
        remote_tmp: str,
        remote_data: str,
        game_dir: str,
        remote_archive: str,
        max_archives: int,
        archive_existing: bool,
    ) -> None:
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
        # Ne jamais toucher data.tmp-* : c'est l'upload en cours (sinon rename → Errno 2)
        root_names = [
            n for n in self.sftp.listdir(game_dir) if not _is_reserved_game_root_name(n)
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

    def _accumulate_child_meta(
        self,
        name: str,
        child: str,
        *,
        count: int,
        size: int,
        latest: float,
        entries: list[tuple[str, int]],
    ) -> tuple[int, int, float]:
        child_meta = self.sftp.collect_metadata(child)
        latest = max(latest, float(child_meta.latest_mtime or 0))
        if child_meta.is_file:
            sz = int(child_meta.total_size or 0)
            entries.append((name, sz))
            return count + 1, size + sz, latest
        count += int(child_meta.file_count or 0)
        size += int(child_meta.total_size or 0)
        entries.extend((f"{name}/{rel}", sz) for rel, sz in self.sftp.list_file_entries(child))
        return count, size, latest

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
            if name.lower() in excluded_l or _is_reserved_game_root_name(name):
                continue
            any_entry = True
            child = f"{remote_dir.rstrip('/')}/{name}"
            count, size, latest = self._accumulate_child_meta(
                name, child, count=count, size=size, latest=latest, entries=entries
            )
        if not any_entry and count == 0:
            return meta
        meta.exists = count > 0
        meta.file_count = count
        meta.total_size = size
        meta.latest_mtime = latest
        meta.content_sig = content_signature(entries)
        return meta

    def _usable_remote_data(self, remote_data: str) -> str | None:
        if not self.sftp.exists(remote_data):
            return None
        if self._remote_has_files(remote_data) or self.sftp.listdir(remote_data):
            return remote_data
        return None

    def _usable_game_root(self, game_dir: str) -> str | None:
        if not self.sftp.exists(game_dir):
            return None
        root_meta = self._metadata_excluding_names(game_dir, set(_ROOT_EXCLUDED))
        if root_meta.exists and root_meta.file_count > 0:
            return game_dir
        return None

    def _latest_archive_path(self, game_dir: str) -> str | None:
        archive_root = f"{game_dir.rstrip('/')}/archive"
        if not self.sftp.exists(archive_root):
            return None
        for name in sorted(self.sftp.listdir(archive_root), reverse=True):
            candidate = f"{archive_root.rstrip('/')}/{name}"
            if self._remote_has_files(candidate) or bool(self.sftp.listdir(candidate)):
                return candidate
        return None

    def resolve_remote_save_path(self, username: str, game_id: str) -> str | None:
        """Chemin distant utilisable : data/, racine du jeu, ou dernière archive."""
        game_dir = self.sftp.game_dir_path(username, game_id)
        return (
            self._usable_remote_data(f"{game_dir.rstrip('/')}/data")
            or self._usable_game_root(game_dir)
            or self._latest_archive_path(game_dir)
        )

    def cloud_save_exists(self, username: str, game_id: str) -> bool:
        return self.resolve_remote_save_path(username, game_id) is not None

    def _missing_cloud_error(self, username: str, game_id: str) -> FileNotFoundError:
        game_dir = self.sftp.game_dir_path(username, game_id)
        listing = "(dossier jeu absent via SFTP)"
        if self.sftp.exists(game_dir):
            try:
                listing = ", ".join(self.sftp.listdir(game_dir)) or "(vide)"
            except OSError:
                listing = "(lecture impossible)"
        return FileNotFoundError(
            "Sauvegarde Cloud introuvable pour ce jeu.\n"
            f"Remote root : {self.sftp.remote_root}\n"
            f"Dossier jeu : {game_dir}\n"
            f"Contenu vu via SFTP : {listing}\n"
            "Si le dossier apparaît bien sur Z:\\ mais pas ici, le Remote root "
            "SFTP ne pointe probablement pas vers le même emplacement que le partage."
        )

    @staticmethod
    def _prefer_as_file(local: Path, is_single_file: bool | None) -> bool:
        if is_single_file is not None:
            return bool(is_single_file)
        if local.exists():
            return local.is_file()
        return bool(local.suffix)

    @staticmethod
    def _clear_path(path: Path) -> None:
        if not path.exists():
            return
        if path.is_file():
            path.unlink()
        else:
            shutil.rmtree(path)

    def _resolve_download_source(
        self,
        remote_data: str,
        username: str,
        game_id: str,
    ) -> tuple[str, PathMetadata, bool]:
        cloud_meta = self.sftp.collect_metadata(remote_data)
        game_dir = self.sftp.game_dir_path(username, game_id)
        from_game_root = remote_data.rstrip("/") == game_dir.rstrip("/")
        if from_game_root:
            data_path = f"{remote_data.rstrip('/')}/data"
            if self.sftp.exists(data_path) and self._remote_has_files(data_path):
                return data_path, self.sftp.collect_metadata(data_path), False
        return remote_data, cloud_meta, from_game_root

    def _download_to_staging(
        self,
        remote_data: str,
        staging: Path,
        *,
        cloud_meta: PathMetadata,
        from_game_root: bool,
        prefer_as_file: bool,
        progress: ProgressCallback | None,
    ) -> None:
        if cloud_meta.is_file:
            staging.parent.mkdir(parents=True, exist_ok=True)
            self.sftp.download_path(remote_data, str(staging), progress=progress)
            return
        listing = [
            name
            for name in self.sftp.listdir(remote_data)
            if not (from_game_root and _is_reserved_game_root_name(name))
        ]
        if prefer_as_file and len(listing) == 1:
            staging.parent.mkdir(parents=True, exist_ok=True)
            remote_file = f"{remote_data.rstrip('/')}/{listing[0]}"
            self.sftp.download_path(remote_file, str(staging), progress=progress)
            return
        staging.mkdir(parents=True, exist_ok=True)
        if from_game_root:
            self._download_game_root(remote_data, str(staging), progress=progress)
        else:
            self.sftp.download_path(remote_data, str(staging), progress=progress)

    @staticmethod
    def replicate_local_save(
        source_path: str,
        dest_path: str,
        *,
        is_single_file: bool | None = None,
        keep_local_backup: bool = True,
    ) -> None:
        """Copie une save locale (primary → miroir), fichier ou dossier."""
        source = Path(expand_env_path(source_path))
        dest = Path(expand_env_path(dest_path))
        if not source.exists():
            raise FileNotFoundError(f"Source introuvable : {source}")
        if source.resolve() == dest.resolve():
            return
        prefer_file = SyncEngine._prefer_as_file(source, is_single_file)
        if dest.exists() and keep_local_backup:
            SyncEngine._backup_local(dest)
        SyncEngine._clear_path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if prefer_file or source.is_file():
            shutil.copy2(source, dest)
            return
        shutil.copytree(source, dest)

    def _replicate_to_mirrors(
        self,
        primary_path: str,
        mirror_paths: list[str] | None,
        *,
        is_single_file: bool | None,
        keep_local_backup: bool,
    ) -> None:
        for mirror in mirror_paths or []:
            self.replicate_local_save(
                primary_path,
                mirror,
                is_single_file=is_single_file,
                keep_local_backup=keep_local_backup,
            )

    @staticmethod
    def sync_all_local_copies(
        source_path: str,
        all_paths: list[str] | None,
        *,
        is_single_file: bool | None = None,
        keep_local_backup: bool = True,
    ) -> None:
        """Réplique source → tous les autres chemins (launchers / miroirs)."""
        source_key = str(Path(expand_env_path(source_path)).resolve()).lower()
        for raw in all_paths or []:
            path = str(raw or "").strip()
            if not path:
                continue
            try:
                dest_key = str(Path(expand_env_path(path)).resolve()).lower()
            except OSError:
                dest_key = expand_env_path(path).strip().lower()
            if dest_key == source_key:
                continue
            SyncEngine.replicate_local_save(
                source_path,
                path,
                is_single_file=is_single_file,
                keep_local_backup=keep_local_backup,
            )

    def download_cloud_to_local(
        self,
        game_id: str,
        local_save_path: str,
        username: str,
        keep_local_backup: bool = True,
        progress: ProgressCallback | None = None,
        is_single_file: bool | None = None,
        mirror_paths: list[str] | None = None,
    ) -> None:
        remote_data = self.resolve_remote_save_path(username, game_id)
        if not remote_data:
            raise self._missing_cloud_error(username, game_id)

        local = Path(expand_env_path(local_save_path))
        prefer_as_file = self._prefer_as_file(local, is_single_file)
        if local.exists() and keep_local_backup:
            self._backup_local(local)

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        staging = local.parent / f".slotkeeper_dl_{local.name}_{stamp}"
        self._clear_path(staging)
        try:
            self._promote_temp_to_live(
                remote_data=remote_data,
                username=username,
                game_id=game_id,
                local=local,
                staging=staging,
                prefer_as_file=prefer_as_file,
                progress=progress,
            )
        except (OSError, RuntimeError):
            self._clear_path(staging)
            raise
        self._replicate_to_mirrors(
            local_save_path,
            mirror_paths,
            is_single_file=is_single_file,
            keep_local_backup=keep_local_backup,
        )

    def _promote_temp_to_live(
        self,
        *,
        remote_data: str,
        username: str,
        game_id: str,
        local: Path,
        staging: Path,
        prefer_as_file: bool,
        progress: ProgressCallback | None,
    ) -> None:
        remote_data, cloud_meta, from_game_root = self._resolve_download_source(
            remote_data, username, game_id
        )
        self._download_to_staging(
            remote_data,
            staging,
            cloud_meta=cloud_meta,
            from_game_root=from_game_root,
            prefer_as_file=prefer_as_file,
            progress=progress,
        )
        self._clear_path(local)
        staging.replace(local)

    def _game_root_download_plan(self, remote_game_dir: str) -> tuple[str | None, list[str]]:
        """Retourne (chemin data rempli | None, noms enfants à télécharger)."""
        names = [
            n
            for n in self.sftp.listdir(remote_game_dir)
            if not _is_reserved_game_root_name(n) or n.lower() == "data"
        ]
        if not any(n.lower() == "data" for n in names):
            return None, names
        data_path = f"{remote_game_dir.rstrip('/')}/data"
        if self._remote_has_files(data_path):
            return data_path, []
        return None, [n for n in names if n.lower() != "data"]

    def _download_game_root(
        self,
        remote_game_dir: str,
        local_path: str,
        progress: ProgressCallback | None = None,
    ) -> None:
        """Télécharge la racine d'un jeu en ignorant archive/, staging et data/ vide."""
        local = Path(local_path)
        local.mkdir(parents=True, exist_ok=True)
        data_path, names = self._game_root_download_plan(remote_game_dir)
        if data_path:
            self.sftp.download_path(data_path, str(local), progress=progress)
            return
        total = len(names)
        for index, name in enumerate(names, start=1):
            remote_child = f"{remote_game_dir.rstrip('/')}/{name}"
            self.sftp.download_path(remote_child, str(local / name), progress=None)
            if progress:
                progress(name, index, total)

    @staticmethod
    def _resolve_keep_local_source(
        local_save_path: str,
        paths: list[str],
        preferred_local_path: str | None,
    ) -> str:
        preferred = str(preferred_local_path or "").strip()
        if preferred:
            preferred_meta = collect_local_metadata(preferred)
            return preferred if preferred_meta.exists else local_save_path
        newest_path, newest_meta = pick_newest_local_save(paths)
        if newest_meta.exists and newest_path:
            return newest_path
        return local_save_path

    def _apply_keep_local(
        self,
        *,
        game_id: str,
        local_save_path: str,
        username: str,
        paths: list[str],
        preferred_local_path: str | None,
        max_archives: int,
        progress: ProgressCallback | None,
        is_single_file: bool | None,
        keep_local_backup: bool,
    ) -> str:
        source = self._resolve_keep_local_source(
            local_save_path, paths, preferred_local_path
        )
        self.upload_local_to_cloud(
            game_id=game_id,
            local_save_path=source,
            username=username,
            max_archives=max_archives,
            progress=progress,
            archive_existing=True,
        )
        SyncEngine.sync_all_local_copies(
            source,
            paths,
            is_single_file=is_single_file,
            keep_local_backup=keep_local_backup,
        )
        return "uploaded"

    def _apply_take_cloud(
        self,
        *,
        game_id: str,
        local_save_path: str,
        username: str,
        paths: list[str],
        keep_local_backup: bool,
        progress: ProgressCallback | None,
        is_single_file: bool | None,
    ) -> str:
        self.download_cloud_to_local(
            game_id=game_id,
            local_save_path=local_save_path,
            username=username,
            keep_local_backup=keep_local_backup,
            progress=progress,
            is_single_file=is_single_file,
            mirror_paths=None,
        )
        SyncEngine.sync_all_local_copies(
            local_save_path,
            paths,
            is_single_file=is_single_file,
            keep_local_backup=keep_local_backup,
        )
        return "downloaded"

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
        mirror_paths: list[str] | None = None,
        all_local_paths: list[str] | None = None,
        preferred_local_path: str | None = None,
    ) -> str:
        if decision == SyncDecision.IGNORE:
            return "ignored"

        paths = list(all_local_paths or [])
        if not paths:
            paths = [local_save_path, *(mirror_paths or [])]

        if decision == SyncDecision.KEEP_LOCAL:
            return self._apply_keep_local(
                game_id=game_id,
                local_save_path=local_save_path,
                username=username,
                paths=paths,
                preferred_local_path=preferred_local_path,
                max_archives=max_archives,
                progress=progress,
                is_single_file=is_single_file,
                keep_local_backup=keep_local_backup,
            )
        if decision == SyncDecision.TAKE_CLOUD:
            return self._apply_take_cloud(
                game_id=game_id,
                local_save_path=local_save_path,
                username=username,
                paths=paths,
                keep_local_backup=keep_local_backup,
                progress=progress,
                is_single_file=is_single_file,
            )
        return "ignored"

    def _prune_archives(self, archive_root: str, max_archives: int) -> None:
        # 0 = purger toutes les archives ; <0 = ne jamais purger
        if max_archives < 0:
            return
        entries = sorted(self.sftp.listdir(archive_root), reverse=True)
        for old in entries[max_archives:]:
            self.sftp.remove_path(f"{archive_root.rstrip('/')}/{old}")

    def list_archives(self, username: str, game_id: str) -> list[dict[str, Any]]:
        """Snapshots Cloud (dossier archive/), du plus récent au plus ancien."""
        remote_archive = self.sftp.game_archive_path(username, game_id)
        if not self.sftp.exists(remote_archive):
            return []
        items: list[dict[str, Any]] = []
        for name in sorted(self.sftp.listdir(remote_archive), reverse=True):
            remote = f"{remote_archive.rstrip('/')}/{name}"
            meta = self.sftp.collect_metadata(remote)
            items.append(
                {
                    "name": name,
                    "remote_path": remote,
                    "size_label": format_size(int(meta.total_size or 0)),
                    "mtime_label": format_mtime(float(meta.latest_mtime or 0)),
                    "file_count": int(meta.file_count or 0),
                }
            )
        return items

    def restore_archive(
        self,
        username: str,
        game_id: str,
        archive_name: str,
        local_save_path: str,
        *,
        keep_local_backup: bool = True,
        progress: Callable[[str, int, int], None] | None = None,
    ) -> None:
        """Télécharge une archive Cloud vers le chemin local (remplace la save)."""
        remote_archive = self.sftp.game_archive_path(username, game_id)
        remote = f"{remote_archive.rstrip('/')}/{archive_name.lstrip('/')}"
        if not self.sftp.exists(remote):
            raise FileNotFoundError(f"Archive introuvable : {archive_name}")
        local = Path(local_save_path)
        if keep_local_backup and local.exists():
            self._backup_local(local)
        if local.exists():
            if local.is_file():
                local.unlink()
            else:
                shutil.rmtree(local)
        local.parent.mkdir(parents=True, exist_ok=True)
        self.sftp.download_path(remote, str(local), progress=progress)

    @staticmethod
    def _prune_local_backups(local: Path, *, files: bool, keep: int) -> None:
        matcher = (
            (lambda p: p.is_file()) if files else (lambda p: p.is_dir())
        )
        siblings = sorted(
            (p for p in local.parent.glob(f"{local.name}_backup_local_*") if matcher(p)),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for old in siblings[keep:]:
            try:
                if files:
                    old.unlink()
                else:
                    shutil.rmtree(old)
            except OSError:
                pass

    @staticmethod
    def _backup_local(local: Path, keep: int = 3) -> None:
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f")
        backup = local.parent / f"{local.name}_backup_local_{stamp}"
        if local.is_file():
            shutil.copy2(local, backup)
            SyncEngine._prune_local_backups(local, files=True, keep=keep)
            return
        if backup.exists():
            shutil.rmtree(backup)
        shutil.copytree(local, backup)
        SyncEngine._prune_local_backups(local, files=False, keep=keep)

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
