"""Mise à jour type launcher : préparer à chaud → fermer → swap rapide → relancer."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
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
    PORTABLE_ZIP_ASSET_NAME,
    UPDATE_JSON_ASSET_NAME,
    allow_update_in_dev,
    github_api_latest_release_url,
    github_latest_update_json_url,
    is_newer,
    is_valid_version,
    normalize_semver,
    update_base_url,
)

logger = logging.getLogger("slotkeeper.updater")

USER_AGENT = f"SlotKeeper/{APP_VERSION}"
PORTABLE_ASSET_NAME = "SlotKeeper.exe"
MSG_DOWNLOAD_CANCELLED = "Téléchargement annulé."
FALLBACK_SETUP_LABEL = ":fallback_setup"
SHELL_EXECUTE_SW_HIDE = 0
UPDATE_DIALOG_TITLE = "Mise à jour"
# Clé désinstall Inno (AppId + _is1) — HKCU car PrivilegesRequired=lowest
INNO_UNINSTALL_KEY = (
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall"
    r"\{8F3C2A91-6B47-4E1D-9C55-2A1D8E4F7B30}_is1"
)
INNO_UNINSTALL_SUBKEY = (
    r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    r"\{8F3C2A91-6B47-4E1D-9C55-2A1D8E4F7B30}_is1"
)

_CREATE_NO_WINDOW = 0x08000000
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000
_PYI_ENV_KILL = (
    "_PYI_APPLICATION_HOME_DIR",
    "_PYI_ARCHIVE_FILE",
    "_PYI_PARENT_PROCESS_LEVEL",
    "_PYI_SPLASH_IPC",
    "_MEIPASS",
    "_MEIPASS2",
)

_VERSION_SAFE_RE = re.compile(r"^\d+\.\d+\.\d+$")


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


def pending_update_path() -> Path:
    return updates_dir() / "update-pending.json"


def just_updated_marker_path() -> Path:
    return updates_dir() / "just-updated.flag"


def dry_run_target_dir() -> Path | None:
    raw = os.environ.get("SLOTKEEPER_UPDATE_TARGET_DIR", "").strip()
    return Path(raw) if raw else None


def updates_allowed() -> bool:
    return is_frozen() or allow_update_in_dev()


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


_FETCH_ERRORS = (ValueError, json.JSONDecodeError, OSError, http.client.HTTPException)


def _stream_to_partial(
    response: Any,
    tmp: Path,
    *,
    total: int,
    progress: Callable[[int, int], None] | None,
    should_abort: Callable[[], bool] | None,
) -> int:
    done = 0
    with tmp.open("wb") as handle:
        while True:
            if should_abort and should_abort():
                raise RuntimeError(MSG_DOWNLOAD_CANCELLED)
            chunk = response.read(1024 * 64)
            if not chunk:
                break
            handle.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    return done


def _validate_download(tmp: Path, *, total: int, done: int, expected_sha256: str) -> None:
    if total > 0 and done != total:
        raise RuntimeError(f"Téléchargement tronqué ({done} / {total} octets).")
    if expected_sha256:
        actual = _sha256_file(tmp)
        if actual.lower() != expected_sha256.lower():
            raise RuntimeError("Checksum SHA-256 invalide — fichier corrompu ou altéré.")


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
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".partial")
        try:
            done = _stream_to_partial(
                response,
                tmp,
                total=total,
                progress=progress,
                should_abort=should_abort,
            )
            _validate_download(tmp, total=total, done=done, expected_sha256=expected_sha256)
            tmp.replace(dest)
        except (RuntimeError, OSError):
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
            raise


def _features_description(features: dict[str, Any]) -> str:
    chunks: list[str] = []
    for key, category in features.items():
        if not isinstance(category, dict):
            continue
        title = category.get("title") or key.replace("_", " ").title()
        items = category.get("items") or []
        if not items:
            continue
        chunks.append(f"{title} :")
        chunks.extend(f"- {item}" for item in items)
        chunks.append("")
    return "\n".join(chunks).strip()


def _description_from_update_json(data: dict[str, Any]) -> str:
    features = data.get("features") or {}
    if isinstance(features, dict) and features:
        return _features_description(features)
    return str(data.get("description") or "").strip()


def _portable_url_from_installer(installer_url: str) -> str:
    if INSTALLER_ASSET_NAME in installer_url:
        return installer_url.replace(INSTALLER_ASSET_NAME, PORTABLE_ZIP_ASSET_NAME)
    if installer_url.endswith(PORTABLE_ASSET_NAME):
        return installer_url[: -len(PORTABLE_ASSET_NAME)] + PORTABLE_ZIP_ASSET_NAME
    return ""


def _rewrite_asset_url(url: str) -> str:
    """Si SLOTKEEPER_UPDATE_BASE_URL est défini, réécrit l'URL vers le serveur local."""
    base = update_base_url()
    if not base or not url:
        return url
    name = url.rstrip("/").rsplit("/", 1)[-1]
    if not name:
        return url
    return f"{base}/{name}"


def _urls_from_update_json(data: dict[str, Any]) -> tuple[str, str] | None:
    installer = _rewrite_asset_url(str(data.get("installer_url") or "").strip())
    portable_raw = str(data.get("portable_url") or "").strip()
    portable = _rewrite_asset_url(portable_raw or _portable_url_from_installer(installer))
    if not (installer or portable):
        return None
    return installer, portable


def _info_from_update_json(data: dict[str, Any]) -> UpdateInfo | None:
    latest_raw = str(data.get("latest_version") or "").strip()
    if not latest_raw or not is_valid_version(latest_raw):
        return None
    urls = _urls_from_update_json(data)
    if urls is None:
        return None
    installer, portable = urls
    return UpdateInfo(
        latest_version=normalize_semver(latest_raw),
        installer_url=installer,
        portable_url=portable,
        description=_description_from_update_json(data),
        release_url=str(data.get("release_url") or ""),
        installer_sha256=str(data.get("installer_sha256") or "").strip(),
        portable_sha256=str(data.get("portable_sha256") or "").strip(),
        raw=data,
    )


def _asset_urls_from_release(release: dict[str, Any]) -> tuple[str, str]:
    installer_url = ""
    portable_url = ""
    portable_names = {PORTABLE_ZIP_ASSET_NAME.lower(), PORTABLE_ASSET_NAME.lower()}
    for asset in release.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        lower = str(asset.get("name") or "").lower()
        url = str(asset.get("browser_download_url") or "")
        if lower == INSTALLER_ASSET_NAME.lower():
            installer_url = url
        elif lower in portable_names:
            portable_url = url
    return installer_url, portable_url


def _info_from_github_release(release: dict[str, Any]) -> UpdateInfo | None:
    tag_raw = str(release.get("tag_name") or "").lstrip("vV")
    if not is_valid_version(tag_raw):
        return None
    installer_url, portable_url = _asset_urls_from_release(release)
    if not installer_url and not portable_url:
        return None
    return UpdateInfo(
        latest_version=normalize_semver(tag_raw),
        installer_url=_rewrite_asset_url(installer_url),
        portable_url=_rewrite_asset_url(
            portable_url or _portable_url_from_installer(installer_url)
        ),
        description=str(release.get("body") or "").strip(),
        release_url=str(release.get("html_url") or ""),
        raw=release,
    )


def _fetch_from_base_url(base: str) -> UpdateInfo | None:
    try:
        return _info_from_update_json(_http_get_json(f"{base}/{UPDATE_JSON_ASSET_NAME}"))
    except _FETCH_ERRORS as exc:
        logger.warning("Feed local indisponible (%s)", exc)
        return None


def _fetch_github_update_json(repo: str) -> UpdateInfo | None:
    try:
        return _info_from_update_json(_http_get_json(github_latest_update_json_url(repo)))
    except _FETCH_ERRORS as exc:
        logger.info("update.json indisponible (%s) — fallback API releases", exc)
        return None


def _fetch_github_release(repo: str) -> UpdateInfo | None:
    try:
        release = _http_get_json(github_api_latest_release_url(repo))
    except _FETCH_ERRORS as exc:
        logger.warning("Impossible de joindre GitHub Releases : %s", exc)
        return None
    info = _info_from_github_release(release)
    if info is None:
        logger.warning("Release GitHub sans assets exploitables")
    return info


def fetch_update_info(repo: str | None = None) -> UpdateInfo | None:
    """Récupère la dernière release (update.json, sinon API GitHub)."""
    base = update_base_url()
    if base:
        return _fetch_from_base_url(base)

    repo = (repo or GITHUB_REPO).strip()
    if not repo or "/" not in repo:
        logger.warning("GITHUB_REPO non configuré — skip auto-update")
        return None

    return _fetch_github_update_json(repo) or _fetch_github_release(repo)


def installed_exe_path() -> Path:
    override = dry_run_target_dir()
    if override is not None:
        return override / PORTABLE_ASSET_NAME
    if getattr(sys, "frozen", False):
        return Path(sys.executable)
    local = os.environ.get("LOCALAPPDATA", "")
    return Path(local) / "Programs" / "SlotKeeper" / PORTABLE_ASSET_NAME


def _inno_install_dir() -> Path | None:
    """Lit InstallLocation depuis la clé de désinstallation Inno (si présente)."""
    override = dry_run_target_dir()
    if override is not None:
        return override
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INNO_UNINSTALL_SUBKEY) as key:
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


def resolve_install_dir() -> Path:
    return resolve_update_target().parent


def _staging_keep_names(keep_version: str) -> set[str]:
    if not keep_version or not _VERSION_SAFE_RE.match(keep_version):
        return set()
    return {f"SlotKeeper-{keep_version}", f"prepared-{keep_version}"}


def _is_staging_dir(name: str) -> bool:
    return name.startswith(("SlotKeeper-", "prepared-"))


def _unlink_partials(folder: Path) -> None:
    for partial in folder.glob("*.partial"):
        try:
            partial.unlink(missing_ok=True)
        except OSError:
            pass


def cleanup_old_staging(keep_version: str = "") -> None:
    """Purge les vieux dossiers de staging (garde la version courante si fournie)."""
    root = updates_dir()
    keep_names = _staging_keep_names(keep_version)
    for child in root.iterdir():
        try:
            if not child.is_dir() or child.name in keep_names:
                continue
            if _is_staging_dir(child.name):
                shutil.rmtree(child, ignore_errors=True)
            elif child.is_dir():
                _unlink_partials(child)
        except OSError:
            continue
    _unlink_partials(root)


def _extract_zip_to_prepared(zip_path: Path, prepared: Path) -> Path:
    """Extrait le zip onedir dans prepared/ et retourne la racine contenant l'exe."""
    if prepared.exists():
        shutil.rmtree(prepared, ignore_errors=True)
    prepared.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(prepared)

    direct = prepared / PORTABLE_ASSET_NAME
    if direct.is_file():
        return prepared
    nested = prepared / "SlotKeeper" / PORTABLE_ASSET_NAME
    if nested.is_file():
        return prepared / "SlotKeeper"
    for candidate in prepared.rglob(PORTABLE_ASSET_NAME):
        if candidate.is_file():
            return candidate.parent
    raise RuntimeError(f"Archive portable invalide : {PORTABLE_ASSET_NAME} introuvable.")


def write_pending_update(info: UpdateInfo, script: Path) -> None:
    payload = {
        "latest_version": info.latest_version,
        "script": str(script),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    pending_update_path().write_text(json.dumps(payload, indent=2), encoding="utf-8")


def clear_pending_update() -> None:
    try:
        pending_update_path().unlink(missing_ok=True)
    except OSError:
        pass


def load_pending_update() -> dict[str, Any] | None:
    path = pending_update_path()
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def mark_just_updated() -> None:
    just_updated_marker_path().write_text(
        datetime.now().isoformat(timespec="seconds"),
        encoding="utf-8",
    )


def consume_just_updated(*, max_age_seconds: float = 30.0) -> bool:
    """True si une MAJ vient d'être appliquée (skip check update immédiat)."""
    path = just_updated_marker_path()
    if not path.is_file():
        return False
    try:
        age = datetime.now().timestamp() - path.stat().st_mtime
        path.unlink(missing_ok=True)
        return age <= max_age_seconds
    except OSError:
        return False


def _cmd_wait_lines(log: str, app_pid: int) -> list[str]:
    # Poll court (Velopack-style --waitPid). PowerShell TOUJOURS Hidden — jamais de terminal.
    wait_pid = (
        "powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command "
        f"\"$d=(Get-Date).AddSeconds(8); "
        f"while ((Get-Date) -lt $d -and (Get-Process -Id {app_pid} -EA SilentlyContinue)) "
        f"{{ Start-Sleep -Milliseconds 200 }}; "
        f"if (Get-Process -Id {app_pid} -EA SilentlyContinue) {{ Stop-Process -Id {app_pid} -Force }}; "
        f"$d2=(Get-Date).AddSeconds(5); "
        "while ((Get-Date) -lt $d2 -and (Get-Process -Name 'SlotKeeper' -EA SilentlyContinue)) "
        '{ Start-Sleep -Milliseconds 200 }; '
        "Get-Process -Name 'SlotKeeper' -EA SilentlyContinue | Stop-Process -Force\""
    )
    return [
        wait_pid,
        f'echo [%date% %time%] pid gone>>"{log}"',
    ]


def _cmd_arp_lines(log: str, new_version: str, install_dir: str) -> list[str]:
    install_date = datetime.now().strftime("%Y%m%d")
    return [
        f'reg add "{INNO_UNINSTALL_KEY}" /v DisplayVersion /t REG_SZ /d "{new_version}" /f >nul 2>&1',
        f'reg add "{INNO_UNINSTALL_KEY}" /v DisplayName /t REG_SZ /d "SlotKeeper" /f >nul 2>&1',
        f'reg add "{INNO_UNINSTALL_KEY}" /v InstallDate /t REG_SZ /d "{install_date}" /f >nul 2>&1',
        f'reg add "{INNO_UNINSTALL_KEY}" /v InstallLocation /t REG_SZ /d "{install_dir}" /f >nul 2>&1',
        f'echo [%date% %time%] arp DisplayVersion={new_version}>>"{log}"',
    ]


def _cmd_fast_path_lines(log: str, prepared: str, install_dir: str, new_version: str) -> list[str]:
    # Mirror prepared → install (fichiers déjà extraits à chaud).
    return [
        f'if not exist "{prepared}\\{PORTABLE_ASSET_NAME}" (',
        f'  echo prepared missing>>"{log}"',
        "  goto fallback_setup",
        ")",
        f'if not exist "{install_dir}" mkdir "{install_dir}"',
        (
            f'robocopy "{prepared}" "{install_dir}" /E /IS /IT /R:1 /W:1 '
            f'/NFL /NDL /NJH /NJS /NP >nul'
        ),
        "set RC=%ERRORLEVEL%",
        f'echo [%date% %time%] robocopy rc=%RC%>>"{log}"',
        "if %RC% GEQ 8 (",
        f'  echo fast path failed>>"{log}"',
        "  goto fallback_setup",
        ")",
        *_cmd_arp_lines(log, new_version, install_dir),
        f'echo [%date% %time%] fast path ok>>"{log}"',
        "goto relaunch",
    ]


def _cmd_setup_lines(log: str, setup: str, install_dir: str) -> list[str]:
    return [
        FALLBACK_SETUP_LABEL,
        f'if not exist "{setup}" (',
        f'  echo setup missing>>"{log}"',
        "  goto relaunch",
        ")",
        (
            f'"{setup}" /VERYSILENT /SP- /SUPPRESSMSGBOXES /NORESTART '
            f'/DIR="{install_dir}" /CLOSEAPPLICATIONS /NORESTARTAPPLICATIONS'
        ),
        "set SETUP_RC=%ERRORLEVEL%",
        f'echo [%date% %time%] setup rc=%SETUP_RC%>>"{log}"',
        "if not %SETUP_RC%==0 (",
        f'  echo setup failed — relaunch old>>"{log}"',
        ")",
    ]


def _dev_pythonw() -> Path:
    """Interpréteur sans console pour relance en mode test local."""
    exe = Path(sys.executable)
    for name in ("pythonw.exe", "pythonw"):
        candidate = exe.with_name(name)
        if candidate.is_file():
            return candidate
    return exe


def _relaunch_start_line(target: str) -> str:
    """Commande de relance : exe windowed installé, ou pythonw main.py en test local."""
    custom = os.environ.get("SLOTKEEPER_UPDATE_RELAUNCH_CMD", "").strip()
    if custom:
        return f"start \"\" {custom}"
    if not is_frozen() and allow_update_in_dev():
        main_py = Path(__file__).resolve().parent.parent / "main.py"
        # pythonw = pas de fenêtre terminal (contrairement à python.exe)
        return f'start "" "{_dev_pythonw()}" "{main_py}"'
    # Build --windowed : start de l'exe n'ouvre pas de console
    return f'start "" "{target}"'


def _cmd_relaunch_lines(log: str, target: str) -> list[str]:
    marker = str(just_updated_marker_path())
    lines = [
        ":relaunch",
        f'if not exist "{target}" (',
        f'  echo target missing>>"{log}"',
        "  endlocal",
        "  exit /b 5",
        ")",
        "set PYINSTALLER_RESET_ENVIRONMENT=1",
        'set "_PYI_APPLICATION_HOME_DIR="',
        'set "_PYI_ARCHIVE_FILE="',
        'set "_PYI_PARENT_PROCESS_LEVEL="',
        'set "_PYI_SPLASH_IPC="',
        'set "_MEIPASS="',
        'set "_MEIPASS2="',
    ]
    # Repasse les overrides de test au process relancé (sinon le feed local disparaît)
    for key in (
        "SLOTKEEPER_UPDATE_BASE_URL",
        "SLOTKEEPER_ALLOW_UPDATE_IN_DEV",
        "SLOTKEEPER_UPDATE_ALLOW_SMALL",
        "SLOTKEEPER_UPDATE_TARGET_DIR",
        "SLOTKEEPER_GITHUB_REPO",
    ):
        val = os.environ.get(key, "").strip()
        if val:
            # Échappe les % pour cmd
            safe = val.replace("%", "%%")
            lines.append(f'set "{key}={safe}"')
    lines += [
        f'echo %date% %time%>"{marker}"',
        _relaunch_start_line(target),
        f'echo [%date% %time%] relaunched>>"{log}"',
        "endlocal",
    ]
    return lines


def _cmd_apply_body_lines(
    *,
    log: str,
    prepared_dir: Path | None,
    staged_setup: Path | None,
    install_dir: str,
    new_version: str,
) -> list[str]:
    if prepared_dir is not None:
        lines = _cmd_fast_path_lines(log, str(prepared_dir), install_dir, new_version)
        if staged_setup is not None:
            return lines + _cmd_setup_lines(log, str(staged_setup), install_dir)
        return lines + [FALLBACK_SETUP_LABEL, f'echo no setup fallback>>"{log}"']
    if staged_setup is not None:
        return [
            FALLBACK_SETUP_LABEL,
            *_cmd_setup_lines(log, str(staged_setup), install_dir)[1:],
        ]
    return [f'echo nothing to apply>>"{log}"']


def _write_apply_script(
    *,
    prepared_dir: Path | None,
    staged_setup: Path | None,
    target_exe: Path,
    app_pid: int,
    new_version: str = "",
) -> Path:
    """Helper externe : attend la fermeture → fast-path mirror (ou Inno) → relance une fois."""
    if new_version and not _VERSION_SAFE_RE.match(new_version):
        raise ValueError(f"Version unsafe pour script : {new_version!r}")

    script = updates_dir() / "apply_update.cmd"
    log = update_log_path()
    target = str(target_exe)
    install_dir = str(target_exe.parent)
    lines = [
        "@echo off",
        "setlocal EnableExtensions",
        f'echo [%date% %time%] apply_update start pid={app_pid}>"{log}"',
        f'echo prepared={prepared_dir or ""}>>"{log}"',
        f'echo staged_setup={staged_setup or ""}>>"{log}"',
        f'echo target={target}>>"{log}"',
        *_cmd_wait_lines(log, app_pid),
        *_cmd_apply_body_lines(
            log=log,
            prepared_dir=prepared_dir,
            staged_setup=staged_setup,
            install_dir=install_dir,
            new_version=new_version,
        ),
        *_cmd_relaunch_lines(log, target),
    ]
    text = "\r\n".join(lines) + "\r\n"
    try:
        script.write_bytes(text.encode("mbcs", errors="replace"))
    except LookupError:
        script.write_text(text, encoding="utf-8")
    return script


def _write_hidden_launcher(script: Path) -> Path:
    """VBS : lance le .cmd avec fenêtre 0 (aucun terminal visible)."""
    vbs = updates_dir() / "apply_update_launch.vbs"
    script_s = str(script).replace('"', "")
    # sh.Run cmd, 0, False → style 0 = hidden
    content = (
        'Set sh = CreateObject("WScript.Shell")\r\n'
        f'sh.Run "cmd.exe /c ""{script_s}""", 0, False\r\n'
    )
    vbs.write_text(content, encoding="ascii", errors="replace")
    return vbs


def spawn_apply_helper(script: Path) -> None:
    """Démarre le helper hors du Job Object, sans env _PYI_*, sans fenêtre console."""
    script_s = str(script)
    env = _clean_spawn_env()
    flags = _CREATE_NO_WINDOW | _CREATE_NEW_PROCESS_GROUP | _CREATE_BREAKAWAY_FROM_JOB

    # 1) VBS + wscript : chemin le plus fiable pour zéro UI console
    try:
        vbs = _write_hidden_launcher(script)
        subprocess.Popen(
            ["wscript.exe", "//B", "//Nologo", str(vbs)],
            creationflags=flags,
            close_fds=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            cwd=str(script.parent),
        )
        logger.info("apply_update via wscript (hidden)")
        return
    except OSError as exc:
        logger.warning("wscript hidden launch failed: %s — Popen fallback", exc)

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
        logger.info("apply_update via Popen CREATE_NO_WINDOW")
        return
    except OSError as exc:
        logger.warning("Popen breakaway failed: %s", exc)

    try:
        import ctypes

        rc = int(
            ctypes.windll.shell32.ShellExecuteW(
                None, "open", script_s, None, None, SHELL_EXECUTE_SW_HIDE
            )
        )
        if rc > 32:
            logger.info("apply_update via ShellExecuteW SW_HIDE rc=%s", rc)
            return
        raise RuntimeError(f"ShellExecuteW a échoué (code {rc})")
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Impossible de démarrer le helper de mise à jour : {exc}") from exc


def handoff_and_quit(script: Path) -> None:
    """Lance le helper (le quit UI est géré par l'appelant)."""
    spawn_apply_helper(script)
    clear_pending_update()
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
            if not updates_allowed():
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
    """Télécharge + extrait la MAJ pendant que l'app reste ouverte (prepare à chaud)."""

    progress = Signal(int, int)  # bytes_done, bytes_total
    status = Signal(str)
    finished_ok = Signal(object)  # Path script
    finished_error = Signal(str)

    def __init__(self, info: UpdateInfo, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.info = info

    def _download_asset(
        self,
        url: str,
        dest: Path,
        *,
        label: str,
        sha256: str,
        min_size: int = 1_000_000,
    ) -> Path:
        self.status.emit(label)
        _http_download(
            url,
            dest,
            progress=lambda d, t: self.progress.emit(d, t),
            expected_sha256=sha256,
            should_abort=self.isInterruptionRequested,
        )
        if min_size > 0 and dest.stat().st_size < min_size:
            # En mode test local, autoriser des faux assets plus petits via env
            if os.environ.get("SLOTKEEPER_UPDATE_ALLOW_SMALL", "").strip() not in (
                "1",
                "true",
                "yes",
            ):
                raise RuntimeError(f"Fichier téléchargé invalide (trop petit) : {dest.name}")
        return dest

    def _portable_is_zip(self) -> bool:
        url = self.info.portable_url.lower()
        return url.endswith(".zip") or PORTABLE_ZIP_ASSET_NAME.lower() in url

    def _stage_portable_zip(self, staging: Path) -> Path:
        zip_path = staging / PORTABLE_ZIP_ASSET_NAME
        self._download_asset(
            self.info.portable_url,
            zip_path,
            label="Téléchargement du package…",
            sha256=self.info.portable_sha256,
        )
        if self.isInterruptionRequested():
            raise RuntimeError(MSG_DOWNLOAD_CANCELLED)
        self.status.emit("Extraction du package…")
        prepared_root = staging.parent / f"prepared-{self.info.latest_version}"
        return _extract_zip_to_prepared(zip_path, prepared_root)

    def _stage_portable_exe(self, staging: Path) -> Path:
        exe = self._download_asset(
            self.info.portable_url,
            staging / PORTABLE_ASSET_NAME,
            label=f"Téléchargement de {PORTABLE_ASSET_NAME}…",
            sha256=self.info.portable_sha256,
        )
        prepared_root = staging.parent / f"prepared-{self.info.latest_version}"
        if prepared_root.exists():
            shutil.rmtree(prepared_root, ignore_errors=True)
        prepared_root.mkdir(parents=True, exist_ok=True)
        shutil.copy2(exe, prepared_root / PORTABLE_ASSET_NAME)
        return prepared_root

    def _stage_assets(self, staging: Path) -> tuple[Path | None, Path | None]:
        """Retourne (prepared_dir, staged_setup). Prefer zip portable pour fast-path."""
        prepared: Path | None = None
        if self.info.portable_url:
            if self._portable_is_zip():
                prepared = self._stage_portable_zip(staging)
            else:
                prepared = self._stage_portable_exe(staging)

        setup: Path | None = None
        if self.info.installer_url and prepared is None:
            setup = self._download_asset(
                self.info.installer_url,
                staging / INSTALLER_ASSET_NAME,
                label="Téléchargement de l'installateur…",
                sha256=self.info.installer_sha256,
            )

        if prepared is None and setup is None:
            raise RuntimeError("Aucun URL de mise à jour disponible.")
        return prepared, setup

    def _prepare_script(self) -> Path:
        if not is_valid_version(self.info.latest_version):
            raise RuntimeError(f"Version distante invalide : {self.info.latest_version}")
        staging = updates_dir() / f"SlotKeeper-{self.info.latest_version}"
        staging.mkdir(parents=True, exist_ok=True)
        prepared, staged_setup = self._stage_assets(staging)
        if self.isInterruptionRequested():
            raise RuntimeError(MSG_DOWNLOAD_CANCELLED)
        self.status.emit("Préparation du redémarrage…")
        return _write_apply_script(
            prepared_dir=prepared,
            staged_setup=staged_setup,
            target_exe=resolve_update_target(),
            app_pid=os.getpid(),
            new_version=self.info.latest_version,
        )

    def run(self) -> None:
        try:
            self.finished_ok.emit(self._prepare_script())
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
        self.bar.setRange(0, 0)
        root.addWidget(self.bar)

        hint = QLabel(
            "L'application restera ouverte pendant le téléchargement et la préparation.\n"
            "Quand tout sera prêt, elle se fermera brièvement puis se rouvrira à jour."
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
        QMessageBox.critical(self, UPDATE_DIALOG_TITLE, message)
        self.reject()

    def reject(self) -> None:
        if self._worker.isRunning():
            self._worker.requestInterruption()
        super().reject()


def prompt_and_prepare_update(parent: QWidget | None, info: UpdateInfo) -> Path | None:
    """Demande confirmation, prépare la MAJ, retourne le script d'apply ou None."""
    if not updates_allowed():
        QMessageBox.information(
            parent,
            UPDATE_DIALOG_TITLE,
            "Les mises à jour automatiques ne s'appliquent qu'à la version installée (.exe).\n"
            "Pour tester en développement : SLOTKEEPER_ALLOW_UPDATE_IN_DEV=1",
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
        "Quand elle sera prête, SlotKeeper se fermera brièvement puis se rouvrira à jour.",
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


def defer_prepared_update(info: UpdateInfo, script: Path) -> None:
    """Enregistre une MAJ à appliquer au prochain démarrage."""
    write_pending_update(info, script)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))
