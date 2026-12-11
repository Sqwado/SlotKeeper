"""Workers QThread pour opérations SFTP non-bloquantes."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QThread, Signal

from core.catalog_service import CatalogService
from core.config_manager import ConfigManager
from core.sftp_service import SftpConnectionInfo, SftpService
from core.sync_engine import SyncDecision, SyncEngine

DEFAULT_REMOTE_ROOT = "/saves"


def connection_info_from_config(config: ConfigManager) -> SftpConnectionInfo:
    """Construit SftpConnectionInfo depuis la config (évite le bloc dupliqué)."""
    sftp_cfg = config.sftp
    return SftpConnectionInfo(
        host=sftp_cfg["host"],
        port=int(sftp_cfg.get("port", 22)),
        username=sftp_cfg["username"],
        private_key_path=sftp_cfg.get("private_key_path", ""),
        passphrase=sftp_cfg.get("passphrase", ""),
        remote_root=sftp_cfg.get("remote_root", DEFAULT_REMOTE_ROOT),
    )


def _comparison_error_payload(game_id: str, exc: Exception) -> dict[str, Any]:
    return {
        "game_id": game_id,
        "result": "different",
        "error": str(exc),
        "local": {},
        "cloud": {},
        "local_size_label": "—",
        "cloud_size_label": "—",
        "local_mtime_label": "—",
        "cloud_mtime_label": "—",
    }


class TestConnectionWorker(QThread):
    finished_ok = Signal(str)
    finished_error = Signal(str)

    def __init__(self, info: SftpConnectionInfo) -> None:
        super().__init__()
        self.info = info

    def run(self) -> None:
        service = SftpService()
        try:
            message = service.test_connection(self.info)
            self.finished_ok.emit(message)
        except Exception as exc:  # noqa: BLE001
            self.finished_error.emit(str(exc))


def _collect_local_save_state(
    installed: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, str], dict[str, list[dict[str, Any]]]]:
    """Métadonnées locales + chemins les plus récents avant ouverture SFTP."""
    from core.sync_engine import (
        collect_local_metadata,
        collect_local_variants,
        pick_newest_local_save,
    )

    local_metas: dict[str, Any] = {}
    newest_paths: dict[str, str] = {}
    local_variants_map: dict[str, list[dict[str, Any]]] = {}
    for game_id, local_info in installed.items():
        paths = ConfigManager.game_all_save_paths(local_info)
        local_variants_map[game_id] = collect_local_variants(paths)
        newest_path, newest_meta = pick_newest_local_save(paths)
        if newest_path is None:
            primary = str(local_info.get("local_save_path") or "")
            newest_path = primary
            newest_meta = collect_local_metadata(primary) if primary else newest_meta
        local_metas[game_id] = newest_meta
        newest_paths[game_id] = newest_path
    return local_metas, newest_paths, local_variants_map


def _compare_installed_games(
    *,
    sync: SyncEngine,
    installed: dict[str, Any],
    username: str,
    newest_paths: dict[str, str],
    local_metas: dict[str, Any],
    local_variants_map: dict[str, list[dict[str, Any]]],
    progress: Any,
) -> dict[str, dict[str, Any]]:
    comparisons: dict[str, dict[str, Any]] = {}
    for game_id, local_info in installed.items():
        progress.emit(f"Comparaison : {game_id}")
        try:
            comparison = sync.compare(
                game_id=game_id,
                local_save_path=newest_paths.get(
                    game_id, local_info["local_save_path"]
                ),
                username=username,
                local_meta=local_metas.get(game_id),
            )
            payload = SyncEngine.comparison_to_dict(comparison)
            payload["local_variants"] = local_variants_map.get(game_id) or []
            comparisons[game_id] = payload
        except Exception as exc:  # noqa: BLE001
            comparisons[game_id] = _comparison_error_payload(game_id, exc)
            progress.emit(f"Erreur {game_id} : {exc}")
    return comparisons


class ConnectAndRefreshWorker(QThread):
    """Connecte, charge le catalogue et compare les jeux installés."""

    finished_ok = Signal(dict)
    finished_error = Signal(str)
    progress = Signal(str)

    def __init__(self, config: ConfigManager) -> None:
        super().__init__()
        self.config = config

    def run(self) -> None:
        sftp = SftpService()
        try:
            username = self.config.active_user
            if not username:
                raise ValueError("Aucun profil utilisateur actif.")

            # Prépare le local AVANT d'ouvrir SFTP (pas de session idle pendant rglob)
            installed = self.config.get_installed_games(username)
            self.progress.emit("Analyse locale…")
            local_metas, newest_paths, local_variants_map = _collect_local_save_state(
                installed
            )

            info = connection_info_from_config(self.config)
            self.progress.emit("Connexion SFTP…")
            sftp.connect(info)

            catalog_svc = CatalogService(sftp)
            self.progress.emit("Lecture du catalogue…")
            catalog_svc.ensure_user_structure(username)
            catalog = catalog_svc.read_catalog(username)
            removed_dupes = catalog_svc.cleanup_duplicate_catalog_entries(username, catalog)
            if removed_dupes:
                self.progress.emit(
                    f"Doublons catalogue retirés : {', '.join(removed_dupes)}"
                )
            self.progress.emit("Synchronisation des icônes…")
            from core.icon_sync import sync_icons_from_catalog
            from ui.game_icons import materialize_missing_installed_icons

            # Extrait / persiste les icônes locales (exe/sidecar) avant push Cloud
            materialize_missing_installed_icons(self.config, username)
            # Inclut les jeux Cloud non liés : download + auto-update AppData
            icon_paths = sync_icons_from_catalog(
                sftp, self.config, catalog, username
            )
            # Relire le local après éventuelle mise à jour icon_path
            installed = self.config.get_installed_games(username)
            remote_users = catalog_svc.list_remote_users()

            sync = SyncEngine(sftp)
            comparisons = _compare_installed_games(
                sync=sync,
                installed=installed,
                username=username,
                newest_paths=newest_paths,
                local_metas=local_metas,
                local_variants_map=local_variants_map,
                progress=self.progress,
            )

            installed_saves: list[str] = []
            for local_info in installed.values():
                installed_saves.extend(ConfigManager.game_all_save_paths(local_info))
            unlinked = catalog_svc.get_unlinked_games(
                username,
                installed.keys(),
                catalog=catalog,
                installed_save_paths=installed_saves,
            )
            for game_id, info in unlinked.items():
                info["has_cloud_save"] = sync.cloud_save_exists(username, game_id)
                local_icon = icon_paths.get(game_id) or ""
                if local_icon:
                    info["icon_path"] = local_icon

            self.finished_ok.emit(
                {
                    "catalog": catalog,
                    "remote_users": remote_users,
                    "comparisons": comparisons,
                    "unlinked": unlinked,
                    "icon_paths": icon_paths,
                }
            )
        except Exception as exc:  # noqa: BLE001
            self.finished_error.emit(str(exc))
        finally:
            sftp.disconnect()


class SyncActionWorker(QThread):
    """Exécute upload/download selon une décision SyncDecision."""

    finished_ok = Signal(str, str)  # game_id, action
    finished_error = Signal(str, str)  # game_id, error
    progress = Signal(str, str)  # game_id, message

    def __init__(
        self,
        config: ConfigManager,
        game_id: str,
        decision: SyncDecision,
        local_save_path: str | None = None,
        is_single_file: bool | None = None,
        preferred_local_path: str | None = None,
    ) -> None:
        super().__init__()
        self.config = config
        self.game_id = game_id
        self.decision = decision
        self.local_save_path = local_save_path
        self.is_single_file = is_single_file
        self.preferred_local_path = preferred_local_path

    def run(self) -> None:
        sftp = SftpService()
        try:
            info = connection_info_from_config(self.config)
            self.progress.emit(self.game_id, "Connexion…")
            sftp.connect(info)

            username = self.config.active_user
            game = self.config.get_game(self.game_id, username)
            local_path = self.local_save_path or (game or {}).get("local_save_path")
            if not local_path:
                raise ValueError("Chemin de sauvegarde local manquant.")
            all_paths = ConfigManager.game_all_save_paths(game) or [local_path]

            settings = self.config.app_settings
            sync = SyncEngine(sftp)

            def _progress(name: str, current: int, total: int) -> None:
                self.progress.emit(self.game_id, f"{name} ({current}/{total})")

            action = sync.apply_decision(
                decision=self.decision,
                game_id=self.game_id,
                local_save_path=local_path,
                username=username,
                keep_local_backup=bool(settings.get("keep_local_backup", True)),
                max_archives=int(settings.get("max_remote_archives", 5)),
                progress=_progress,
                is_single_file=self.is_single_file,
                all_local_paths=all_paths,
                preferred_local_path=self.preferred_local_path,
            )
            if action in {"uploaded", "downloaded"}:
                try:
                    CatalogService(sftp).mark_last_sync(
                        username, self.game_id, self.config.machine_name
                    )
                except Exception:  # noqa: BLE001
                    pass
            self.finished_ok.emit(self.game_id, action)
        except Exception as exc:  # noqa: BLE001
            self.finished_error.emit(self.game_id, str(exc))
        finally:
            sftp.disconnect()


class ListArchivesWorker(QThread):
    finished_ok = Signal(str, list)  # game_id, archives
    finished_error = Signal(str, str)

    def __init__(self, config: ConfigManager, game_id: str) -> None:
        super().__init__()
        self.config = config
        self.game_id = game_id

    def run(self) -> None:
        sftp = SftpService()
        try:
            sftp.connect(connection_info_from_config(self.config))
            username = self.config.active_user
            if not username:
                raise ValueError("Aucun profil utilisateur actif.")
            items = SyncEngine(sftp).list_archives(username, self.game_id)
            self.finished_ok.emit(self.game_id, items)
        except Exception as exc:  # noqa: BLE001
            self.finished_error.emit(self.game_id, str(exc))
        finally:
            sftp.disconnect()


class RestoreArchiveWorker(QThread):
    finished_ok = Signal(str, str)  # game_id, archive_name
    finished_error = Signal(str, str)
    progress = Signal(str, str)

    def __init__(
        self,
        config: ConfigManager,
        game_id: str,
        archive_name: str,
        local_save_path: str | None = None,
    ) -> None:
        super().__init__()
        self.config = config
        self.game_id = game_id
        self.archive_name = archive_name
        self.local_save_path = local_save_path

    def run(self) -> None:
        sftp = SftpService()
        try:
            sftp.connect(connection_info_from_config(self.config))
            username = self.config.active_user
            game = self.config.get_game(self.game_id, username)
            local_path = self.local_save_path or (game or {}).get("local_save_path")
            if not local_path:
                raise ValueError("Chemin de sauvegarde local manquant.")
            sync = SyncEngine(sftp)

            def _progress(name: str, current: int, total: int) -> None:
                self.progress.emit(self.game_id, f"{name} ({current}/{total})")

            sync.restore_archive(
                username,
                self.game_id,
                self.archive_name,
                local_path,
                keep_local_backup=bool(
                    self.config.app_settings.get("keep_local_backup", True)
                ),
                progress=_progress,
            )
            CatalogService(sftp).mark_last_sync(
                username, self.game_id, self.config.machine_name
            )
            self.finished_ok.emit(self.game_id, self.archive_name)
        except Exception as exc:  # noqa: BLE001
            self.finished_error.emit(self.game_id, str(exc))
        finally:
            sftp.disconnect()


class UpdateGameWorker(QThread):
    """Met à jour un jeu déjà lié (chemins locaux + entrée catalogue)."""

    finished_ok = Signal(str)
    finished_error = Signal(str)
    progress = Signal(str)

    def __init__(
        self,
        config: ConfigManager,
        game_id: str,
        name: str,
        exe_path: str,
        local_save_path: str,
        local_save_mirrors: list[str] | None = None,
        extra_exes: list[str] | None = None,
        icon_path: str = "",
        tags: list[str] | None = None,
        *,
        update_catalog: bool = True,
        realign_mirrors: bool = True,
    ) -> None:
        super().__init__()
        self.config = config
        self.game_id = game_id
        self.name = name
        self.exe_path = exe_path
        self.local_save_path = local_save_path
        self.local_save_mirrors = list(local_save_mirrors or [])
        self.extra_exes = list(extra_exes or [])
        self.icon_path = str(icon_path or "").strip()
        self.tags = list(tags or [])
        self.update_catalog = update_catalog
        self.realign_mirrors = realign_mirrors

    def run(self) -> None:
        from pathlib import Path

        sftp = SftpService()
        try:
            template, is_single = CatalogService.build_template_from_local(self.local_save_path)
            username = self.config.active_user
            self.progress.emit("Enregistrement local…")
            self.config.upsert_game(
                game_id=self.game_id,
                exe_path=self.exe_path,
                local_save_path=self.local_save_path,
                user=username,
                local_save_mirrors=self.local_save_mirrors,
                extra_exes=self.extra_exes,
                icon_path=self.icon_path,
                tags=self.tags,
            )

            if self.realign_mirrors and self.local_save_mirrors:
                self.progress.emit("Alignement des miroirs…")
                from core.sync_engine import pick_newest_local_save

                paths = [self.local_save_path, *self.local_save_mirrors]
                newest, meta = pick_newest_local_save(paths)
                source = newest if meta.exists and newest else self.local_save_path
                SyncEngine.sync_all_local_copies(
                    source,
                    paths,
                    is_single_file=is_single,
                    keep_local_backup=bool(
                        self.config.app_settings.get("keep_local_backup", True)
                    ),
                )

            if not self.update_catalog:
                self.finished_ok.emit(self.game_id)
                return

            info = connection_info_from_config(self.config)
            self.progress.emit("Mise à jour du catalogue Cloud…")
            sftp.connect(info)
            from core.icon_sync import push_icon_for_game

            self.progress.emit("Synchronisation de l'icône…")
            icon_file = push_icon_for_game(
                sftp, username, self.game_id, self.icon_path
            )
            CatalogService(sftp).upsert_game_entry(
                username=username,
                game_id=self.game_id,
                name=self.name,
                exe_name=Path(self.exe_path).name,
                save_template_path=template,
                is_single_file=is_single,
                machine_name=self.config.machine_name,
                tags=self.tags,
                icon_file=icon_file,
            )
            self.finished_ok.emit(self.game_id)
        except Exception as exc:  # noqa: BLE001
            self.finished_error.emit(str(exc))
        finally:
            sftp.disconnect()


class PublishGameWorker(QThread):
    """Publie un nouveau jeu dans le catalogue et upload optionnel."""

    finished_ok = Signal(str)
    finished_error = Signal(str)
    progress = Signal(str)

    def __init__(
        self,
        config: ConfigManager,
        game_id: str,
        name: str,
        exe_path: str,
        local_save_path: str,
        upload_now: bool,
        local_save_mirrors: list[str] | None = None,
        extra_exes: list[str] | None = None,
        icon_path: str = "",
        tags: list[str] | None = None,
    ) -> None:
        super().__init__()
        self.config = config
        self.game_id = game_id
        self.name = name
        self.exe_path = exe_path
        self.local_save_path = local_save_path
        self.local_save_mirrors = list(local_save_mirrors or [])
        self.extra_exes = list(extra_exes or [])
        self.icon_path = str(icon_path or "").strip()
        self.tags = list(tags or [])
        self.upload_now = upload_now

    def run(self) -> None:
        from pathlib import Path

        sftp = SftpService()
        try:
            # Travail local avant ouverture SFTP
            template, is_single = CatalogService.build_template_from_local(self.local_save_path)
            username = self.config.active_user
            self.config.upsert_game(
                game_id=self.game_id,
                exe_path=self.exe_path,
                local_save_path=self.local_save_path,
                user=username,
                local_save_mirrors=self.local_save_mirrors,
                extra_exes=self.extra_exes,
                icon_path=self.icon_path,
                tags=self.tags,
            )

            info = connection_info_from_config(self.config)
            self.progress.emit("Connexion SFTP…")
            sftp.connect(info)

            catalog_svc = CatalogService(sftp)
            from core.icon_sync import push_icon_for_game

            self.progress.emit("Publication de l'icône…")
            icon_file = push_icon_for_game(
                sftp, username, self.game_id, self.icon_path
            )
            self.progress.emit("Publication du catalogue…")
            catalog_svc.upsert_game_entry(
                username=username,
                game_id=self.game_id,
                name=self.name,
                exe_name=Path(self.exe_path).name,
                save_template_path=template,
                is_single_file=is_single,
                machine_name=self.config.machine_name,
                tags=self.tags,
                icon_file=icon_file,
            )

            if self.upload_now:
                self.progress.emit("Upload de la sauvegarde…")
                sftp.ensure_remote_dir(sftp.game_dir_path(username, self.game_id))
                sync = SyncEngine(sftp)
                sync.upload_local_to_cloud(
                    game_id=self.game_id,
                    local_save_path=self.local_save_path,
                    username=username,
                    max_archives=int(self.config.app_settings.get("max_remote_archives", 5)),
                    archive_existing=True,
                )
                catalog_svc.mark_last_sync(
                    username, self.game_id, self.config.machine_name
                )
                if self.local_save_mirrors:
                    keep_backup = bool(
                        self.config.app_settings.get("keep_local_backup", True)
                    )
                    SyncEngine.sync_all_local_copies(
                        self.local_save_path,
                        [self.local_save_path, *self.local_save_mirrors],
                        is_single_file=is_single,
                        keep_local_backup=keep_backup,
                    )

            self.finished_ok.emit(self.game_id)
        except Exception as exc:  # noqa: BLE001
            self.finished_error.emit(f"{type(exc).__name__}: {exc}")
        finally:
            sftp.disconnect()


class LinkCloudGameWorker(QThread):
    """Lie un jeu Cloud localement et télécharge optionnellement la save."""

    finished_ok = Signal(str)
    finished_error = Signal(str)
    progress = Signal(str)

    def __init__(
        self,
        config: ConfigManager,
        game_id: str,
        exe_path: str,
        local_save_path: str,
        download_now: bool,
        create_path: bool,
        is_single_file: bool,
        local_save_mirrors: list[str] | None = None,
        extra_exes: list[str] | None = None,
    ) -> None:
        super().__init__()
        self.config = config
        self.game_id = game_id
        self.exe_path = exe_path
        self.local_save_path = local_save_path
        self.download_now = download_now
        self.create_path = create_path
        self.is_single_file = is_single_file
        self.local_save_mirrors = list(local_save_mirrors or [])
        self.extra_exes = list(extra_exes or [])

    def run(self) -> None:
        sftp = SftpService()
        linked = False
        try:
            if self.create_path:
                CatalogService.create_local_save_path(self.local_save_path, self.is_single_file)
                for mirror in self.local_save_mirrors:
                    CatalogService.create_local_save_path(mirror, self.is_single_file)

            self.config.upsert_game(
                game_id=self.game_id,
                exe_path=self.exe_path,
                local_save_path=self.local_save_path,
                local_save_mirrors=self.local_save_mirrors,
                extra_exes=self.extra_exes,
            )
            linked = True

            if not self.download_now:
                self.finished_ok.emit(self.game_id)
                return

            info = connection_info_from_config(self.config)
            self.progress.emit("Téléchargement Cloud…")
            sftp.connect(info)
            sync = SyncEngine(sftp)
            username = self.config.active_user
            if not sync.cloud_save_exists(username, self.game_id):
                # Jeu au catalogue mais aucune save uploadée : liaison OK sans téléchargement
                self.progress.emit("Aucune save Cloud — liaison locale seule")
                self.finished_ok.emit(self.game_id)
                return

            sync.download_cloud_to_local(
                game_id=self.game_id,
                local_save_path=self.local_save_path,
                username=username,
                keep_local_backup=bool(self.config.app_settings.get("keep_local_backup", True)),
                is_single_file=self.is_single_file,
                mirror_paths=self.local_save_mirrors,
            )
            self.finished_ok.emit(self.game_id)
        except Exception as exc:  # noqa: BLE001
            if linked:
                # Ne pas laisser une config locale orpheline d'un échec réseau mid-download
                # sauf si la save cloud manquait déjà (géré plus haut).
                self.finished_error.emit(
                    f"{exc}\n\nLe jeu a tout de même été ajouté localement. "
                    "Vous pourrez synchroniser plus tard."
                )
            else:
                self.finished_error.emit(str(exc))
        finally:
            sftp.disconnect()
