"""Surveillance des processus .exe via psutil (QThread)."""

from __future__ import annotations

import time
from enum import Enum
from pathlib import Path

import psutil
from PySide6.QtCore import QThread, Signal


class GameProcessState(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    CLOSED = "closed"


class ProcessWatcher(QThread):
    """Scanne les processus et émet les transitions Launch / Close."""

    game_started = Signal(str)  # game_id
    game_closed = Signal(str)  # game_id
    status_changed = Signal(str, str)  # game_id, state

    def __init__(self, poll_interval: float = 2.5, close_grace_seconds: float = 2.0) -> None:
        super().__init__()
        self.poll_interval = poll_interval
        self.close_grace_seconds = close_grace_seconds
        self._running = False
        # game_id -> {"exe_path": str, "exe_name": str}
        self._games: dict[str, dict[str, str]] = {}
        self._states: dict[str, GameProcessState] = {}
        self._lock_games: set[str] = set()

    def set_games(self, games: dict[str, dict[str, str]]) -> None:
        """Met à jour la liste des jeux surveillés.

        games[game_id] = {"exe_path": "...", "exe_name": "Game.exe"}
        """
        self._games = dict(games)
        for game_id in games:
            self._states.setdefault(game_id, GameProcessState.IDLE)
        # Nettoyer les états obsolètes
        obsolete = [gid for gid in self._states if gid not in games]
        for gid in obsolete:
            self._states.pop(gid, None)
            self._lock_games.discard(gid)

    def is_game_running(self, game_id: str) -> bool:
        return self._states.get(game_id) == GameProcessState.RUNNING

    def locked_games(self) -> set[str]:
        return set(self._lock_games)

    def stop(self) -> None:
        self._running = False

    def run(self) -> None:
        self._running = True
        while self._running:
            try:
                self._scan_once()
            except Exception:
                # Ne jamais faire planter le watcher
                pass
            time.sleep(self.poll_interval)

    def _scan_once(self) -> None:
        if not self._games:
            return

        running_names: set[str] = set()
        running_paths: set[str] = set()

        for proc in psutil.process_iter(["pid", "name", "exe"]):
            try:
                info = proc.info
                name = (info.get("name") or "").lower()
                exe = info.get("exe") or ""
                if name:
                    running_names.add(name)
                if exe:
                    running_paths.add(str(Path(exe)).lower())
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

        for game_id, meta in list(self._games.items()):
            exe_path = (meta.get("exe_path") or "").strip()
            exe_name = (meta.get("exe_name") or "").strip()
            if not exe_name and exe_path:
                exe_name = Path(exe_path).name

            is_running = False
            if exe_path and str(Path(exe_path)).lower() in running_paths:
                is_running = True
            elif exe_name and exe_name.lower() in running_names:
                is_running = True

            previous = self._states.get(game_id, GameProcessState.IDLE)

            if is_running:
                if previous != GameProcessState.RUNNING:
                    self._states[game_id] = GameProcessState.RUNNING
                    self._lock_games.add(game_id)
                    self.status_changed.emit(game_id, GameProcessState.RUNNING.value)
                    self.game_started.emit(game_id)
            else:
                if previous == GameProcessState.RUNNING:
                    self._states[game_id] = GameProcessState.CLOSED
                    self.status_changed.emit(game_id, GameProcessState.CLOSED.value)
                    # Grâce pour libérer les verrous fichiers Windows
                    time.sleep(self.close_grace_seconds)
                    if not self._running:
                        return
                    self._lock_games.discard(game_id)
                    self.game_closed.emit(game_id)
                    self._states[game_id] = GameProcessState.IDLE
                    self.status_changed.emit(game_id, GameProcessState.IDLE.value)
                elif previous != GameProcessState.IDLE:
                    self._states[game_id] = GameProcessState.IDLE
                    self.status_changed.emit(game_id, GameProcessState.IDLE.value)
