"""Modale d'ajout / édition d'un jeu — catégories Exécutables / Sauvegardes."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.config_manager import (
    ConfigManager,
    expand_env_path,
    normalize_to_template,
    unique_game_id,
)
from ui.game_icons import clear_icon_cache, display_size, icon_for_game, pixmap_for_label
from ui.i18n import tr
from ui.icon_crop_dialog import IconCropDialog
from ui.switch import SwitchRow


def _path_display(path: str) -> tuple[str, str]:
    """(titre court, parent) pour une ligne de liste."""
    cleaned = str(path or "").strip().replace("\\", "/")
    if not cleaned:
        return "—", ""
    p = Path(cleaned)
    title = p.name or cleaned
    parent = str(p.parent).replace("\\", "/") if str(p.parent) not in {".", ""} else ""
    return title, parent


class _PathRow(QWidget):
    """Ligne : nom visible + parent en muted (chemin complet en tooltip)."""

    def __init__(self, path: str, *, kind: str, is_primary: bool, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("pathRow")
        title, folder = _path_display(path)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(10)

        text = QVBoxLayout()
        text.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        name = QLabel(title)
        name.setObjectName("pathRowTitle")
        title_row.addWidget(name)
        if is_primary:
            badge = QLabel("Principal")
            badge.setObjectName("pathRowBadge")
            title_row.addWidget(badge)
        title_row.addStretch(1)
        text.addLayout(title_row)
        if folder:
            sub = QLabel(folder)
            sub.setObjectName("pathRowSub")
            sub.setWordWrap(False)
            text.addWidget(sub)
        layout.addLayout(text, 1)
        self.setToolTip(path)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(200, 52)


class GameDialog(QDialog):
    def __init__(
        self,
        parent=None,
        name: str = "",
        exe_path: str = "",
        save_path: str = "",
        save_mirrors: list[str] | None = None,
        extra_exes: list[str] | None = None,
        icon_path: str = "",
        edit_mode: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Modifier le jeu" if edit_mode else "Ajouter un jeu")
        self.setMinimumWidth(580)
        self.edit_mode = edit_mode
        self._icon_path = str(icon_path or "").strip()

        root = QVBoxLayout(self)
        root.setSpacing(14)

        form = QFormLayout()
        form.setSpacing(10)
        self.name_edit = QLineEdit(name)
        self.name_edit.setPlaceholderText("Ex. Mon Jeu")
        form.addRow("Nom du jeu", self.name_edit)
        root.addLayout(form)

        # --- Icône ---
        root.addWidget(self._section_title("Icône"))
        icon_hint = QLabel(
            "Optionnel : image PNG/JPG/ICO. Sinon icône du .exe (ou icon.png à côté)."
        )
        icon_hint.setObjectName("mutedLabel")
        icon_hint.setWordWrap(True)
        root.addWidget(icon_hint)

        icon_row = QHBoxLayout()
        self.icon_preview = QLabel()
        side = display_size()
        self.icon_preview.setFixedSize(side, side)
        self.icon_preview.setObjectName("gameIcon")
        self.icon_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_row.addWidget(self.icon_preview)
        pick_icon = QPushButton("Choisir image…")
        pick_icon.clicked.connect(self._pick_icon)
        clear_icon = QPushButton("Retirer")
        clear_icon.clicked.connect(self._clear_icon)
        icon_row.addWidget(pick_icon)
        icon_row.addWidget(clear_icon)
        icon_row.addStretch(1)
        root.addLayout(icon_row)

        # --- Exécutables ---
        self.exe_list = self._make_path_list()
        for path in self._initial_paths(exe_path, extra_exes):
            self._append_path_row(self.exe_list, path, kind="exe")
        root.addLayout(
            self._section_header(
                "Exécutables",
                (
                    ("Ajouter…", self._add_exe),
                    ("Retirer", lambda: self._remove_list_row(self.exe_list)),
                ),
            )
        )
        exe_hint = QLabel("Plusieurs launchers du même jeu — n'importe lequel déclenche la sync.")
        exe_hint.setObjectName("mutedLabel")
        exe_hint.setWordWrap(True)
        root.addWidget(exe_hint)
        root.addWidget(self.exe_list)

        self.name_edit.textChanged.connect(lambda *_: self._refresh_icon_preview())
        self._refresh_icon_preview()

        # --- Sauvegardes ---
        self.save_list = self._make_path_list()
        for path in self._initial_paths(save_path, save_mirrors):
            self._append_path_row(self.save_list, path, kind="save")
        root.addLayout(
            self._section_header(
                "Sauvegardes",
                (
                    ("Dossier…", self._add_save_dir),
                    ("Fichier…", self._add_save_file),
                    ("Retirer", lambda: self._remove_list_row(self.save_list)),
                ),
            )
        )
        save_hint = QLabel(
            "Une entrée par launcher. La première est la save principale (Cloud)."
        )
        save_hint.setObjectName("mutedLabel")
        save_hint.setWordWrap(True)
        root.addWidget(save_hint)
        root.addWidget(self.save_list)

        self.template_preview = QLabel("")
        self.template_preview.setObjectName("mutedLabel")
        self.template_preview.setWordWrap(True)
        root.addWidget(self.template_preview)
        self.save_list.model().rowsInserted.connect(self._on_save_list_changed)
        self.save_list.model().rowsRemoved.connect(self._on_save_list_changed)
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

    def _section_header(
        self,
        title: str,
        actions: tuple[tuple[str, object], ...],
    ) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self._section_title(title))
        row.addStretch(1)
        for label, callback in actions:
            btn = QPushButton(label)
            btn.setObjectName("pathListButton")
            btn.clicked.connect(callback)  # type: ignore[arg-type]
            row.addWidget(btn)
        return row

    @staticmethod
    def _make_path_list() -> QListWidget:
        widget = QListWidget()
        widget.setObjectName("pathList")
        widget.setMinimumHeight(96)
        widget.setMaximumHeight(160)
        widget.setSpacing(4)
        widget.setUniformItemSizes(False)
        widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        return widget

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
        paths: list[str] = []
        for i in range(widget.count()):
            item = widget.item(i)
            raw = item.data(Qt.ItemDataRole.UserRole)
            path = str(raw or item.text() or "").strip()
            if path:
                paths.append(path)
        return paths

    def _rebuild_path_list(self, widget: QListWidget, paths: list[str], *, kind: str) -> None:
        widget.clear()
        for path in paths:
            self._append_path_row(widget, path, kind=kind)

    def _append_path_row(self, widget: QListWidget, path: str, *, kind: str) -> None:
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, path)
        item.setToolTip(path)
        widget.addItem(item)
        row = _PathRow(path, kind=kind, is_primary=(widget.count() == 1))
        item.setSizeHint(row.sizeHint())
        widget.setItemWidget(item, row)

    def _remove_list_row(self, widget: QListWidget) -> None:
        row = widget.currentRow()
        if row < 0:
            return
        kind = "exe" if widget is self.exe_list else "save"
        paths = self._list_paths(widget)
        del paths[row]
        self._rebuild_path_list(widget, paths, kind=kind)
        if widget is self.exe_list:
            self._refresh_icon_preview()
        else:
            self._refresh_template_preview()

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
        kind = "exe" if as_exe else "save"
        self._rebuild_path_list(widget, items, kind=kind)
        if as_exe and not self.name_edit.text().strip():
            self.name_edit.setText(Path(path).stem)
        if as_exe:
            self._refresh_icon_preview()
        else:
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

    def _on_save_list_changed(self, *_args) -> None:
        self._refresh_template_preview()

    def _refresh_template_preview(self, *_args) -> None:
        saves = self._list_paths(self.save_list)
        if not saves:
            self.template_preview.setText("Template distant : —")
            return
        template = normalize_to_template(saves[0])
        self.template_preview.setText(f"Template distant : {template}")

    def _refresh_icon_preview(self) -> None:
        if not hasattr(self, "exe_list") or not hasattr(self, "icon_preview"):
            return
        exes = self._list_paths(self.exe_list)
        icon = icon_for_game(
            title=self.name_edit.text().strip() or "?",
            exe_path=exes[0] if exes else "",
            icon_path=self._icon_path,
            extra_exe_paths=exes[1:] if len(exes) > 1 else None,
        )
        self.icon_preview.setPixmap(pixmap_for_label(icon, display_size()))

    def _pick_icon(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choisir une icône",
            "",
            "Images (*.png *.jpg *.jpeg *.webp *.bmp *.ico);;Tous les fichiers (*.*)",
        )
        if not path:
            return
        crop = IconCropDialog(path, self)
        if crop.exec() != QDialog.DialogCode.Accepted:
            return
        result = crop.result_path()
        if not result:
            return
        self._icon_path = result
        clear_icon_cache()
        self._refresh_icon_preview()

    def _clear_icon(self) -> None:
        self._icon_path = ""
        clear_icon_cache()
        self._refresh_icon_preview()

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
        if self._icon_path and not Path(expand_env_path(self._icon_path)).exists():
            QMessageBox.warning(
                self, "Validation", f"Image d'icône introuvable :\n{self._icon_path}"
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
            "icon_path": self._icon_path,
            "upload_now": self.upload_check.isChecked(),
        }
