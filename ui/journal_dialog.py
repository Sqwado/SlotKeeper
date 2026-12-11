"""Dialogue du journal d'événements / erreurs."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from core.event_journal import clear_events, read_events
from ui.i18n import tr


class JournalDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("journal.title"))
        self.resize(640, 420)
        root = QVBoxLayout(self)
        hint = QLabel(tr("journal.hint"))
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        root.addWidget(hint)
        self.text = QTextEdit()
        self.text.setReadOnly(True)
        root.addWidget(self.text, 1)
        row = QHBoxLayout()
        clear_btn = QPushButton(tr("journal.clear"))
        clear_btn.clicked.connect(self._clear)
        row.addWidget(clear_btn)
        row.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        close = buttons.button(QDialogButtonBox.StandardButton.Close)
        if close:
            close.clicked.connect(self.accept)
        row.addWidget(buttons)
        root.addLayout(row)
        self._reload()

    def _reload(self) -> None:
        events = read_events(limit=150)
        if not events:
            self.text.setPlainText(tr("journal.empty"))
            return
        lines: list[str] = []
        for ev in events:
            ts = ev.get("ts") or "—"
            level = str(ev.get("level") or "info").upper()
            kind = ev.get("kind") or ""
            gid = ev.get("game_id") or ""
            msg = ev.get("message") or ""
            prefix = f"[{ts}] {level} {kind}"
            if gid:
                prefix += f" ({gid})"
            lines.append(f"{prefix}\n{msg}\n")
        self.text.setPlainText("\n".join(lines))

    def _clear(self) -> None:
        clear_events()
        self._reload()
