"""Connexion SFTP Paramiko : upload/download récursif et métadonnées."""

from __future__ import annotations

import hashlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import paramiko

from core.config_manager import APP_NAME, expand_env_path


ProgressCallback = Callable[[str, int, int], None]
DEFAULT_GAME_ICON_FILE = "icon.png"


def _is_enoent(exc: BaseException) -> bool:
    """Paramiko lève souvent OSError(errno=2), pas FileNotFoundError."""
    if isinstance(exc, FileNotFoundError):
        return True
    if isinstance(exc, OSError):
        if getattr(exc, "errno", None) == 2:
            return True
        msg = str(exc).lower()
        return "no such file" in msg or "not found" in msg
    return False


def content_signature(entries: list[tuple[str, int]]) -> str:
    """Empreinte stable : chemins relatifs + tailles (détecte saves taille fixe)."""
    if not entries:
        return ""
    lines = "\n".join(f"{rel}:{size}" for rel, size in sorted(entries))
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()


def _known_hosts_path() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) / APP_NAME if appdata else Path.home() / f".{APP_NAME.lower()}"
    base.mkdir(parents=True, exist_ok=True)
    return base / "known_hosts"


class _PersistingHostKeyPolicy(paramiko.MissingHostKeyPolicy):
    """Enregistre une clé hôte inconnue dans le known_hosts de l'app (1ère connexion)."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def missing_host_key(
        self,
        client: paramiko.SSHClient,
        hostname: str,
        key: paramiko.PKey,
    ) -> None:
        client.get_host_keys().add(hostname, key.get_name(), key)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        client.save_host_keys(str(self.path))


@dataclass
class PathMetadata:
    exists: bool = False
    file_count: int = 0
    total_size: int = 0
    latest_mtime: float = 0.0
    is_file: bool = False
    path: str = ""
    content_sig: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "exists": self.exists,
            "file_count": self.file_count,
            "total_size": self.total_size,
            "latest_mtime": self.latest_mtime,
            "is_file": self.is_file,
            "path": self.path,
            "content_sig": self.content_sig,
        }


@dataclass
class SftpConnectionInfo:
    host: str
    port: int
    username: str
    private_key_path: str
    passphrase: str = ""
    remote_root: str = "/saves"


class SftpService:
    """Wrapper Paramiko pour opérations SFTP avec clés SSH."""

    def __init__(self) -> None:
        self._client: paramiko.SSHClient | None = None
        self._sftp: paramiko.SFTPClient | None = None
        self._info: SftpConnectionInfo | None = None

    @property
    def connected(self) -> bool:
        return self._sftp is not None

    @property
    def remote_root(self) -> str:
        if self._info:
            return self._info.remote_root.rstrip("/")
        return ""

    def _configure_host_keys(self, client: paramiko.SSHClient) -> None:
        # known_hosts système + fichier app (pas d'AutoAddPolicy — sécurité SSH)
        client.load_system_host_keys()
        known_hosts = _known_hosts_path()
        if known_hosts.is_file():
            client.load_host_keys(str(known_hosts))
        client.set_missing_host_key_policy(_PersistingHostKeyPolicy(known_hosts))

    def _open_transport(self, info: SftpConnectionInfo, pkey: paramiko.PKey) -> None:
        client = paramiko.SSHClient()
        self._configure_host_keys(client)
        try:
            client.connect(
                hostname=info.host,
                port=int(info.port),
                username=info.username,
                pkey=pkey,
                look_for_keys=False,
                allow_agent=False,
                timeout=20,
            )
            self._client = client
            self._sftp = client.open_sftp()
        except Exception:
            try:
                client.close()
            except Exception:
                pass
            self._client = None
            self._sftp = None
            raise

    def _normalize_remote_root(self, info: SftpConnectionInfo) -> None:
        try:
            root = (info.remote_root or "/").strip() or "/"
            if root not in ("/", "") and self._sftp is not None:
                info.remote_root = self._sftp.normalize(root)
        except Exception:  # noqa: BLE001
            pass

    def connect(self, info: SftpConnectionInfo) -> None:
        self.disconnect()
        key_path = expand_env_path(info.private_key_path)
        if not key_path or not Path(key_path).exists():
            raise FileNotFoundError(f"Clé privée introuvable : {key_path}")
        pkey = self._load_private_key(key_path, info.passphrase or None)
        self._open_transport(info, pkey)
        self._normalize_remote_root(info)
        self._info = info

    def disconnect(self) -> None:
        if self._sftp is not None:
            try:
                self._sftp.close()
            except Exception:
                pass
            self._sftp = None
        if self._client is not None:
            try:
                self._client.close()
            except Exception:
                pass
            self._client = None

    def __enter__(self) -> SftpService:
        return self

    def __exit__(self, *exc: object) -> None:
        self.disconnect()

    def connected_session(self, info: SftpConnectionInfo) -> SftpService:
        """Ouvre la connexion ; utiliser avec `with sftp.connected_session(info):`."""
        self.connect(info)
        return self

    def test_connection(self, info: SftpConnectionInfo) -> str:
        """Teste la connexion et retourne un message de succès."""
        try:
            self.connect(info)
            root = info.remote_root.rstrip("/")
            self.ensure_remote_dir(root)
            listing = self._sftp.listdir(root)  # type: ignore[union-attr]
            return f"Connexion OK — {len(listing)} entrée(s) dans {root}"
        finally:
            self.disconnect()

    @staticmethod
    def _load_private_key(path: str, passphrase: str | None) -> paramiko.PKey:
        loaders = (
            paramiko.Ed25519Key,
            paramiko.RSAKey,
            paramiko.ECDSAKey,
        )
        last_error: Exception | None = None
        for loader in loaders:
            try:
                return loader.from_private_key_file(path, password=passphrase)
            except paramiko.PasswordRequiredException:
                raise
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                continue
        raise ValueError(f"Impossible de charger la clé privée : {last_error}")

    def _require(self) -> paramiko.SFTPClient:
        if self._sftp is None:
            raise RuntimeError("Non connecté au serveur SFTP.")
        return self._sftp

    def exists(self, remote_path: str) -> bool:
        sftp = self._require()
        try:
            sftp.stat(remote_path)
            return True
        except OSError as exc:
            if _is_enoent(exc):
                return False
            raise

    def stat(self, remote_path: str) -> Any:
        """Attrs Paramiko (st_mtime, st_size, st_mode…)."""
        return self._require().stat(remote_path)

    @staticmethod
    def _join_remote(current: str, part: str, *, absolute: bool) -> str:
        if absolute:
            return f"{current}/{part}"
        return f"{current}/{part}" if current else part

    def _stat_or_mkdir(self, sftp: paramiko.SFTPClient, current: str) -> None:
        try:
            sftp.stat(current)
            return
        except OSError as exc:
            if not _is_enoent(exc):
                raise
        try:
            sftp.mkdir(current)
        except OSError as mkdir_exc:
            try:
                sftp.stat(current)
            except OSError:
                raise mkdir_exc from None

    def _mkdir_chain(self, parts: list[str], *, absolute: bool) -> None:
        sftp = self._require()
        current = ""
        for part in parts:
            current = self._join_remote(current, part, absolute=absolute)
            self._stat_or_mkdir(sftp, current)

    def ensure_remote_dir(self, remote_path: str) -> None:
        # Ne force pas un préfixe « / » : respecte remote_root relatif / normalisé
        normalized = remote_path.replace("\\", "/").rstrip("/")
        absolute = normalized.startswith("/")
        parts = [p for p in normalized.strip("/").split("/") if p]
        if not parts:
            return
        self._mkdir_chain(parts, absolute=absolute)

    def read_text(self, remote_path: str) -> str:
        sftp = self._require()
        with sftp.open(remote_path, "r") as handle:
            data = handle.read()
            if isinstance(data, bytes):
                return data.decode("utf-8")
            return str(data)

    def _swap_text_into_place(
        self,
        sftp: paramiko.SFTPClient,
        remote_path: str,
        tmp: str,
        bak: str,
    ) -> None:
        if self.exists(bak):
            self.remove_path(bak)
        if self.exists(remote_path):
            sftp.rename(remote_path, bak)
        sftp.rename(tmp, remote_path)
        if self.exists(bak):
            try:
                self.remove_path(bak)
            except OSError:
                pass

    def _recover_failed_text_write(
        self,
        sftp: paramiko.SFTPClient,
        remote_path: str,
        tmp: str,
        bak: str,
    ) -> None:
        if self.exists(remote_path):
            try:
                self.remove_path(tmp)
            except OSError:
                pass
            return
        if self.exists(bak):
            restore = bak
        elif self.exists(tmp):
            restore = tmp
        else:
            return
        try:
            sftp.rename(restore, remote_path)
        except OSError:
            pass

    def write_text(self, remote_path: str, content: str) -> None:
        """Écriture atomique : .tmp → bascule ; restaure .bak si le rename échoue."""
        sftp = self._require()
        parent = remote_path.replace("\\", "/").rsplit("/", 1)[0]
        if parent and parent != remote_path:
            self.ensure_remote_dir(parent)
        tmp = f"{remote_path}.tmp"
        bak = f"{remote_path}.bak"
        with sftp.open(tmp, "w") as handle:
            handle.write(content.encode("utf-8"))
        try:
            self._swap_text_into_place(sftp, remote_path, tmp, bak)
        except OSError:
            self._recover_failed_text_write(sftp, remote_path, tmp, bak)
            raise

    def listdir(self, remote_path: str) -> list[str]:
        sftp = self._require()
        try:
            return sftp.listdir(remote_path)
        except OSError as exc:
            if _is_enoent(exc):
                return []
            raise

    def _ignore_enoent(self, action: Callable[[], None]) -> None:
        try:
            action()
        except OSError as exc:
            if not _is_enoent(exc):
                raise

    def remove_path(self, remote_path: str) -> None:
        sftp = self._require()
        try:
            attrs = sftp.stat(remote_path)
        except OSError as exc:
            if _is_enoent(exc):
                return
            raise
        if stat.S_ISDIR(attrs.st_mode):
            for name in self.listdir(remote_path):
                self.remove_path(f"{remote_path.rstrip('/')}/{name}")
            self._ignore_enoent(lambda: sftp.rmdir(remote_path))
            return
        self._ignore_enoent(lambda: sftp.remove(remote_path))

    def rename(self, src: str, dst: str) -> None:
        sftp = self._require()
        if not self.exists(src):
            raise FileNotFoundError(f"Rename source introuvable : {src}")
        parent = dst.rsplit("/", 1)[0]
        self.ensure_remote_dir(parent)
        if self.exists(dst):
            self.remove_path(dst)
        sftp.rename(src, dst)

    def list_file_entries(self, remote_path: str) -> list[tuple[str, int]]:
        """Liste (chemin relatif posix, taille) sous remote_path."""
        entries, _mtime = self._walk_remote_files(remote_path)
        return entries

    def _walk_remote_files(self, remote_path: str) -> tuple[list[tuple[str, int]], float]:
        """Un seul parcours : (chemin, taille) + latest mtime."""
        if not self.exists(remote_path):
            return [], 0.0
        sftp = self._require()
        attrs = sftp.stat(remote_path)
        if not stat.S_ISDIR(attrs.st_mode):
            name = remote_path.rsplit("/", 1)[-1]
            return [(name, int(attrs.st_size or 0))], float(attrs.st_mtime or 0)
        return self._walk_remote_dir(sftp, remote_path)

    @staticmethod
    def _walk_dir_entry(
        sftp: paramiko.SFTPClient,
        path: str,
        prefix: str,
        stack: list[tuple[str, str]],
        entries: list[tuple[str, int]],
    ) -> float:
        latest = 0.0
        for entry in sftp.listdir_attr(path):
            child = f"{path.rstrip('/')}/{entry.filename}"
            rel = f"{prefix}/{entry.filename}" if prefix else entry.filename
            if stat.S_ISDIR(entry.st_mode):
                stack.append((child, rel))
                continue
            entries.append((rel, int(entry.st_size or 0)))
            mtime = float(entry.st_mtime or 0)
            if mtime > latest:
                latest = mtime
        return latest

    def _walk_remote_dir(
        self, sftp: paramiko.SFTPClient, remote_path: str
    ) -> tuple[list[tuple[str, int]], float]:
        entries: list[tuple[str, int]] = []
        latest = 0.0
        stack: list[tuple[str, str]] = [(remote_path, "")]
        while stack:
            path, prefix = stack.pop()
            latest = max(
                latest, self._walk_dir_entry(sftp, path, prefix, stack, entries)
            )
        return entries, latest

    def collect_metadata(self, remote_path: str) -> PathMetadata:
        meta = PathMetadata(path=remote_path)
        if not self.exists(remote_path):
            return meta

        sftp = self._require()
        attrs = sftp.stat(remote_path)
        meta.exists = True
        meta.is_file = not stat.S_ISDIR(attrs.st_mode)

        if meta.is_file:
            meta.file_count = 1
            meta.total_size = int(attrs.st_size or 0)
            meta.latest_mtime = float(attrs.st_mtime or 0)
            name = remote_path.rsplit("/", 1)[-1]
            meta.content_sig = content_signature([(name, meta.total_size)])
            return meta

        file_entries, latest = self._walk_remote_files(remote_path)
        meta.file_count = len(file_entries)
        meta.total_size = sum(size for _, size in file_entries)
        meta.latest_mtime = latest
        meta.content_sig = content_signature(file_entries)
        return meta

    def upload_path(
        self,
        local_path: str,
        remote_path: str,
        progress: ProgressCallback | None = None,
    ) -> None:
        local = Path(local_path)
        if not local.exists():
            raise FileNotFoundError(f"Chemin local introuvable : {local_path}")

        if local.is_file():
            parent = remote_path.rsplit("/", 1)[0]
            self.ensure_remote_dir(parent)
            self._upload_file(str(local), remote_path, progress)
            return

        self._upload_directory_contents(local, remote_path, progress)

    def _upload_directory_contents(
        self,
        local: Path,
        remote_path: str,
        progress: ProgressCallback | None,
    ) -> None:
        self.ensure_remote_dir(remote_path)
        files = [p for p in local.rglob("*") if p.is_file()]
        total = len(files)
        for index, file_path in enumerate(files, start=1):
            rel = file_path.relative_to(local).as_posix()
            dest = f"{remote_path.rstrip('/')}/{rel}"
            self.ensure_remote_dir(dest.rsplit("/", 1)[0])
            self._upload_file(str(file_path), dest, None)
            if progress:
                progress(rel, index, total)

    def _upload_file(
        self,
        local_file: str,
        remote_file: str,
        progress: ProgressCallback | None,
    ) -> None:
        sftp = self._require()

        def _cb(transferred: int, total: int) -> None:
            if progress:
                progress(Path(local_file).name, transferred, total)

        sftp.put(local_file, remote_file, callback=_cb if progress else None)
        try:
            mtime = os.path.getmtime(local_file)
            sftp.utime(remote_file, (mtime, mtime))
        except Exception:
            pass

    def download_path(
        self,
        remote_path: str,
        local_path: str,
        progress: ProgressCallback | None = None,
    ) -> None:
        if not self.exists(remote_path):
            raise FileNotFoundError(f"Chemin distant introuvable : {remote_path}")

        sftp = self._require()
        attrs = sftp.stat(remote_path)
        local = Path(local_path)

        if not stat.S_ISDIR(attrs.st_mode):
            local.parent.mkdir(parents=True, exist_ok=True)
            sftp.get(remote_path, str(local))
            self._apply_remote_mtime(local, attrs.st_mtime)
            return

        local.mkdir(parents=True, exist_ok=True)
        files = self._collect_remote_files(sftp, remote_path, local)
        total = len(files)
        for index, (rfile, lfile, mtime) in enumerate(files, start=1):
            lfile.parent.mkdir(parents=True, exist_ok=True)
            sftp.get(rfile, str(lfile))
            self._apply_remote_mtime(lfile, mtime)
            if progress:
                progress(lfile.name, index, total)

    @staticmethod
    def _collect_remote_files(
        sftp: paramiko.SFTPClient,
        remote_path: str,
        local: Path,
    ) -> list[tuple[str, Path, float | None]]:
        files: list[tuple[str, Path, float | None]] = []
        stack: list[tuple[str, Path]] = [(remote_path, local)]
        while stack:
            rpath, lpath = stack.pop()
            for entry in sftp.listdir_attr(rpath):
                child_r = f"{rpath.rstrip('/')}/{entry.filename}"
                child_l = lpath / entry.filename
                if stat.S_ISDIR(entry.st_mode):
                    child_l.mkdir(parents=True, exist_ok=True)
                    stack.append((child_r, child_l))
                    continue
                mtime = float(entry.st_mtime) if entry.st_mtime else None
                files.append((child_r, child_l, mtime))
        return files

    @staticmethod
    def _apply_remote_mtime(local: Path, mtime: float | None) -> None:
        """Recopie le mtime distant pour que compare() ne voie pas un faux écart après download."""
        if not mtime:
            return
        try:
            os.utime(local, (mtime, mtime))
        except OSError:
            pass

    def user_root(self, username: str) -> str:
        return f"{self.remote_root}/users/{username}"

    def catalog_path(self, username: str) -> str:
        return f"{self.user_root(username)}/games_catalog.json"

    def games_root(self, username: str) -> str:
        return f"{self.user_root(username)}/games"

    def game_dir_path(self, username: str, game_id: str) -> str:
        """Résout le dossier jeu (correspondance exacte, sinon insensible à la casse)."""
        games = self.games_root(username)
        exact = f"{games}/{game_id}"
        if not self.connected:
            return exact
        try:
            if self.exists(exact):
                return exact
            if self.exists(games):
                target = game_id.lower()
                for name in self.listdir(games):
                    if name.lower() == target:
                        return f"{games.rstrip('/')}/{name}"
        except Exception:  # noqa: BLE001
            return exact
        return exact

    def game_data_path(self, username: str, game_id: str) -> str:
        return f"{self.game_dir_path(username, game_id)}/data"

    def game_archive_path(self, username: str, game_id: str) -> str:
        return f"{self.game_dir_path(username, game_id)}/archive"

    def game_icon_path(
        self,
        username: str,
        game_id: str,
        icon_file: str = DEFAULT_GAME_ICON_FILE,
    ) -> str:
        name = (
            Path(str(icon_file or DEFAULT_GAME_ICON_FILE).strip()).name
            or DEFAULT_GAME_ICON_FILE
        )
        return f"{self.game_dir_path(username, game_id).rstrip('/')}/{name}"
