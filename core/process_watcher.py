"""Surveillance des processus .exe via psutil (QThread)."""

from __future__ import annotations

import threading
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
        self._stop_event = threading.Event()
        self._games_lock = threading.Lock()
        self._games: dict[str, dict[str, str]] = {}
        self._states: dict[str, GameProcessState] = {}
        self._lock_games: set[str] = set()

    def set_games(self, games: dict[str, dict[str, str]]) -> None:
        with self._games_lock:
            self._games = dict(games)
            for game_id in games:
                self._states.setdefault(game_id, GameProcessState.IDLE)
            obsolete = [gid for gid in self._states if gid not in games]
            for gid in obsolete:
                self._states.pop(gid, None)
                self._lock_games.discard(gid)

    def is_game_running(self, game_id: str) -> bool:
        with self._games_lock:
            return self._states.get(game_id) == GameProcessState.RUNNING

    def locked_games(self) -> set[str]:
        with self._games_lock:
            return set(self._lock_games)

    def stop(self) -> None:
        self._running = False
        self._stop_event.set()

    def run(self) -> None:
        self._running = True
        self._stop_event.clear()
        while self._running and not self._stop_event.is_set():
            try:
                self._scan_once()
            except (psutil.Error, OSError, RuntimeError):
                pass
            self._stop_event.wait(self.poll_interval)

    @staticmethod
    def _running_process_index() -> tuple[set[str], set[str]]:
        names: set[str] = set()
        paths: set[str] = set()
        for proc in psutil.process_iter(["pid", "name", "exe"]):
            try:
                info = proc.info
                name = (info.get("name") or "").lower()
                exe = info.get("exe") or ""
                if name:
                    names.add(name)
                if exe:
                    paths.add(str(Path(exe)).lower())
            except psutil.Error:
                continue
        return names, paths

    @staticmethod
    def _is_game_process_running(
        meta: dict[str, str],
        running_names: set[str],
        running_paths: set[str],
    ) -> bool:
        exe_path = (meta.get("exe_path") or "").strip()
        exe_name = (meta.get("exe_name") or "").strip()
        if not exe_name and exe_path:
            exe_name = Path(exe_path).name
        if exe_path:
            return str(Path(exe_path)).lower() in running_paths
        if exe_name:
            return exe_name.lower() in running_names
        return False

    def _mark_running(self, game_id: str) -> None:
        self._states[game_id] = GameProcessState.RUNNING
        self._lock_games.add(game_id)
        self.status_changed.emit(game_id, GameProcessState.RUNNING.value)
        self.game_started.emit(game_id)

    def _mark_closed(self, game_id: str) -> None:
        self._states[game_id] = GameProcessState.CLOSED
        self.status_changed.emit(game_id, GameProcessState.CLOSED.value)
        if self._stop_event.wait(self.close_grace_seconds):
            return
        self._lock_games.discard(game_id)
        self.game_closed.emit(game_id)
        self._states[game_id] = GameProcessState.IDLE
        self.status_changed.emit(game_id, GameProcessState.IDLE.value)

    def _apply_transition(self, game_id: str, is_running: bool) -> None:
        previous = self._states.get(game_id, GameProcessState.IDLE)
        if is_running:
            if previous != GameProcessState.RUNNING:
                self._mark_running(game_id)
            return
        if previous == GameProcessState.RUNNING:
            self._mark_closed(game_id)
        elif previous != GameProcessState.IDLE:
            self._states[game_id] = GameProcessState.IDLE
            self.status_changed.emit(game_id, GameProcessState.IDLE.value)

    def _scan_once(self) -> None:
        with self._games_lock:
            games_snapshot = dict(self._games)
        if not games_snapshot:
            return
        running_names, running_paths = self._running_process_index()
        for game_id, meta in games_snapshot.items():
            is_running = self._is_game_process_running(meta, running_names, running_paths)
            with self._games_lock:
                self._apply_transition(game_id, is_running)
