"""Modale d'ajout / édition d'un jeu — catégories Exécutables / Sauvegardes."""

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
        extra_exes: list[str] | None = None,
        edit_mode: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Modifier le jeu" if edit_mode else "Ajouter un jeu")
        self.setMinimumWidth(580)
        self.edit_mode = edit_mode

        root = QVBoxLayout(self)
        root.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)
        self.name_edit = QLineEdit(name)
        self.name_edit.setPlaceholderText("Ex. Mon Jeu")
        form.addRow("Nom du jeu", self.name_edit)
        root.addLayout(form)

        # --- Exécutables (même jeu, plusieurs launchers) ---
        root.addWidget(self._section_title("Exécutables"))
        exe_hint = QLabel(
            "Tous les .exe du même jeu (Steam, launcher custom…). "
            "Lancer n'importe lequel déclenche la sync à la fermeture."
        )
        exe_hint.setObjectName("mutedLabel")
        exe_hint.setWordWrap(True)
        root.addWidget(exe_hint)

        self.exe_list = QListWidget()
        self.exe_list.setMinimumHeight(88)
        for path in self._initial_paths(exe_path, extra_exes):
            self.exe_list.addItem(path)
        root.addWidget(self.exe_list)

        exe_btns = QHBoxLayout()
        add_exe = QPushButton("Ajouter exe…")
        add_exe.clicked.connect(self._add_exe)
        remove_exe = QPushButton("Retirer")
        remove_exe.clicked.connect(lambda: self._remove_list_row(self.exe_list))
        exe_btns.addWidget(add_exe)
        exe_btns.addWidget(remove_exe)
        exe_btns.addStretch(1)
        root.addLayout(exe_btns)

        # --- Sauvegardes (chemins locaux synchronisés) ---
        root.addWidget(self._section_title("Sauvegardes"))
        save_hint = QLabel(
            "Dossiers ou fichiers de save pour chaque launcher — "
            "synchronisés entre eux et avec le Cloud. "
            "La première ligne est la save principale (template distant)."
        )
        save_hint.setObjectName("mutedLabel")
        save_hint.setWordWrap(True)
        root.addWidget(save_hint)

        self.save_list = QListWidget()
        self.save_list.setMinimumHeight(88)
        for path in self._initial_paths(save_path, save_mirrors):
            self.save_list.addItem(path)
        root.addWidget(self.save_list)

        save_btns = QHBoxLayout()
        add_dir = QPushButton("Ajouter dossier…")
        add_dir.clicked.connect(self._add_save_dir)
        add_file = QPushButton("Ajouter fichier…")
        add_file.clicked.connect(self._add_save_file)
        remove_save = QPushButton("Retirer")
        remove_save.clicked.connect(lambda: self._remove_list_row(self.save_list))
        save_btns.addWidget(add_dir)
        save_btns.addWidget(add_file)
        save_btns.addWidget(remove_save)
        save_btns.addStretch(1)
        root.addLayout(save_btns)

        self.template_preview = QLabel("")
        self.template_preview.setObjectName("mutedLabel")
        self.template_preview.setWordWrap(True)
        root.addWidget(self.template_preview)
        self.save_list.model().rowsInserted.connect(self._refresh_template_preview)
        self.save_list.model().rowsRemoved.connect(self._refresh_template_preview)
        self.save_list.itemChanged.connect(self._refresh_template_preview)
        self._refresh_template_preview()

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

    @staticmethod
    def _section_title(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet("font-size: 14px; font-weight: 600;")
        return label

    @staticmethod
    def _initial_paths(primary: str, extras: list[str] | None) -> list[str]:
        paths: list[str] = []
        if primary and primary.strip():
            paths.append(primary.strip())
        for raw in extras or []:
            path = str(raw or "").strip()
            if path:
                paths.append(path)
        return paths

    @staticmethod
    def _list_paths(widget: QListWidget) -> list[str]:
        return [
            widget.item(i).text().strip()
            for i in range(widget.count())
            if widget.item(i).text().strip()
        ]

    @staticmethod
    def _remove_list_row(widget: QListWidget) -> None:
        row = widget.currentRow()
        if row >= 0:
            widget.takeItem(row)

    def _add_path_to_list(
        self,
        widget: QListWidget,
        path: str,
        *,
        as_exe: bool,
    ) -> None:
        current = self._list_paths(widget)
        if not current:
            items = [path]
        else:
            primary = current[0]
            extras = current[1:] + [path]
            if as_exe:
                items = [primary, *ConfigManager.normalize_extra_exes(primary, extras)]
            else:
                items = [primary, *ConfigManager.normalize_save_mirrors(primary, extras)]
        widget.clear()
        for item in items:
            widget.addItem(item)
        if as_exe and not self.name_edit.text().strip():
            self.name_edit.setText(Path(path).stem)
        if not as_exe:
            self._refresh_template_preview()

    def _add_exe(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Sélectionner l'exécutable",
            "",
            "Exécutables (*.exe);;Tous les fichiers (*.*)",
        )
        if path:
            self._add_path_to_list(self.exe_list, path, as_exe=True)

    def _add_save_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Dossier de sauvegarde")
        if path:
            self._add_path_to_list(self.save_list, path, as_exe=False)

    def _add_save_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Fichier de sauvegarde",
            "",
            "Tous les fichiers (*.*)",
        )
        if path:
            self._add_path_to_list(self.save_list, path, as_exe=False)

    def _refresh_template_preview(self, *_args) -> None:
        saves = self._list_paths(self.save_list)
        if not saves:
            self.template_preview.setText("Template distant : —")
            return
        template = normalize_to_template(saves[0])
        self.template_preview.setText(f"Template distant : {template}")

    def _validate(self) -> None:
        name = self.name_edit.text().strip()
        exes = self._list_paths(self.exe_list)
        saves = self._list_paths(self.save_list)

        if not name:
            QMessageBox.warning(self, "Validation", "Le nom du jeu est obligatoire.")
            return
        if not exes:
            QMessageBox.warning(self, "Validation", "Ajoutez au moins un exécutable.")
            return
        if not saves:
            QMessageBox.warning(self, "Validation", "Ajoutez au moins une sauvegarde.")
            return
        for exe in exes:
            if not Path(expand_env_path(exe)).exists():
                QMessageBox.warning(self, "Validation", f"Exécutable introuvable :\n{exe}")
                return
        for save in saves:
            if not Path(expand_env_path(save)).exists():
                QMessageBox.warning(self, "Validation", f"Sauvegarde introuvable :\n{save}")
                return
        self.accept()

    def result_data(
        self,
        existing_ids: set[str] | list[str] | None = None,
        *,
        game_id: str | None = None,
    ) -> dict:
        name = self.name_edit.text().strip()
        exes = self._list_paths(self.exe_list)
        saves = self._list_paths(self.save_list)
        primary_exe = exes[0]
        primary_save = saves[0]
        resolved_id = (game_id or "").strip() or unique_game_id(name, existing_ids or [])
        return {
            "name": name,
            "game_id": resolved_id,
            "exe_path": primary_exe,
            "extra_exes": ConfigManager.normalize_extra_exes(primary_exe, exes[1:]),
            "local_save_path": primary_save,
            "local_save_mirrors": ConfigManager.normalize_save_mirrors(
                primary_save, saves[1:]
            ),
            "upload_now": self.upload_check.isChecked(),
        }
