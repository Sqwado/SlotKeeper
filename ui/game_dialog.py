"""Modale d'ajout / édition d'un jeu — catégories Exécutables / Sauvegardes."""

from __future__ import annotations

from pathlib import Path

import os

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QGuiApplication, QMouseEvent
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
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
from core.sidecar_detect import suggest_icon_near_exe, suggest_save_paths_near_exe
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


def _dispose_widget(widget: QWidget | None) -> None:
    """Retire un widget sans flash de fenêtre top-level Windows."""
    if widget is None:
        return
    widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    widget.hide()
    widget.setParent(None)
    widget.deleteLater()


_PATH_ROW_HEIGHT = 44
_PATH_LIST_MAX_ROWS = 3


class _PathRow(QFrame):
    """Ligne : nom visible + parent en muted (chemin complet en tooltip)."""

    clicked = Signal()

    def __init__(self, path: str, *, kind: str, is_primary: bool, parent=None) -> None:
        super().__init__(parent)
        self.path = path
        self.kind = kind
        self.setObjectName("pathRow")
        self.setProperty("selected", False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(_PATH_ROW_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        title, folder = _path_display(path)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(8)

        text = QVBoxLayout()
        text.setSpacing(0)
        text.setContentsMargins(0, 0, 0, 0)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_row.setContentsMargins(0, 0, 0, 0)
        name = QLabel(title, self)
        name.setObjectName("pathRowTitle")
        name.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        title_row.addWidget(name, 0, Qt.AlignmentFlag.AlignVCenter)
        if is_primary:
            badge = QLabel("Principal", self)
            badge.setObjectName("pathRowBadge")
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            title_row.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
        title_row.addStretch(1)
        text.addLayout(title_row)
        if folder:
            sub = QLabel(folder, self)
            sub.setObjectName("pathRowSub")
            sub.setWordWrap(False)
            sub.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
            text.addWidget(sub)
        layout.addLayout(text, 1)
        self.setToolTip(path)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", bool(selected))
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(200, _PATH_ROW_HEIGHT)


class _PathList(QFrame):
    """Liste de chemins : hauteur liée au contenu (pas d'étirement vertical)."""

    changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("pathList")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        self._host = QWidget(self._scroll)
        self._host.setObjectName("pathListHost")
        self._layout = QVBoxLayout(self._host)
        self._layout.setContentsMargins(4, 4, 4, 4)
        self._layout.setSpacing(2)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._scroll.setWidget(self._host)
        outer.addWidget(self._scroll)

        self._rows: list[_PathRow] = []
        self._selected = -1
        self._sync_height()

    def count(self) -> int:
        return len(self._rows)

    def paths(self) -> list[str]:
        return [row.path for row in self._rows]

    def current_row(self) -> int:
        return self._selected

    def clear(self, *, emit: bool = True) -> None:
        while self._rows:
            row = self._rows.pop()
            self._layout.removeWidget(row)
            _dispose_widget(row)
        self._selected = -1
        self._sync_height()
        if emit:
            self.changed.emit()

    def set_paths(self, paths: list[str], *, kind: str) -> None:
        self.clear(emit=False)
        for index, path in enumerate(paths):
            self._append(path, kind=kind, is_primary=(index == 0))
        self._sync_height()
        self.changed.emit()

    def _append(self, path: str, *, kind: str, is_primary: bool) -> None:
        row = _PathRow(path, kind=kind, is_primary=is_primary, parent=self._host)
        row.clicked.connect(lambda r=row: self._select_row(r))
        self._layout.addWidget(row)
        self._rows.append(row)

    def _sync_height(self) -> None:
        """Hauteur = min(contenu, N lignes) — n'absorbe jamais l'espace du dialogue."""
        margins = self._layout.contentsMargins()
        spacing = self._layout.spacing()
        n = max(len(self._rows), 1)
        visible = min(n, _PATH_LIST_MAX_ROWS)
        content_h = (
            margins.top()
            + margins.bottom()
            + visible * _PATH_ROW_HEIGHT
            + max(0, visible - 1) * spacing
        )
        # Cadre pathList (padding CSS ~4px haut/bas)
        self.setFixedHeight(content_h + 8)

    def _select_row(self, row: _PathRow) -> None:
        try:
            index = self._rows.index(row)
        except ValueError:
            return
        self._selected = index
        for i, item in enumerate(self._rows):
            item.set_selected(i == index)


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
        tags: list[str] | None = None,
        edit_mode: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Modifier le jeu" if edit_mode else "Ajouter un jeu")
        self.setMinimumWidth(560)
        self.setAcceptDrops(True)
        self.edit_mode = edit_mode
        self._icon_path = str(icon_path or "").strip()

        shell = QVBoxLayout(self)
        shell.setContentsMargins(14, 12, 14, 12)
        shell.setSpacing(10)

        body_scroll = QScrollArea(self)
        body_scroll.setWidgetResizable(True)
        body_scroll.setFrameShape(QFrame.Shape.NoFrame)
        body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget(body_scroll)
        root = QVBoxLayout(body)
        root.setContentsMargins(0, 0, 4, 0)
        root.setSpacing(10)

        drop_hint = QLabel(tr("game.drop_hint"), body)
        drop_hint.setObjectName("mutedLabel")
        drop_hint.setWordWrap(True)
        root.addWidget(drop_hint)

        form = QFormLayout()
        form.setSpacing(8)
        form.setContentsMargins(0, 0, 0, 0)
        self.name_edit = QLineEdit(name, body)
        self.name_edit.setPlaceholderText("Ex. Mon Jeu")
        form.addRow("Nom du jeu", self.name_edit)
        self.tags_edit = QLineEdit(", ".join(tags or []), body)
        self.tags_edit.setPlaceholderText(tr("game.tags_ph"))
        form.addRow(tr("game.tags"), self.tags_edit)
        root.addLayout(form)

        # --- Icône ---
        root.addWidget(self._section_title("Icône"))
        icon_row = QHBoxLayout()
        icon_row.setSpacing(8)
        self.icon_preview = QLabel(body)
        side = min(48, display_size())
        self.icon_preview.setFixedSize(side, side)
        self.icon_preview.setObjectName("gameIcon")
        self.icon_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_row.addWidget(self.icon_preview)
        pick_icon = QPushButton("Choisir image…", body)
        pick_icon.clicked.connect(self._pick_icon)
        clear_icon = QPushButton("Retirer", body)
        clear_icon.clicked.connect(self._clear_icon)
        icon_row.addWidget(pick_icon)
        icon_row.addWidget(clear_icon)
        icon_row.addStretch(1)
        root.addLayout(icon_row)

        # --- Exécutables ---
        self.exe_list = _PathList(body)
        self.exe_list.set_paths(self._initial_paths(exe_path, extra_exes), kind="exe")
        root.addLayout(
            self._section_header(
                "Exécutables",
                (
                    ("Ajouter…", self._add_exe),
                    ("Retirer", lambda: self._remove_list_row(self.exe_list)),
                ),
            )
        )
        root.addWidget(self.exe_list)

        self.name_edit.textChanged.connect(lambda *_: self._refresh_icon_preview())
        self._refresh_icon_preview()

        # --- Sauvegardes ---
        self.save_list = _PathList(body)
        self.save_list.set_paths(self._initial_paths(save_path, save_mirrors), kind="save")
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
        root.addWidget(self.save_list)
        root.addLayout(self._shortcut_row())

        self.template_preview = QLabel("", body)
        self.template_preview.setObjectName("mutedLabel")
        self.template_preview.setWordWrap(True)
        root.addWidget(self.template_preview)
        self.save_list.changed.connect(self._refresh_template_preview)
        self._refresh_template_preview()

        self.upload_check = SwitchRow(tr("game.upload_now"), body)
        self.upload_check.setChecked(True)
        self.upload_check.setVisible(not edit_mode)
        root.addWidget(self.upload_check)
        root.addStretch(0)

        body_scroll.setWidget(body)
        shell.addWidget(body_scroll, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        shell.addWidget(buttons)

        self._fit_to_screen()

    def _fit_to_screen(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self.resize(580, 640)
            return
        avail = screen.availableGeometry()
        target_w = min(620, max(560, int(avail.width() * 0.42)))
        target_h = min(720, int(avail.height() * 0.88))
        self.setMaximumHeight(target_h)
        self.resize(target_w, min(target_h, 680))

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
    def _initial_paths(primary: str, extras: list[str] | None) -> list[str]:
        paths: list[str] = []
        if primary and primary.strip():
            paths.append(primary.strip())
        for raw in extras or []:
            path = str(raw or "").strip()
            if path:
                paths.append(path)
        return paths

    def _remove_list_row(self, widget: _PathList) -> None:
        row = widget.current_row()
        if row < 0:
            return
        kind = "exe" if widget is self.exe_list else "save"
        paths = widget.paths()
        del paths[row]
        widget.set_paths(paths, kind=kind)
        if widget is self.exe_list:
            self._refresh_icon_preview()
        else:
            self._refresh_template_preview()

    def _add_path_to_list(
        self,
        widget: _PathList,
        path: str,
        *,
        as_exe: bool,
    ) -> None:
        current = widget.paths()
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
        widget.set_paths(items, kind=kind)
        if as_exe and not self.name_edit.text().strip():
            self.name_edit.setText(Path(path).stem)
        if as_exe:
            self._refresh_icon_preview()
        else:
            self._refresh_template_preview()

    def _shortcut_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
        label = QLabel(tr("game.shortcuts"))
        label.setObjectName("mutedLabel")
        row.addWidget(label)
        shortcuts = [
            ("%APPDATA%", os.environ.get("APPDATA", "")),
            ("%LOCALAPPDATA%", os.environ.get("LOCALAPPDATA", "")),
            ("Documents", str(Path.home() / "Documents")),
        ]
        for title, target in shortcuts:
            if not target or not Path(target).is_dir():
                continue
            btn = QPushButton(title)
            btn.setObjectName("pathListButton")
            btn.clicked.connect(
                lambda *_a, folder=target: self._add_save_from_shortcut(folder)
            )
            row.addWidget(btn)
        row.addStretch(1)
        return row

    def _add_save_from_shortcut(self, start_dir: str) -> None:
        path = QFileDialog.getExistingDirectory(
            self, "Dossier de sauvegarde", start_dir
        )
        if path:
            self._add_path_to_list(self.save_list, path, as_exe=False)

    def _apply_sidecar_suggestions(self, exe_path: str) -> None:
        if not self._icon_path:
            suggested_icon = suggest_icon_near_exe(exe_path)
            if suggested_icon:
                self._icon_path = suggested_icon
                clear_icon_cache()
                self._refresh_icon_preview()
        if self.save_list.count() == 0:
            for save in suggest_save_paths_near_exe(exe_path):
                self._add_path_to_list(self.save_list, save, as_exe=False)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        for url in event.mimeData().urls():
            path = Path(url.toLocalFile())
            if not path.exists():
                continue
            if path.is_file() and path.suffix.lower() == ".exe":
                self._add_path_to_list(self.exe_list, str(path), as_exe=True)
                self._apply_sidecar_suggestions(str(path))
            elif path.is_dir():
                self._add_path_to_list(self.save_list, str(path), as_exe=False)
            elif path.is_file():
                self._add_path_to_list(self.save_list, str(path), as_exe=False)
        event.acceptProposedAction()

    def _add_exe(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Sélectionner l'exécutable",
            "",
            "Exécutables (*.exe);;Tous les fichiers (*.*)",
        )
        if path:
            self._add_path_to_list(self.exe_list, path, as_exe=True)
            self._apply_sidecar_suggestions(path)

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
        saves = self.save_list.paths()
        if not saves:
            self.template_preview.setText("Template distant : —")
            return
        template = normalize_to_template(saves[0])
        self.template_preview.setText(f"Template distant : {template}")

    def _refresh_icon_preview(self) -> None:
        if not hasattr(self, "exe_list") or not hasattr(self, "icon_preview"):
            return
        exes = self.exe_list.paths()
        icon = icon_for_game(
            title=self.name_edit.text().strip() or "?",
            exe_path=exes[0] if exes else "",
            icon_path=self._icon_path,
            extra_exe_paths=exes[1:] if len(exes) > 1 else None,
        )
        side = self.icon_preview.width() or min(48, display_size())
        self.icon_preview.setPixmap(pixmap_for_label(icon, side))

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
        exes = self.exe_list.paths()
        saves = self.save_list.paths()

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
        exes = self.exe_list.paths()
        saves = self.save_list.paths()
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
            "tags": ConfigManager.normalize_tags(self.tags_edit.text()),
            "upload_now": self.upload_check.isChecked(),
        }
