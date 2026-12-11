"""Auto-update via GitHub Releases + installateur silencieux."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtWidgets import QMessageBox, QWidget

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

# Win32 — sortir du Job Object PyInstaller sinon l'installeur meurt avec l'app
_CREATE_NO_WINDOW = 0x08000000
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000


@dataclass
class UpdateInfo:
    latest_version: str
    installer_url: str
    description: str = ""
    release_url: str = ""
    raw: dict[str, Any] | None = None


def _http_get_json(url: str, timeout: int = 20) -> dict[str, Any]:
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    with urlopen(request, timeout=timeout) as response:
        payload = response.read().decode("utf-8")
    data = json.loads(payload)
    if not isinstance(data, dict):
        raise ValueError("Réponse JSON inattendue")
    return data


def _http_download(url: str, dest: Path, timeout: int = 180) -> None:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response, dest.open("wb") as handle:
        while True:
            chunk = response.read(1024 * 64)
            if not chunk:
                break
            handle.write(chunk)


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


def fetch_update_info(repo: str | None = None) -> UpdateInfo | None:
    """Récupère la dernière release (update.json asset, sinon API GitHub)."""
    repo = (repo or GITHUB_REPO).strip()
    if not repo or "/" not in repo:
        logger.warning("GITHUB_REPO non configuré — skip auto-update")
        return None

    # 1) Asset update.json sur la latest release (changelog riche)
    try:
        data = _http_get_json(github_latest_update_json_url(repo))
        latest = str(data.get("latest_version") or "").strip()
        installer = str(data.get("installer_url") or "").strip()
        if latest and installer:
            return UpdateInfo(
                latest_version=latest.lstrip("vV"),
                installer_url=installer,
                description=_description_from_update_json(data),
                release_url=str(data.get("release_url") or ""),
                raw=data,
            )
    except (HTTPError, URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
        logger.info("update.json indisponible (%s) — fallback API releases", exc)

    # 2) Fallback API GitHub Releases
    try:
        release = _http_get_json(github_api_latest_release_url(repo))
    except (HTTPError, URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
        logger.warning("Impossible de joindre GitHub Releases : %s", exc)
        return None

    tag = str(release.get("tag_name") or "").lstrip("vV")
    assets = release.get("assets") or []
    installer_url = ""
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "")
        if name.lower() == INSTALLER_ASSET_NAME.lower():
            installer_url = str(asset.get("browser_download_url") or "")
            break
    if not installer_url:
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            name = str(asset.get("name") or "").lower()
            if name.endswith("_setup.exe") or name.endswith("setup.exe"):
                installer_url = str(asset.get("browser_download_url") or "")
                break

    if not tag or not installer_url:
        logger.warning("Release GitHub sans tag ou sans installateur")
        return None

    return UpdateInfo(
        latest_version=tag,
        installer_url=installer_url,
        description=str(release.get("body") or "").strip(),
        release_url=str(release.get("html_url") or ""),
        raw=release,
    )


def _installed_exe_path() -> Path:
    """Chemin de SlotKeeper.exe après installation (frozen) ou emplacement standard."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable)
    local = os.environ.get("LOCALAPPDATA", "")
    return Path(local) / "Programs" / "SlotKeeper" / "SlotKeeper.exe"


def _write_update_script(setup_path: Path, exe_path: Path, app_pid: int) -> Path:
    """Script cmd : attend la fin de l'app, lance Inno, relance SlotKeeper une seule fois.

    Important : un seul `start` après setup OK. Un double lancement (Inno [Run]
    + ce script) fait planter le bootloader onefile (_MEI*/python313.dll introuvable).
    """
    temp = Path(tempfile.gettempdir())
    script = temp / "slotkeeper_update.cmd"
    log = temp / "slotkeeper_update.log"
    lines = [
        "@echo off",
        "setlocal EnableExtensions",
        f'echo [%date% %time%] update start pid={app_pid} > "{log}"',
        f'echo setup={setup_path} >> "{log}"',
        f'echo exe={exe_path} >> "{log}"',
        # 1) Attendre la sortie du process qui a lancé la MAJ
        ":wait_pid",
        f'tasklist /FI "PID eq {app_pid}" 2>nul | find "{app_pid}" >nul',
        "if not errorlevel 1 (",
        "  timeout /t 1 /nobreak >nul",
        "  goto wait_pid",
        ")",
        f'echo [%date% %time%] pid exited >> "{log}"',
        # 2) S'assurer qu'aucune autre instance SlotKeeper ne tourne (tray, double start)
        ":wait_all",
        'tasklist /FI "IMAGENAME eq SlotKeeper.exe" 2>nul | find /I "SlotKeeper.exe" >nul',
        "if not errorlevel 1 (",
        "  timeout /t 1 /nobreak >nul",
        "  goto wait_all",
        ")",
        f'echo [%date% %time%] no SlotKeeper.exe left >> "{log}"',
        "timeout /t 2 /nobreak >nul",
        # 3) Install silencieuse — /NORESTARTAPPLICATIONS évite qu'Inno relance
        #    l'exe en parallèle de ce script (double _MEI → python313.dll missing)
        (
            f'"{setup_path}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART '
            f"/CLOSEAPPLICATIONS /NORESTARTAPPLICATIONS"
        ),
        "set SETUP_RC=%ERRORLEVEL%",
        f'echo [%date% %time%] setup exit=%SETUP_RC% >> "{log}"',
        "if not %SETUP_RC%==0 (",
        f'  echo setup failed — no relaunch >> "{log}"',
        "  exit /b %SETUP_RC%",
        ")",
        # 4) Laisser AV / handles se calmer avant le bootloader onefile
        "timeout /t 4 /nobreak >nul",
        f'if not exist "{exe_path}" (',
        f'  echo exe missing after setup >> "{log}"',
        "  exit /b 1",
        ")",
        # 5) Une seule relance
        f'start "" "{exe_path}"',
        f'echo [%date% %time%] relaunched once >> "{log}"',
        "endlocal",
    ]
    script.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    return script


def _spawn_detached(script: Path) -> None:
    """Lance le script hors du Job Object parent (sinon Windows le tue à la sortie)."""
    script_s = str(script)

    # 1) Préférer ShellExecute → processus créé via le shell, hors job PyInstaller
    try:
        import ctypes

        rc = int(ctypes.windll.shell32.ShellExecuteW(None, "open", script_s, None, None, 0))
        if rc > 32:
            logger.info("Update script lancé via ShellExecuteW (rc=%s)", rc)
            return
        logger.warning("ShellExecuteW a échoué (rc=%s) — fallback CreateProcess", rc)
    except Exception as exc:  # noqa: BLE001
        logger.warning("ShellExecuteW indisponible (%s) — fallback CreateProcess", exc)

    flags = _CREATE_NO_WINDOW | _CREATE_NEW_PROCESS_GROUP | _CREATE_BREAKAWAY_FROM_JOB
    try:
        subprocess.Popen(
            ["cmd.exe", "/c", script_s],
            creationflags=flags,
            close_fds=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        logger.info("Update script lancé via CreateProcess breakaway")
        return
    except OSError as exc:
        logger.warning("BREAKAWAY refusé (%s) — dernier recours sans breakaway", exc)

    subprocess.Popen(
        ["cmd.exe", "/c", script_s],
        creationflags=_CREATE_NO_WINDOW | _CREATE_NEW_PROCESS_GROUP,
        close_fds=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def download_and_apply_update(installer_url: str) -> None:
    """Télécharge l'installeur Inno, l'applique hors process, puis relance l'app."""
    downloads = Path.home() / "Downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    setup_path = downloads / INSTALLER_ASSET_NAME

    try:
        _http_download(installer_url, setup_path)
    except Exception:
        setup_path = Path(tempfile.gettempdir()) / INSTALLER_ASSET_NAME
        _http_download(installer_url, setup_path)

    if not setup_path.is_file() or setup_path.stat().st_size < 1_000_000:
        raise RuntimeError(f"Téléchargement installateur invalide : {setup_path}")

    exe_path = _installed_exe_path()
    script = _write_update_script(setup_path, exe_path, os.getpid())
    _spawn_detached(script)
    logger.info("Installateur planifié (%s) — fermeture de SlotKeeper", script)
    os._exit(0)


class UpdateCheckWorker(QThread):
    update_available = Signal(object)  # UpdateInfo
    check_failed = Signal(str)
    up_to_date = Signal(str)

    def __init__(self, repo: str | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.repo = repo

    def run(self) -> None:
        try:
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


class UpdateDownloadWorker(QThread):
    finished_ok = Signal()
    finished_error = Signal(str)

    def __init__(self, installer_url: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.installer_url = installer_url

    def run(self) -> None:
        try:
            download_and_apply_update(self.installer_url)
            self.finished_ok.emit()
        except Exception as exc:  # noqa: BLE001
            self.finished_error.emit(str(exc))


def prompt_and_install_update(parent: QWidget | None, info: UpdateInfo) -> UpdateDownloadWorker | None:
    """Affiche la modale de mise à jour ; retourne le worker si accepté."""
    changelog = info.description.strip() or "Une nouvelle version est disponible."
    if len(changelog) > 1200:
        changelog = changelog[:1200] + "…"

    answer = QMessageBox.question(
        parent,
        "Mise à jour disponible",
        f"SlotKeeper {info.latest_version} est disponible "
        f"(version actuelle : {APP_VERSION}).\n\n"
        f"{changelog}\n\n"
        "Télécharger et installer maintenant ?\n"
        "L'application se fermera puis redémarrera.",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.Yes,
    )
    if answer != QMessageBox.StandardButton.Yes:
        return None

    worker = UpdateDownloadWorker(info.installer_url, parent)
    return worker


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))
