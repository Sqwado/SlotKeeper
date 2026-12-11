"""Historique des archives Cloud + restauration locale."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from ui.i18n import tr


class ArchivesDialog(QDialog):
    def __init__(
        self,
        game_name: str,
        archives: list[dict[str, Any]],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("archives.title", name=game_name))
        self.resize(520, 360)
        self.selected_name: str | None = None

        root = QVBoxLayout(self)
        hint = QLabel(tr("archives.hint"))
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.list = QListWidget()
        for item in archives:
            name = str(item.get("name") or "")
            label = (
                f"{name}  —  {item.get('mtime_label') or '—'}  ·  "
                f"{item.get('size_label') or '—'}  ·  "
                f"{item.get('file_count') or 0} fichiers"
            )
            row = QListWidgetItem(label)
            row.setData(Qt.ItemDataRole.UserRole, name)
            self.list.addItem(row)
        if not archives:
            empty = QListWidgetItem(tr("archives.empty"))
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(empty)
        root.addWidget(self.list, 1)

        row = QHBoxLayout()
        self.restore_btn = QPushButton(tr("archives.restore"))
        self.restore_btn.setObjectName("primaryButton")
        self.restore_btn.setEnabled(bool(archives))
        self.restore_btn.clicked.connect(self._accept_restore)
        row.addWidget(self.restore_btn)
        row.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        close = buttons.button(QDialogButtonBox.StandardButton.Close)
        if close:
            close.clicked.connect(self.reject)
        row.addWidget(buttons)
        root.addLayout(row)

    def _accept_restore(self) -> None:
        item = self.list.currentItem()
        if item is None:
            QMessageBox.information(self, tr("archives.title_short"), tr("archives.pick"))
            return
        name = item.data(Qt.ItemDataRole.UserRole)
        if not name:
            return
        answer = QMessageBox.question(
            self,
            tr("archives.title_short"),
            tr("archives.confirm", name=str(name)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.selected_name = str(name)
        self.accept()
