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

        local = comparison.get("local", {})
        cloud = comparison.get("cloud", {})

        root = QVBoxLayout(self)
        root.setSpacing(14)

        title = QLabel(f"Différence détectée pour « {game_name} »")
        title.setObjectName("titleLabel")
        root.addWidget(title)

        hint = QLabel(
            "Choisissez explicitement quelle version conserver. "
            "Aucune sauvegarde ne sera écrasée sans votre action."
        )
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        root.addWidget(hint)

        panels = QHBoxLayout()
        panels.setSpacing(12)
        panels.addWidget(
            self._build_panel(
                "Local",
                exists=bool(local.get("exists")),
                mtime=comparison.get("local_mtime_label")
                or format_mtime(float(local.get("latest_mtime") or 0)),
                size=comparison.get("local_size_label")
                or format_size(int(local.get("total_size") or 0)),
                files=int(local.get("file_count") or 0),
            )
        )
        panels.addWidget(
            self._build_panel(
                "Cloud",
                exists=bool(cloud.get("exists")),
                mtime=comparison.get("cloud_mtime_label")
                or format_mtime(float(cloud.get("latest_mtime") or 0)),
                size=comparison.get("cloud_size_label")
                or format_size(int(cloud.get("total_size") or 0)),
                files=int(cloud.get("file_count") or 0),
            )
        )
        root.addLayout(panels)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)

        local_exists = bool(local.get("exists"))
        cloud_exists = bool(cloud.get("exists"))

        keep_local = QPushButton("Garder Local\n(Écraser le Cloud)")
        keep_local.setObjectName("successButton")
        keep_local.setEnabled(local_exists)
        keep_local.clicked.connect(self._choose_local)
        buttons.addWidget(keep_local)

        take_cloud = QPushButton("Prendre Cloud\n(Écraser le Local)")
        take_cloud.setObjectName("primaryButton")
        take_cloud.setEnabled(cloud_exists)
        take_cloud.clicked.connect(self._choose_cloud)
        buttons.addWidget(take_cloud)

        ignore = QPushButton("Ignorer\npour l'instant")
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
        layout.addWidget(head)

        if not exists:
            empty = QLabel("Aucune sauvegarde")
            empty.setObjectName("mutedLabel")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(empty)
            return frame

        layout.addWidget(QLabel(f"Date : {mtime}"))
        layout.addWidget(QLabel(f"Taille : {size}"))
        layout.addWidget(QLabel(f"Fichiers : {files}"))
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
