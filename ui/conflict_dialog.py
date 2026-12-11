"""Modale de résolution manuelle Local vs Cloud (+ variantes locales)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.sync_engine import SyncDecision, format_mtime, format_size, locals_diverge

_NO_SAVE_LABEL = "Aucune sauvegarde"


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
        self.setMinimumWidth(600)
        self.decision = SyncDecision.IGNORE
        self.selected_local_path: str | None = None

        local = _side_summary(comparison, "local")
        cloud = _side_summary(comparison, "cloud")
        variants = list(comparison.get("local_variants") or [])
        self._divergent = locals_diverge(variants)

        root = QVBoxLayout(self)
        root.setSpacing(14)
        self._add_header(root, game_name)
        if self._divergent:
            self._add_local_variant_picker(root, variants)
            root.addWidget(self._build_panel("Cloud", **cloud))
        else:
            self._add_panels(root, local, cloud)
            # Une seule variante utile → pré-sélection
            existing = [v for v in variants if v.get("exists")]
            if len(existing) == 1:
                self.selected_local_path = str(existing[0].get("path") or "") or None
            elif local["exists"]:
                path = str((comparison.get("local") or {}).get("path") or "")
                self.selected_local_path = path or None
        self._add_actions(root, local["exists"] or self._divergent, cloud["exists"])

    def _add_header(self, root: QVBoxLayout, game_name: str) -> None:
        title = QLabel(f"Différence détectée pour « {game_name} »")
        title.setObjectName("titleLabel")
        title.setAccessibleName(title.text())
        root.addWidget(title)

        if self._divergent:
            hint = QLabel(
                "Plusieurs copies locales diffèrent entre elles. "
                "Choisissez quelle version locale conserver, ou prenez le Cloud. "
                "Les autres dossiers locaux seront alignés ensuite."
            )
        else:
            hint = QLabel(
                "Choisissez explicitement quelle version conserver. "
                "Aucune sauvegarde ne sera écrasée sans votre action."
            )
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        hint.setAccessibleName(hint.text())
        root.addWidget(hint)

    @staticmethod
    def _newest_variant_index(variants: list[dict[str, Any]]) -> int:
        best_idx = -1
        best_mtime = -1.0
        for i, variant in enumerate(variants):
            if not variant.get("exists"):
                continue
            mtime = float(variant.get("latest_mtime") or 0)
            if mtime >= best_mtime:
                best_mtime = mtime
                best_idx = i
        return best_idx

    @staticmethod
    def _variant_meta_text(variant: dict[str, Any]) -> str:
        if not variant.get("exists"):
            return _NO_SAVE_LABEL
        return (
            f"Date : {variant.get('mtime_label') or '—'}  ·  "
            f"Taille : {variant.get('size_label') or '—'}  ·  "
            f"Fichiers : {variant.get('file_count') or 0}"
        )

    def _add_variant_row(
        self,
        layout: QVBoxLayout,
        index: int,
        variant: dict[str, Any],
        *,
        select: bool,
    ) -> None:
        path = str(variant.get("path") or "")
        if not path:
            return
        frame = QFrame(self)
        frame.setObjectName("metaPanel")
        frame.setFrameShape(QFrame.Shape.NoFrame)
        frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QVBoxLayout(frame)
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(4)

        radio = QRadioButton(path, frame)
        radio.setEnabled(bool(variant.get("exists")))
        self._local_group.addButton(radio, index)
        row.addWidget(radio)

        meta = QLabel(self._variant_meta_text(variant), frame)
        meta.setObjectName("mutedLabel")
        meta.setWordWrap(True)
        row.addWidget(meta)
        layout.addWidget(frame)

        if select:
            radio.setChecked(True)
            self.selected_local_path = path

    def _add_local_variant_picker(
        self,
        root: QVBoxLayout,
        variants: list[dict[str, Any]],
    ) -> None:
        label = QLabel("Versions locales", self)
        label.setStyleSheet("font-size: 14px; font-weight: 600;")
        root.addWidget(label)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setMaximumHeight(220)
        container = QWidget(scroll)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self._local_group = QButtonGroup(self)
        best_idx = self._newest_variant_index(variants)
        for i, variant in enumerate(variants):
            self._add_variant_row(layout, i, variant, select=(i == best_idx))

        layout.addStretch(1)
        scroll.setWidget(container)
        root.addWidget(scroll)
        self._local_group.idClicked.connect(self._on_local_picked)
        self._variants = variants

    def _on_local_picked(self, button_id: int) -> None:
        if 0 <= button_id < len(self._variants):
            self.selected_local_path = str(self._variants[button_id].get("path") or "") or None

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

        keep_local = QPushButton(
            "Garder la version locale\n(Écraser le Cloud + aligner)"
            if self._divergent
            else "Garder Local\n(Écraser le Cloud)"
        )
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
        frame = QFrame(self)
        frame.setObjectName("metaPanel")
        frame.setFrameShape(QFrame.Shape.NoFrame)
        frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)

        head = QLabel(title, frame)
        head.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.setStyleSheet("font-size: 15px; font-weight: 600;")
        head.setAccessibleName(title)
        layout.addWidget(head)

        if not exists:
            empty = QLabel(_NO_SAVE_LABEL, frame)
            empty.setObjectName("mutedLabel")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setAccessibleName(_NO_SAVE_LABEL)
            layout.addWidget(empty)
        else:
            for text in (f"Date : {mtime}", f"Taille : {size}", f"Fichiers : {files}"):
                label = QLabel(text, frame)
                label.setAccessibleName(text)
                layout.addWidget(label)
        return frame

    def _choose_local(self) -> None:
        if self._divergent and not self.selected_local_path:
            checked = self._local_group.checkedButton()
            if checked is not None:
                self.selected_local_path = checked.text().strip() or None
        self.decision = SyncDecision.KEEP_LOCAL
        self.accept()

    def _choose_cloud(self) -> None:
        self.decision = SyncDecision.TAKE_CLOUD
        self.accept()

    def _choose_ignore(self) -> None:
        self.decision = SyncDecision.IGNORE
        self.reject()
