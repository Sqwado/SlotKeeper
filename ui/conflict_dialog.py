"""Modale de résolution manuelle Local vs Cloud."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from core.sync_engine import SyncDecision, format_mtime, format_size


def _side_summary(comparison: dict[str, Any], side: str) -> dict[str, Any]:
    data = comparison.get(side, {})
    mtime_key = f"{side}_mtime_label"
    size_key = f"{side}_size_label"
    return {
        "exists": bool(data.get("exists")),
        "mtime": comparison.get(mtime_key)
        or format_mtime(float(data.get("latest_mtime") or 0)),
        "size": comparison.get(size_key)
        or format_size(int(data.get("total_size") or 0)),
        "files": int(data.get("file_count") or 0),
    }


class ConflictDialog(QDialog):
    """Exige un choix explicite avant tout écrasement."""

    def __init__(
        self,
        game_name: str,
        comparison: dict[str, Any],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Conflit — {game_name}")
        self.setMinimumWidth(560)
        self.decision = SyncDecision.IGNORE

        local = _side_summary(comparison, "local")
        cloud = _side_summary(comparison, "cloud")

        root = QVBoxLayout(self)
        root.setSpacing(14)
        self._add_header(root, game_name)
        self._add_panels(root, local, cloud)
        self._add_actions(root, local["exists"], cloud["exists"])

    def _add_header(self, root: QVBoxLayout, game_name: str) -> None:
        title = QLabel(f"Différence détectée pour « {game_name} »")
        title.setObjectName("titleLabel")
        title.setAccessibleName(title.text())
        root.addWidget(title)

        hint = QLabel(
            "Choisissez explicitement quelle version conserver. "
            "Aucune sauvegarde ne sera écrasée sans votre action."
        )
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        hint.setAccessibleName(hint.text())
        root.addWidget(hint)

    def _add_panels(
        self,
        root: QVBoxLayout,
        local: dict[str, Any],
        cloud: dict[str, Any],
    ) -> None:
        panels = QHBoxLayout()
        panels.setSpacing(12)
        panels.addWidget(self._build_panel("Local", **local))
        panels.addWidget(self._build_panel("Cloud", **cloud))
        root.addLayout(panels)

    def _add_actions(
        self,
        root: QVBoxLayout,
        local_exists: bool,
        cloud_exists: bool,
    ) -> None:
        buttons = QHBoxLayout()
        buttons.setSpacing(8)

        keep_local = QPushButton("Garder Local\n(Écraser le Cloud)")
        keep_local.setObjectName("successButton")
        keep_local.setAccessibleName("Garder Local")
        keep_local.setEnabled(local_exists)
        keep_local.clicked.connect(self._choose_local)
        buttons.addWidget(keep_local)

        take_cloud = QPushButton("Prendre Cloud\n(Écraser le Local)")
        take_cloud.setObjectName("primaryButton")
        take_cloud.setAccessibleName("Prendre Cloud")
        take_cloud.setEnabled(cloud_exists)
        take_cloud.clicked.connect(self._choose_cloud)
        buttons.addWidget(take_cloud)

        ignore = QPushButton("Ignorer\npour l'instant")
        ignore.setAccessibleName("Ignorer")
        ignore.clicked.connect(self._choose_ignore)
        buttons.addWidget(ignore)

        root.addLayout(buttons)

    def _build_panel(
        self,
        title: str,
        exists: bool,
        mtime: str,
        size: str,
        files: int,
    ) -> QFrame:
        frame = QFrame()
        frame.setObjectName("metaPanel")
        frame.setFrameShape(QFrame.Shape.NoFrame)
        frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)

        head = QLabel(title)
        head.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.setStyleSheet("font-size: 15px; font-weight: 600;")
        head.setAccessibleName(title)
        layout.addWidget(head)

        if not exists:
            empty = QLabel("Aucune sauvegarde")
            empty.setObjectName("mutedLabel")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setAccessibleName("Aucune sauvegarde")
            layout.addWidget(empty)
        else:
            for text in (f"Date : {mtime}", f"Taille : {size}", f"Fichiers : {files}"):
                label = QLabel(text)
                label.setAccessibleName(text)
                layout.addWidget(label)
        return frame

    def _choose_local(self) -> None:
        self.decision = SyncDecision.KEEP_LOCAL
        self.accept()

    def _choose_cloud(self) -> None:
        self.decision = SyncDecision.TAKE_CLOUD
        self.accept()

    def _choose_ignore(self) -> None:
        self.decision = SyncDecision.IGNORE
        self.reject()
