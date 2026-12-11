"""Assistant de récupération d'un jeu Cloud sur un second PC."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from core.catalog_service import CatalogService
from core.config_manager import expand_env_path
from ui.i18n import tr
from ui.switch import SwitchRow


class LinkCloudDialog(QDialog):
    def __init__(self, game_id: str, game_info: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.game_id = game_id
        self.game_info = game_info
        self.setWindowTitle(f"Configurer — {game_info.get('name', game_id)}")
        self.setMinimumWidth(560)

        template = game_info.get("save_template_path", "")
        self.resolution = CatalogService.resolve_save_candidates(template)
        self.is_single_file = bool(game_info.get("is_single_file", False))

        root = QVBoxLayout(self)
        root.setSpacing(12)

        title = QLabel(game_info.get("name", game_id))
        title.setObjectName("titleLabel")
        root.addWidget(title)

        info = QLabel(
            f"Exécutable attendu : {game_info.get('exe_name', '—')}\n"
            f"Template save : {template}"
        )
        info.setObjectName("mutedLabel")
        info.setWordWrap(True)
        root.addWidget(info)

        form = QFormLayout()
        form.setSpacing(10)

        exe_row = QHBoxLayout()
        self.exe_edit = QLineEdit()
        self.exe_edit.setPlaceholderText(f"Chemin local vers {game_info.get('exe_name', '*.exe')}")
        browse_exe = QPushButton("Parcourir…")
        browse_exe.clicked.connect(self._browse_exe)
        exe_row.addWidget(self.exe_edit, 1)
        exe_row.addWidget(browse_exe)
        form.addRow("Exécutable local", exe_row)

        self.path_combo = QComboBox()
        self.path_combo.setEditable(True)
        candidates = self.resolution.get("candidates") or [self.resolution.get("suggested", "")]
        for candidate in candidates:
            self.path_combo.addItem(candidate)
        if self.resolution.get("suggested"):
            self.path_combo.setCurrentText(self.resolution["suggested"])

        path_row = QHBoxLayout()
        path_row.addWidget(self.path_combo, 1)
        browse_save = QPushButton("Parcourir…")
        browse_save.clicked.connect(self._browse_save)
        path_row.addWidget(browse_save)
        form.addRow("Chemin de save", path_row)

        root.addLayout(form)

        status_parts: list[str] = []
        if self.resolution.get("exists") and Path(self.resolution["suggested"]).exists():
            status_parts.append("Chemin résolu automatiquement.")
        elif self.resolution.get("candidates"):
            status_parts.append(
                "Plusieurs profils de sauvegarde détectés — choisissez le bon dans la liste."
            )
        else:
            status_parts.append(
                "Le dossier n'existe pas encore (jeu jamais lancé). "
                "Vous pouvez créer l'arborescence et y télécharger la save Cloud."
            )

        self.status_label = QLabel(" ".join(status_parts))
        self.status_label.setObjectName("mutedLabel")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        self.create_path_check = SwitchRow(tr("link.create_path"))
        self.create_path_check.setChecked(not Path(expand_env_path(self.path_combo.currentText())).exists())
        root.addWidget(self.create_path_check)

        self.download_check = SwitchRow(tr("link.download_now"))
        has_cloud_save = bool(game_info.get("has_cloud_save", True))
        self.download_check.setChecked(has_cloud_save)
        if not has_cloud_save:
            self.download_check.setEnabled(False)
            self.status_label.setText(
                self.status_label.text()
                + "\nAucune sauvegarde Cloud trouvée pour ce jeu "
                "(le catalogue existe, mais la save n'a pas encore été uploadée). "
                "Liez le jeu maintenant, puis synchronisez depuis le premier PC."
            )
        root.addWidget(self.download_check)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _browse_exe(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Sélectionner l'exécutable local",
            "",
            "Exécutables (*.exe);;Tous les fichiers (*.*)",
        )
        if path:
            self.exe_edit.setText(path)

    def _browse_save(self) -> None:
        if self.is_single_file:
            path, _ = QFileDialog.getOpenFileName(
                self, "Fichier de sauvegarde", "", "Tous les fichiers (*.*)"
            )
        else:
            path = QFileDialog.getExistingDirectory(self, "Dossier de sauvegarde")
        if path:
            self.path_combo.setCurrentText(path)

    def _validate(self) -> None:
        exe_path = self.exe_edit.text().strip()
        save_path = self.path_combo.currentText().strip()

        if not exe_path or not Path(expand_env_path(exe_path)).exists():
            QMessageBox.warning(self, "Validation", "Sélectionnez un exécutable .exe valide.")
            return
        if not save_path:
            QMessageBox.warning(self, "Validation", "Indiquez un chemin de sauvegarde.")
            return

        expanded = Path(expand_env_path(save_path))
        if not expanded.exists() and not self.create_path_check.isChecked():
            QMessageBox.warning(
                self,
                "Validation",
                "Le chemin n'existe pas. Cochez « Créer l'arborescence » ou choisissez un autre chemin.",
            )
            return
        self.accept()

    def result_data(self) -> dict:
        return {
            "game_id": self.game_id,
            "exe_path": self.exe_edit.text().strip(),
            "local_save_path": self.path_combo.currentText().strip(),
            "download_now": self.download_check.isChecked(),
            "create_path": self.create_path_check.isChecked(),
            "is_single_file": self.is_single_file,
        }
