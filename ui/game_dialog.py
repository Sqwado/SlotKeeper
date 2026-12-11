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
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from core.config_manager import (
    ConfigManager,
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
        save_mirrors: list[str] | None = None,
        edit_mode: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Modifier le jeu" if edit_mode else "Ajouter un jeu")
        self.setMinimumWidth(560)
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
        self.save_edit.setPlaceholderText("Dossier ou fichier de sauvegarde (principal)")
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

        mirrors_label = QLabel(
            "Autres launchers / dossiers avec la même save — "
            "synchronisés entre eux et avec le Cloud"
        )
        mirrors_label.setObjectName("mutedLabel")
        mirrors_label.setWordWrap(True)
        root.addWidget(mirrors_label)

        self.mirrors_list = QListWidget()
        self.mirrors_list.setMinimumHeight(72)
        for path in save_mirrors or []:
            self.mirrors_list.addItem(path)
        root.addWidget(self.mirrors_list)

        mirrors_btns = QHBoxLayout()
        add_dir = QPushButton("Ajouter dossier…")
        add_dir.clicked.connect(self._add_mirror_dir)
        add_file = QPushButton("Ajouter fichier…")
        add_file.clicked.connect(self._add_mirror_file)
        remove_mirror = QPushButton("Retirer")
        remove_mirror.clicked.connect(self._remove_mirror)
        mirrors_btns.addWidget(add_dir)
        mirrors_btns.addWidget(add_file)
        mirrors_btns.addWidget(remove_mirror)
        mirrors_btns.addStretch(1)
        root.addLayout(mirrors_btns)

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

    def _mirror_paths(self) -> list[str]:
        return [
            self.mirrors_list.item(i).text().strip()
            for i in range(self.mirrors_list.count())
            if self.mirrors_list.item(i).text().strip()
        ]

    def _add_mirror_path(self, path: str) -> None:
        primary = self.save_edit.text().strip()
        mirrors = ConfigManager.normalize_save_mirrors(primary, self._mirror_paths() + [path])
        self.mirrors_list.clear()
        for item in mirrors:
            self.mirrors_list.addItem(item)

    def _add_mirror_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Dossier miroir de sauvegarde")
        if path:
            self._add_mirror_path(path)

    def _add_mirror_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Fichier miroir de sauvegarde", "", "Tous les fichiers (*.*)"
        )
        if path:
            self._add_mirror_path(path)

    def _remove_mirror(self) -> None:
        row = self.mirrors_list.currentRow()
        if row >= 0:
            self.mirrors_list.takeItem(row)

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
        for mirror in self._mirror_paths():
            if not Path(expand_env_path(mirror)).exists():
                QMessageBox.warning(
                    self,
                    "Validation",
                    f"Miroir introuvable :\n{mirror}",
                )
                return
        self.accept()

    def result_data(
        self,
        existing_ids: set[str] | list[str] | None = None,
        *,
        game_id: str | None = None,
    ) -> dict:
        name = self.name_edit.text().strip()
        exe_path = self.exe_edit.text().strip()
        save_path = self.save_edit.text().strip()
        resolved_id = (game_id or "").strip() or unique_game_id(name, existing_ids or [])
        return {
            "name": name,
            "game_id": resolved_id,
            "exe_path": exe_path,
            "local_save_path": save_path,
            "local_save_mirrors": ConfigManager.normalize_save_mirrors(
                save_path, self._mirror_paths()
            ),
            "upload_now": self.upload_check.isChecked(),
        }
