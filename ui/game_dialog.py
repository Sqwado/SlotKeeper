"""Modale d'ajout / édition d'un jeu."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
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

from core.config_manager import (
    expand_env_path,
    normalize_to_template,
    unique_game_id,
)
from ui.i18n import tr
from ui.switch import SwitchRow


class GameDialog(QDialog):
    def __init__(
        self,
        parent=None,
        name: str = "",
        exe_path: str = "",
        save_path: str = "",
        edit_mode: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Modifier le jeu" if edit_mode else "Ajouter un jeu")
        self.setMinimumWidth(520)
        self.edit_mode = edit_mode

        root = QVBoxLayout(self)
        root.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self.name_edit = QLineEdit(name)
        self.name_edit.setPlaceholderText("Ex. Mon Jeu")
        form.addRow("Nom du jeu", self.name_edit)

        exe_row = QHBoxLayout()
        self.exe_edit = QLineEdit(exe_path)
        self.exe_edit.setPlaceholderText("Chemin vers le .exe")
        browse_exe = QPushButton("Parcourir…")
        browse_exe.clicked.connect(self._browse_exe)
        exe_row.addWidget(self.exe_edit, 1)
        exe_row.addWidget(browse_exe)
        form.addRow("Exécutable", exe_row)

        save_row = QHBoxLayout()
        self.save_edit = QLineEdit(save_path)
        self.save_edit.setPlaceholderText("Dossier ou fichier de sauvegarde")
        browse_save = QPushButton("Dossier…")
        browse_save.clicked.connect(self._browse_save_dir)
        browse_file = QPushButton("Fichier…")
        browse_file.clicked.connect(self._browse_save_file)
        save_row.addWidget(self.save_edit, 1)
        save_row.addWidget(browse_save)
        save_row.addWidget(browse_file)
        form.addRow("Sauvegarde", save_row)

        root.addLayout(form)

        self.template_preview = QLabel("")
        self.template_preview.setObjectName("mutedLabel")
        self.template_preview.setWordWrap(True)
        root.addWidget(self.template_preview)
        self.save_edit.textChanged.connect(self._update_template_preview)
        self._update_template_preview(self.save_edit.text())

        self.upload_check = SwitchRow(tr("game.upload_now"))
        self.upload_check.setChecked(True)
        self.upload_check.setVisible(not edit_mode)
        root.addWidget(self.upload_check)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _browse_exe(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Sélectionner l'exécutable",
            "",
            "Exécutables (*.exe);;Tous les fichiers (*.*)",
        )
        if path:
            self.exe_edit.setText(path)
            if not self.name_edit.text().strip():
                self.name_edit.setText(Path(path).stem)

    def _browse_save_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Sélectionner le dossier de sauvegarde")
        if path:
            self.save_edit.setText(path)

    def _browse_save_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Sélectionner le fichier de sauvegarde",
            "",
            "Tous les fichiers (*.*)",
        )
        if path:
            self.save_edit.setText(path)

    def _update_template_preview(self, text: str) -> None:
        if not text.strip():
            self.template_preview.setText("Template distant : —")
            return
        template = normalize_to_template(text.strip())
        self.template_preview.setText(f"Template distant : {template}")

    def _validate(self) -> None:
        name = self.name_edit.text().strip()
        exe_path = self.exe_edit.text().strip()
        save_path = self.save_edit.text().strip()

        if not name:
            QMessageBox.warning(self, "Validation", "Le nom du jeu est obligatoire.")
            return
        if not exe_path or not Path(expand_env_path(exe_path)).exists():
            QMessageBox.warning(self, "Validation", "L'exécutable .exe est introuvable.")
            return
        if not save_path or not Path(expand_env_path(save_path)).exists():
            QMessageBox.warning(self, "Validation", "Le chemin de sauvegarde est introuvable.")
            return
        self.accept()

    def result_data(self, existing_ids: set[str] | list[str] | None = None) -> dict:
        name = self.name_edit.text().strip()
        exe_path = self.exe_edit.text().strip()
        save_path = self.save_edit.text().strip()
        return {
            "name": name,
            "game_id": unique_game_id(name, existing_ids or []),
            "exe_path": exe_path,
            "local_save_path": save_path,
            "upload_now": self.upload_check.isChecked(),
        }
