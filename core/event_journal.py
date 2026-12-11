"""Journal d'événements / erreurs in-app (fichier local AppData)."""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from core.config_manager import get_app_data_dir

_LOCK = threading.Lock()
_MAX_ENTRIES = 200
_JOURNAL_NAME = "event_journal.jsonl"


def journal_path() -> Path:
    path = get_app_data_dir() / _JOURNAL_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def append_event(
    kind: str,
    message: str,
    *,
    game_id: str = "",
    level: str = "info",
) -> None:
    entry = {
        "ts": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "level": level,
        "kind": kind,
        "game_id": game_id,
        "message": str(message or "").strip(),
    }
    line = json.dumps(entry, ensure_ascii=False)
    with _LOCK:
        path = journal_path()
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        _trim_file(path)


def _trim_file(path: Path) -> None:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    if len(lines) <= _MAX_ENTRIES:
        return
    path.write_text("\n".join(lines[-_MAX_ENTRIES:]) + "\n", encoding="utf-8")


def read_events(*, limit: int = 100) -> list[dict[str, Any]]:
    path = journal_path()
    if not path.is_file():
        return []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    events: list[dict[str, Any]] = []
    for raw in lines[-limit:]:
        raw = raw.strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            events.append(data)
    events.reverse()
    return events


def clear_events() -> None:
    with _LOCK:
        path = journal_path()
        try:
            path.write_text("", encoding="utf-8")
        except OSError:
            pass
