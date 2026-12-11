"""Mise à jour type launcher : préparer → fermer l'app → appliquer → relancer."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import http.client

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QMessageBox,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from core.version import (
    APP_VERSION,
    GITHUB_REPO,
    INSTALLER_ASSET_NAME,
    github_api_latest_release_url,
    github_latest_update_json_url,
    is_newer,
)

logger = logging.getLogger("slotkeeper.updater")

USER_AGENT = f"SlotKeeper/{APP_VERSION}"
PORTABLE_ASSET_NAME = "SlotKeeper.exe"
# Clé désinstall Inno (AppId + _is1) — HKCU car PrivilegesRequired=lowest
INNO_UNINSTALL_KEY = (
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall"
    r"\{8F3C2A91-6B47-4E1D-9C55-2A1D8E4F7B30}_is1"
)

_CREATE_NO_WINDOW = 0x08000000
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000
_DETACHED_PROCESS = 0x00000008

# PyInstaller 6.10+ : si ces vars sont héritées, la relance croit être un worker
# et charge l'ancien _MEI déjà supprimé → Failed to load Python DLL.
_PYI_ENV_KILL = (
    "_PYI_APPLICATION_HOME_DIR",
    "_PYI_ARCHIVE_FILE",
    "_PYI_PARENT_PROCESS_LEVEL",
    "_PYI_SPLASH_IPC",
    "_MEIPASS",
    "_MEIPASS2",
)


def _clean_spawn_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _PYI_ENV_KILL}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


@dataclass
class UpdateInfo:
    latest_version: str
    installer_url: str
    portable_url: str = ""
    description: str = ""
    release_url: str = ""
    installer_sha256: str = ""
    portable_sha256: str = ""
    raw: dict[str, Any] | None = None


def updates_dir() -> Path:
    """Dossier de staging hors du _MEI PyInstaller."""
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "SlotKeeper" / "updates"
    base.mkdir(parents=True, exist_ok=True)
    return base


def update_log_path() -> Path:
    return updates_dir() / "update.log"


def _http_get_json(url: str, timeout: int = 20) -> dict[str, Any]:
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    with urlopen(request, timeout=timeout) as response:
        payload = response.read().decode("utf-8")
    data = json.loads(payload)
    if not isinstance(data, dict):
        raise ValueError("Réponse JSON inattendue")
    return data


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 256)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _http_download(
    url: str,
    dest: Path,
    timeout: int = 300,
    progress: Callable[[int, int], None] | None = None,
    expected_sha256: str = "",
    should_abort: Callable[[], bool] | None = None,
) -> None:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".partial")
        try:
            with tmp.open("wb") as handle:
                while True:
                    if should_abort and should_abort():
                        raise RuntimeError("Téléchargement annulé.")
                    chunk = response.read(1024 * 64)
                    if not chunk:
                        break
                    handle.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
            if total > 0 and done != total:
                raise RuntimeError(
                    f"Téléchargement tronqué ({done} / {total} octets)."
                )
            if expected_sha256:
                actual = _sha256_file(tmp)
                if actual.lower() != expected_sha256.lower():
                    raise RuntimeError(
                        "Checksum SHA-256 invalide — fichier corrompu ou altéré."
                    )
            tmp.replace(dest)
        except Exception:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
            raise


def _description_from_update_json(data: dict[str, Any]) -> str:
    features = data.get("features") or {}
    if isinstance(features, dict) and features:
        chunks: list[str] = []
        for key, category in features.items():
            if not isinstance(category, dict):
                continue
            title = category.get("title") or key.replace("_", " ").title()
            items = category.get("items") or []
            if not items:
                continue
            chunks.append(f"{title} :")
            for item in items:
                chunks.append(f"- {item}")
            chunks.append("")
        return "\n".join(chunks).strip()
    return str(data.get("description") or "").strip()


def _portable_url_from_installer(installer_url: str) -> str:
    if INSTALLER_ASSET_NAME in installer_url:
        return installer_url.replace(INSTALLER_ASSET_NAME, PORTABLE_ASSET_NAME)
    return ""


def fetch_update_info(repo: str | None = None) -> UpdateInfo | None:
    """Récupère la dernière release (update.json, sinon API GitHub)."""
    repo = (repo or GITHUB_REPO).strip()
    if not repo or "/" not in repo:
        logger.warning("GITHUB_REPO non configuré — skip auto-update")
        return None

    try:
        data = _http_get_json(github_latest_update_json_url(repo))
        latest = str(data.get("latest_version") or "").strip()
        installer = str(data.get("installer_url") or "").strip()
        portable = str(data.get("portable_url") or "").strip() or _portable_url_from_installer(installer)
        if latest and (installer or portable):
            return UpdateInfo(
                latest_version=latest.lstrip("vV"),
                installer_url=installer,
                portable_url=portable,
                description=_description_from_update_json(data),
                release_url=str(data.get("release_url") or ""),
                installer_sha256=str(data.get("installer_sha256") or "").strip(),
                portable_sha256=str(data.get("portable_sha256") or "").strip(),
                raw=data,
            )
    except (
        HTTPError,
        URLError,
        TimeoutError,
        ValueError,
        json.JSONDecodeError,
        OSError,
        http.client.HTTPException,
    ) as exc:
        logger.info("update.json indisponible (%s) — fallback API releases", exc)

    try:
        release = _http_get_json(github_api_latest_release_url(repo))
    except (
        HTTPError,
        URLError,
        TimeoutError,
        ValueError,
        json.JSONDecodeError,
        OSError,
        http.client.HTTPException,
    ) as exc:
        logger.warning("Impossible de joindre GitHub Releases : %s", exc)
        return None

    tag = str(release.get("tag_name") or "").lstrip("vV")
    assets = release.get("assets") or []
    installer_url = ""
    portable_url = ""
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "")
        if name.lower() == INSTALLER_ASSET_NAME.lower():
            installer_url = url
        elif name.lower() == PORTABLE_ASSET_NAME.lower():
            portable_url = url

    if not tag or (not installer_url and not portable_url):
        logger.warning("Release GitHub sans assets exploitables")
        return None

    return UpdateInfo(
        latest_version=tag,
        installer_url=installer_url,
        portable_url=portable_url or _portable_url_from_installer(installer_url),
        description=str(release.get("body") or "").strip(),
        release_url=str(release.get("html_url") or ""),
        raw=release,
    )


def installed_exe_path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable)
    local = os.environ.get("LOCALAPPDATA", "")
    return Path(local) / "Programs" / "SlotKeeper" / "SlotKeeper.exe"


def _inno_install_dir() -> Path | None:
    """Lit InstallLocation depuis la clé de désinstallation Inno (si présente)."""
    try:
        import winreg

        key_path = (
            r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
            r"\{8F3C2A91-6B47-4E1D-9C55-2A1D8E4F7B30}_is1"
        )
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            value, _ = winreg.QueryValueEx(key, "InstallLocation")
        path = Path(str(value).strip().strip('"'))
        if path.is_dir():
            return path
    except OSError:
        return None
    return None


def resolve_update_target() -> Path:
    """Cible d'installation : dossier Inno si connu, sinon exe courant."""
    install_dir = _inno_install_dir()
    if install_dir is not None:
        return install_dir / PORTABLE_ASSET_NAME
    return installed_exe_path()


def cleanup_old_staging(keep_version: str = "") -> None:
    """Purge les vieux dossiers de staging (garde la version courante si fournie)."""
    root = updates_dir()
    for child in root.iterdir():
        try:
            if not child.is_dir():
                continue
            if keep_version and child.name == f"SlotKeeper-{keep_version}":
                continue
            if child.name.startswith("SlotKeeper-"):
                import shutil

                shutil.rmtree(child, ignore_errors=True)
            for partial in child.glob("*.partial") if child.is_dir() else []:
                partial.unlink(missing_ok=True)
        except OSError:
            continue
    for partial in root.glob("*.partial"):
        try:
            partial.unlink(missing_ok=True)
        except OSError:
            pass


def _write_apply_script(
    *,
    staged_exe: Path | None,
    staged_setup: Path | None,
    target_exe: Path,
    app_pid: int,
    new_version: str = "",
) -> Path:
    """Helper externe : attend la fermeture → installe (Inno) ou swap → relance une fois."""
    script = updates_dir() / "apply_update.cmd"
    log = update_log_path()
    target = str(target_exe)
    install_dir = str(target_exe.parent)
    lines = [
        "@echo off",
        "setlocal EnableExtensions",
        f'echo [%date% %time%] apply_update start pid={app_pid}>"{log}"',
        f'echo staged_exe={staged_exe or ""}>>"{log}"',
        f'echo staged_setup={staged_setup or ""}>>"{log}"',
        f'echo target={target}>>"{log}"',
        "set WAIT_COUNT=0",
        ":wait_pid",
        f'tasklist /FI "PID eq {app_pid}" 2>nul | find "{app_pid}" >nul',
        "if not errorlevel 1 (",
        "  set /a WAIT_COUNT+=1",
        "  if %WAIT_COUNT% GEQ 60 (",
        f'    echo [%date% %time%] wait_pid timeout — taskkill>>"{log}"',
        f"    taskkill /PID {app_pid} /F >nul 2>&1",
        "    goto wait_all_init",
        "  )",
        "  timeout /t 1 /nobreak >nul",
        "  goto wait_pid",
        ")",
        f'echo [%date% %time%] pid gone>>"{log}"',
        ":wait_all_init",
        "set WAIT_COUNT=0",
        ":wait_all",
        'tasklist /FI "IMAGENAME eq SlotKeeper.exe" /FI "USERNAME eq %USERNAME%" '
        '2>nul | find /I "SlotKeeper.exe" >nul',
        "if not errorlevel 1 (",
        "  set /a WAIT_COUNT+=1",
        "  if %WAIT_COUNT% GEQ 60 (",
        f'    echo [%date% %time%] wait_all timeout>>"{log}"',
        "    goto after_wait",
        "  )",
        "  timeout /t 1 /nobreak >nul",
        "  goto wait_all",
        ")",
        ":after_wait",
        f'echo [%date% %time%] no SlotKeeper.exe>>"{log}"',
        "timeout /t 5 /nobreak >nul",
    ]

    if staged_setup is not None:
        setup = str(staged_setup)
        lines += [
            f'if not exist "{setup}" (',
            f'  echo setup missing>>"{log}"',
            "  goto relaunch",
            ")",
            (
                f'"{setup}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART '
                f'/DIR="{install_dir}" /CLOSEAPPLICATIONS /NORESTARTAPPLICATIONS'
            ),
            "set SETUP_RC=%ERRORLEVEL%",
            f'echo [%date% %time%] setup rc=%SETUP_RC%>>"{log}"',
            "if not %SETUP_RC%==0 (",
            f'  echo setup failed — relaunch old>>"{log}"',
            "  goto relaunch",
            ")",
            "timeout /t 2 /nobreak >nul",
        ]
    elif staged_exe is not None:
        staged = str(staged_exe)
        backup = str(target_exe.with_suffix(".exe.bak"))
        lines += [
            f'if not exist "{staged}" (',
            f'  echo staged exe missing>>"{log}"',
            "  goto relaunch",
            ")",
            f'if exist "{target}" move /Y "{target}" "{backup}" >nul',
            f'copy /Y "{staged}" "{target}" >nul',
            "if errorlevel 1 (",
            f'  echo copy failed — restore bak>>"{log}"',
            f'  if exist "{backup}" move /Y "{backup}" "{target}" >nul',
            "  goto relaunch",
            ")",
            f'if exist "{backup}" del /F /Q "{backup}" >nul 2>&1',
            f'echo [%date% %time%] exe replaced>>"{log}"',
        ]
        if new_version:
            lines += [
                f'reg add "{INNO_UNINSTALL_KEY}" /v DisplayVersion /t REG_SZ /d "{new_version}" /f >nul 2>&1',
                f'reg add "{INNO_UNINSTALL_KEY}" /v DisplayName /t REG_SZ /d "SlotKeeper" /f >nul 2>&1',
            ]
    else:
        lines += [f'echo nothing to apply>>"{log}"', "goto relaunch"]

    lines += [
        ":relaunch",
        f'if not exist "{target}" (',
        f'  echo target missing>>"{log}"',
        "  endlocal",
        "  exit /b 5",
        ")",
        "timeout /t 2 /nobreak >nul",
        "set PYINSTALLER_RESET_ENVIRONMENT=1",
        'set "_PYI_APPLICATION_HOME_DIR="',
        'set "_PYI_ARCHIVE_FILE="',
        'set "_PYI_PARENT_PROCESS_LEVEL="',
        'set "_PYI_SPLASH_IPC="',
        'set "_MEIPASS="',
        'set "_MEIPASS2="',
        f'start "" "{target}"',
        f'echo [%date% %time%] relaunched>>"{log}"',
        "endlocal",
    ]
    # OEM/ANSI pour cmd.exe (chemins accentués) — fallback utf-8
    text = "\r\n".join(lines) + "\r\n"
    try:
        script.write_bytes(text.encode("mbcs", errors="replace"))
    except LookupError:
        script.write_text(text, encoding="utf-8")
    return script


def spawn_apply_helper(script: Path) -> None:
    """Démarre le helper hors du Job Object, sans env _PYI_* (relance propre)."""
    script_s = str(script)
    env = _clean_spawn_env()
    flags = (
        _CREATE_NO_WINDOW
        | _CREATE_NEW_PROCESS_GROUP
        | _CREATE_BREAKAWAY_FROM_JOB
        | _DETACHED_PROCESS
    )
    try:
        subprocess.Popen(
            ["cmd.exe", "/c", script_s],
            creationflags=flags,
            close_fds=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            cwd=str(script.parent),
        )
        logger.info("apply_update via Popen (env cleaned)")
        return
    except OSError as exc:
        logger.warning("Popen breakaway failed: %s — explorer fallback", exc)

    # Fallback : explorer lance hors du Job Object parent
    try:
        subprocess.Popen(
            ["explorer.exe", script_s],
            close_fds=True,
            env=env,
        )
        logger.info("apply_update via explorer.exe")
        return
    except OSError as exc:
        logger.warning("explorer fallback failed: %s", exc)

    try:
        import ctypes

        rc = int(ctypes.windll.shell32.ShellExecuteW(None, "open", script_s, None, None, 0))
        if rc > 32:
            logger.info("apply_update via ShellExecuteW rc=%s", rc)
            return
        raise RuntimeError(f"ShellExecuteW a échoué (code {rc})")
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Impossible de démarrer le helper de mise à jour : {exc}") from exc


def handoff_and_quit(script: Path) -> None:
    """Lance le helper (le quit UI est géré par l'appelant)."""
    spawn_apply_helper(script)
    logger.info("Handoff OK — helper démarré")


class UpdateCheckWorker(QThread):
    update_available = Signal(object)
    check_failed = Signal(str)
    up_to_date = Signal(str)

    def __init__(self, repo: str | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.repo = repo

    def run(self) -> None:
        try:
            if not is_frozen():
                self.up_to_date.emit(APP_VERSION)
                return
            cleanup_old_staging(keep_version=APP_VERSION)
            info = fetch_update_info(self.repo)
            if info is None:
                self.check_failed.emit("Impossible de vérifier les mises à jour.")
                return
            if is_newer(info.latest_version, APP_VERSION):
                self.update_available.emit(info)
            else:
                self.up_to_date.emit(info.latest_version)
        except Exception as exc:  # noqa: BLE001
            self.check_failed.emit(str(exc))


class UpdatePrepareWorker(QThread):
    """Télécharge la MAJ pendant que l'app reste ouverte (phase « préparation »)."""

    progress = Signal(int, int)  # bytes_done, bytes_total
    status = Signal(str)
    finished_ok = Signal(object)  # Path script
    finished_error = Signal(str)

    def __init__(self, info: UpdateInfo, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.info = info

    def run(self) -> None:
        try:
            staging = updates_dir() / f"SlotKeeper-{self.info.latest_version}"
            staging.mkdir(parents=True, exist_ok=True)

            staged_exe: Path | None = None
            staged_setup: Path | None = None
            use_setup = bool(self.info.installer_url) and (
                _inno_install_dir() is not None or getattr(sys, "frozen", False)
            )

            def _prog(done: int, total: int) -> None:
                self.progress.emit(done, total)

            def _abort() -> bool:
                return self.isInterruptionRequested()

            # Setup Inno si install Inno détectée ; sinon portable
            if use_setup and self.info.installer_url:
                self.status.emit("Téléchargement de l'installateur…")
                staged_setup = staging / INSTALLER_ASSET_NAME
                _http_download(
                    self.info.installer_url,
                    staged_setup,
                    progress=_prog,
                    expected_sha256=self.info.installer_sha256,
                    should_abort=_abort,
                )
                if staged_setup.stat().st_size < 1_000_000:
                    raise RuntimeError("Installateur téléchargé invalide (trop petit).")
            elif self.info.portable_url:
                self.status.emit("Téléchargement de SlotKeeper.exe…")
                staged_exe = staging / PORTABLE_ASSET_NAME
                _http_download(
                    self.info.portable_url,
                    staged_exe,
                    progress=_prog,
                    expected_sha256=self.info.portable_sha256,
                    should_abort=_abort,
                )
                if staged_exe.stat().st_size < 1_000_000:
                    raise RuntimeError("Fichier portable téléchargé invalide (trop petit).")
            elif self.info.installer_url:
                self.status.emit("Téléchargement de l'installateur…")
                staged_setup = staging / INSTALLER_ASSET_NAME
                _http_download(
                    self.info.installer_url,
                    staged_setup,
                    progress=_prog,
                    expected_sha256=self.info.installer_sha256,
                    should_abort=_abort,
                )
            else:
                raise RuntimeError("Aucun URL de mise à jour disponible.")

            if self.isInterruptionRequested():
                raise RuntimeError("Téléchargement annulé.")

            self.status.emit("Préparation du redémarrage…")
            script = _write_apply_script(
                staged_exe=staged_exe,
                staged_setup=staged_setup,
                target_exe=resolve_update_target(),
                app_pid=os.getpid(),
                new_version=self.info.latest_version,
            )
            self.finished_ok.emit(script)
        except Exception as exc:  # noqa: BLE001
            self.finished_error.emit(str(exc))


class UpdatePrepareDialog(QDialog):
    """UI « Americas-like » : préparation visible, puis handoff."""

    def __init__(self, info: UpdateInfo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.info = info
        self.script_path: Path | None = None
        self.setWindowTitle("Mise à jour SlotKeeper")
        self.setMinimumWidth(420)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setSpacing(12)

        self.title = QLabel(f"Préparation de SlotKeeper {info.latest_version}")
        self.title.setObjectName("titleLabel")
        root.addWidget(self.title)

        self.status = QLabel("Démarrage…")
        self.status.setObjectName("mutedLabel")
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        self.bar = QProgressBar()
        self.bar.setRange(0, 0)  # indéterminé jusqu'au Content-Length
        root.addWidget(self.bar)

        hint = QLabel(
            "L'application restera ouverte pendant le téléchargement.\n"
            "Quand tout sera prêt, elle se fermera puis se rouvrira à jour."
        )
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

        self._worker = UpdatePrepareWorker(info, self)
        self._worker.progress.connect(self._on_progress)
        self._worker.status.connect(self.status.setText)
        self._worker.finished_ok.connect(self._on_ready)
        self._worker.finished_error.connect(self._on_error)

    def start(self) -> None:
        self._worker.start()

    def _on_progress(self, done: int, total: int) -> None:
        if total > 0:
            self.bar.setRange(0, 100)
            self.bar.setValue(min(100, int(done * 100 / total)))
            mb_d = done / (1024 * 1024)
            mb_t = total / (1024 * 1024)
            self.status.setText(f"Téléchargement… {mb_d:.1f} / {mb_t:.1f} Mo")
        else:
            self.bar.setRange(0, 0)

    def _on_ready(self, script: object) -> None:
        if not isinstance(script, Path):
            self._on_error("Script de mise à jour invalide.")
            return
        self.script_path = script
        self.bar.setRange(0, 100)
        self.bar.setValue(100)
        self.status.setText("Prêt. Fermeture et installation…")
        self.buttons.setEnabled(False)
        self.accept()

    def _on_error(self, message: str) -> None:
        QMessageBox.critical(self, "Mise à jour", message)
        self.reject()

    def reject(self) -> None:
        if self._worker.isRunning():
            self._worker.requestInterruption()
            # Le worker urllib n'est pas interruptible finement — on laisse finir ou on ferme
        super().reject()


def prompt_and_prepare_update(parent: QWidget | None, info: UpdateInfo) -> Path | None:
    """Demande confirmation, prépare la MAJ, retourne le script d'apply ou None."""
    if not is_frozen():
        QMessageBox.information(
            parent,
            "Mise à jour",
            "Les mises à jour automatiques ne s'appliquent qu'à la version installée (.exe).",
        )
        return None
    changelog = info.description.strip() or "Une nouvelle version est disponible."
    if len(changelog) > 900:
        changelog = changelog[:900] + "…"

    answer = QMessageBox.question(
        parent,
        "Mise à jour disponible",
        f"SlotKeeper {info.latest_version} est disponible "
        f"(version actuelle : {APP_VERSION}).\n\n"
        f"{changelog}\n\n"
        "Préparer la mise à jour maintenant ?\n"
        "Quand elle sera prête, SlotKeeper se fermera puis se rouvrira à jour.",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.Yes,
    )
    if answer != QMessageBox.StandardButton.Yes:
        return None

    dialog = UpdatePrepareDialog(info, parent)
    dialog.start()
    if dialog.exec() != QDialog.DialogCode.Accepted or dialog.script_path is None:
        return None
    return dialog.script_path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))
