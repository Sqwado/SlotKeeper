"""Fenêtre principale SlotKeeper."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStatusBar,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from core.config_manager import ConfigManager
from core.process_watcher import ProcessWatcher
from core.sync_engine import CompareResult, SyncDecision
from core.updater import (
    UpdateCheckWorker,
    UpdateInfo,
    consume_just_updated,
    defer_prepared_update,
    handoff_and_quit,
    load_pending_update,
    prompt_and_prepare_update,
)
from core.version import APP_VERSION, GITHUB_REPO
from core.windows_integration import ensure_single_autostart
from core.workers import (
    ConnectAndRefreshWorker,
    LinkCloudGameWorker,
    PublishGameWorker,
    SyncActionWorker,
    UpdateGameWorker,
)
from ui.conflict_dialog import ConflictDialog
from ui.game_dialog import GameDialog
from ui.game_icons import display_size, icon_for_game, pixmap_for_label
from ui.i18n import set_language, tr
from ui.link_cloud_dialog import LinkCloudDialog
from ui.settings_dialog import SettingsDialog
from ui.styles import apply_theme


STATUS_STYLES = {
    "equal": "statusOk",
    "different": "statusDiff",
    "local_only": "statusDiff",
    "cloud_only": "statusDiff",
    "missing_both": "statusUnlinked",
    "running": "statusRunning",
    "unlinked": "statusUnlinked",
    "syncing": "statusRunning",
}

_STATUS_SORT_RANK = {
    "running": 0,
    "syncing": 1,
    "different": 2,
    "local_only": 3,
    "cloud_only": 4,
    "missing_both": 5,
    "unlinked": 6,
    "equal": 7,
}

_FILTER_ATTENTION = frozenset({"different", "local_only", "cloud_only", "missing_both"})

_UPDATE_DIALOG_TITLE = "Mises à jour"
_CONFLICT_RESULTS = frozenset(
    {
        CompareResult.DIFFERENT.value,
        CompareResult.LOCAL_ONLY.value,
        CompareResult.CLOUD_ONLY.value,
    }
)


_CACHED_APP_ICON: QIcon | None = None


def build_app_icon() -> QIcon:
    """Charge le logo SlotKeeper (ICO/PNG), fallback vectoriel simple."""
    global _CACHED_APP_ICON
    if _CACHED_APP_ICON is not None and not _CACHED_APP_ICON.isNull():
        return _CACHED_APP_ICON

    import sys

    roots = [Path(__file__).resolve().parent.parent]
    if getattr(sys, "frozen", False):
        roots.insert(0, Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)))
        roots.insert(0, Path(sys.executable).parent)

    candidates: list[Path] = []
    for root in roots:
        candidates.extend(
            [
                root / "assets" / "logo-mark-256.png",
                root / "assets" / "logo-mark-512.png",
                root / "icon.ico",
                root / "installer" / "icon.ico",
            ]
        )
    for path in candidates:
        if path.exists():
            icon = QIcon(str(path))
            if not icon.isNull():
                _CACHED_APP_ICON = icon
                return icon

    # Fallback si assets absents
    size = 64
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#2F6FED"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(4, 10, 56, 44)
    painter.setBrush(QColor("#FFFFFF"))
    painter.drawRoundedRect(14, 22, 36, 7, 3, 3)
    painter.drawRoundedRect(14, 32, 36, 7, 3, 3)
    painter.drawRoundedRect(14, 42, 26, 7, 3, 3)
    painter.end()
    _CACHED_APP_ICON = QIcon(pixmap)
    return _CACHED_APP_ICON


class GameCard(QFrame):
    def __init__(
        self,
        game_id: str,
        title: str,
        subtitle: str,
        status_key: str,
        actions: list[tuple[str, str, Callable[..., None]]],
        parent=None,
        *,
        icon: QIcon | None = None,
    ) -> None:
        super().__init__(parent)
        self.game_id = game_id
        self.setObjectName("gameCard")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(12)

        self.icon_label = QLabel()
        side = display_size()
        self.icon_label.setFixedSize(side, side)
        self.icon_label.setObjectName("gameIcon")
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_icon(icon or icon_for_game(title=title))
        layout.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignVCenter)

        text_col = QVBoxLayout()
        text_col.setSpacing(4)
        self.title_label = QLabel(title)
        self.title_label.setStyleSheet(
            "font-size: 15px; font-weight: 600; background: transparent; border: none;"
        )
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("mutedLabel")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setVisible(bool(subtitle.strip()))
        self.status_label = QLabel()
        self.set_status(status_key)
        text_col.addWidget(self.title_label)
        text_col.addWidget(self.subtitle_label)
        text_col.addWidget(self.status_label)
        layout.addLayout(text_col, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        for label, object_name, callback in actions:
            btn = QPushButton(label)
            if object_name:
                btn.setObjectName(object_name)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            # clicked(bool) ne doit pas écraser les args des lambdas (ex. game_id ← False)
            btn.clicked.connect(lambda *_args, cb=callback: cb())
            btn_row.addWidget(btn)
        layout.addLayout(btn_row, 0)

    def set_icon(self, icon: QIcon) -> None:
        self.icon_label.setPixmap(pixmap_for_label(icon, display_size()))

    def set_status(self, status_key: str) -> None:
        obj = STATUS_STYLES.get(status_key, "mutedLabel")
        text = tr(f"status.{status_key}") if status_key in STATUS_STYLES else status_key
        self.status_label.setText(text)
        self.status_label.setObjectName(obj)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)


class MainWindow(QMainWindow):
    _UPDATE_DIALOG_TITLE = "Mise à jour"

    def __init__(self, config: ConfigManager, start_minimized: bool = False) -> None:
        super().__init__()
        self.config = config
        self.setWindowTitle(f"SlotKeeper {APP_VERSION}")
        self.resize(900, 640)
        self._init_state(start_minimized)
        self._build_ui()
        self._setup_tray()
        self.watcher: ProcessWatcher | None = None
        self._show_initial_window(start_minimized)
        self._render_lists()
        if not self._can_connect():
            self.statusBar().showMessage(tr("main.configure_sftp"))
        self._schedule_startup_tasks(start_minimized)

    def _init_state(self, start_minimized: bool) -> None:
        self.catalog: dict[str, Any] = {"games": {}}
        self.comparisons: dict[str, dict[str, Any]] = {}
        self.unlinked: dict[str, Any] = {}
        self.running_games: set[str] = set()
        self._syncing_games: set[str] = set()
        self._workers: list[Any] = []
        self._refresh_worker: ConnectAndRefreshWorker | None = None
        self._update_worker: UpdateCheckWorker | None = None
        self._quit_requested = False
        self._refresh_pending = False
        self._refresh_pending_conflicts = False
        self._pending_update_info: UpdateInfo | None = None
        self._pending_update_flush_scheduled = False
        self._update_check_retries = 0
        self._open_modals: set[str] = set()
        self._startup_update_check = True
        self._startup_update_done = False
        self._start_minimized = start_minimized
        self._list_sort = str(self.config.app_settings.get("list_sort", "name"))
        self._list_sort_asc = bool(self.config.app_settings.get("list_sort_asc", True))
        self._list_filter_status = str(
            self.config.app_settings.get("list_filter_status", "all")
        )
        self._list_filter_text = ""

    def _show_initial_window(self, start_minimized: bool) -> None:
        if start_minimized and QSystemTrayIcon.isSystemTrayAvailable():
            self.hide()
            self.tray.show()
            self.tray.showMessage(
                "SlotKeeper",
                tr("main.tray_active"),
                QSystemTrayIcon.MessageIcon.Information,
                3500,
            )
            return
        self.show()

    def _sync_autostart_entry(self) -> None:
        try:
            from core.windows_integration import is_start_with_windows_enabled

            enabled = bool(self.config.app_settings.get("start_with_windows", False))
            if not enabled:
                enabled = is_start_with_windows_enabled()
            ensure_single_autostart(enabled)
        except Exception:
            pass

    def _schedule_startup_tasks(self, start_minimized: bool) -> None:
        self._sync_autostart_entry()
        QTimer.singleShot(0, self._maybe_apply_pending_update)
        watcher_delay = 4000 if start_minimized else 800
        QTimer.singleShot(watcher_delay, self._setup_watcher)
        if self._can_connect() and bool(
            self.config.app_settings.get("sync_on_app_startup", True)
        ):
            refresh_delay = 5000 if start_minimized else 1200
            QTimer.singleShot(
                refresh_delay,
                lambda: self.refresh_from_cloud(auto_conflicts=True, quiet=True),
            )
        if consume_just_updated():
            self._startup_update_done = True
            return
        if bool(self.config.app_settings.get("check_updates_on_startup", True)):
            # Filet de sécurité : si le refresh cloud traîne / échoue, on check quand même.
            # Le chemin nominal passe par _maybe_startup_update_check après le 1er refresh.
            update_delay = 20000 if start_minimized else 12000
            QTimer.singleShot(update_delay, self._maybe_startup_update_check)

    def _maybe_startup_update_check(self) -> None:
        if self._startup_update_done or self._quit_requested:
            return
        if not bool(self.config.app_settings.get("check_updates_on_startup", True)):
            self._startup_update_done = True
            return
        self._startup_update_done = True
        self.check_for_updates(manual=False)

    # ------------------------------------------------------------------ UI

    def _build_header(self, root: QVBoxLayout) -> None:
        header = QHBoxLayout()
        title = QLabel("SlotKeeper")
        title.setObjectName("titleLabel")
        title.setAccessibleName("SlotKeeper")
        header.addWidget(title)
        version_label = QLabel(f"v{APP_VERSION}")
        version_label.setObjectName("mutedLabel")
        version_label.setAccessibleName(f"Version {APP_VERSION}")
        header.addWidget(version_label)
        header.addStretch(1)

        self.profile_label = QLabel()
        header.addWidget(self.profile_label)
        self.user_combo = QComboBox()
        self.user_combo.setMinimumWidth(140)
        self.user_combo.setAccessibleName(tr("main.profile"))
        self.profile_label.setBuddy(self.user_combo)
        self._reload_user_combo()
        self.user_combo.currentTextChanged.connect(self._on_user_changed)
        header.addWidget(self.user_combo)

        self.refresh_btn = QPushButton()
        self.refresh_btn.setAccessibleName(tr("main.refresh"))
        self.refresh_btn.clicked.connect(lambda: self.refresh_from_cloud(auto_conflicts=False))
        header.addWidget(self.refresh_btn)

        self.add_btn = QPushButton()
        self.add_btn.setObjectName("primaryButton")
        self.add_btn.setAccessibleName(tr("main.add_game"))
        self.add_btn.clicked.connect(self._add_game)
        header.addWidget(self.add_btn)

        self.settings_btn = QPushButton()
        self.settings_btn.setAccessibleName(tr("main.settings"))
        self.settings_btn.clicked.connect(self._open_settings)
        header.addWidget(self.settings_btn)
        root.addLayout(header)

    def _build_list_toolbar(self, root: QVBoxLayout) -> None:
        bar = QHBoxLayout()
        bar.setSpacing(8)

        self.search_edit = QLineEdit()
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(180)
        self.search_edit.textChanged.connect(self._on_list_filter_changed)
        bar.addWidget(self.search_edit, 2)

        self.filter_combo = QComboBox()
        self.filter_combo.setMinimumWidth(150)
        self.filter_combo.currentIndexChanged.connect(self._on_list_filter_combo)
        bar.addWidget(self.filter_combo, 1)

        self.sort_name_btn = QPushButton()
        self.sort_name_btn.setObjectName("sortColumnButton")
        self.sort_name_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sort_name_btn.clicked.connect(lambda: self._toggle_sort("name"))
        bar.addWidget(self.sort_name_btn)

        self.sort_status_btn = QPushButton()
        self.sort_status_btn.setObjectName("sortColumnButton")
        self.sort_status_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sort_status_btn.clicked.connect(lambda: self._toggle_sort("status"))
        bar.addWidget(self.sort_status_btn)

        root.addLayout(bar)
        self._populate_filter_combo()
        self._refresh_sort_buttons()

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("centralHost")
        central.setAccessibleName("SlotKeeper")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 16, 18, 12)
        root.setSpacing(12)

        self._build_header(root)

        self.machine_label = QLabel()
        self.machine_label.setObjectName("mutedLabel")
        root.addWidget(self.machine_label)

        self._build_list_toolbar(root)
        self._retranslate_chrome()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setAccessibleName(tr("main.section_linked"))
        self.list_host = QWidget()
        self.list_host.setObjectName("listHost")
        self.list_host.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.list_layout = QVBoxLayout(self.list_host)
        self.list_layout.setSpacing(10)
        self.list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(self.list_host)
        root.addWidget(scroll, 1)

        status = QStatusBar()
        status.setAccessibleName(tr("main.ready"))
        self.setStatusBar(status)
        self.statusBar().showMessage(tr("main.ready"))

    def _retranslate_chrome(self) -> None:
        self.profile_label.setText(tr("main.profile"))
        self.refresh_btn.setText(tr("main.refresh"))
        self.add_btn.setText(tr("main.add_game"))
        self.settings_btn.setText(tr("main.settings"))
        self.machine_label.setText(tr("main.machine", name=self.config.machine_name))
        if hasattr(self, "search_edit"):
            self.search_edit.setPlaceholderText(tr("main.filter_search"))
            self.search_edit.setAccessibleName(tr("main.filter_search"))
            self._populate_filter_combo()
            self._refresh_sort_buttons()
        if hasattr(self, "tray"):
            self.tray.setToolTip(tr("main.tray_tip"))
            menu = self.tray.contextMenu()
            if menu is not None:
                labels = [
                    tr("main.tray_open"),
                    tr("main.tray_sync"),
                    tr("main.tray_updates"),
                    tr("main.tray_quit"),
                ]
                actions = [a for a in menu.actions() if not a.isSeparator()]
                for action, text in zip(actions, labels):
                    action.setText(text)

    def _populate_filter_combo(self) -> None:
        if not hasattr(self, "filter_combo"):
            return
        current = self._list_filter_status
        self.filter_combo.blockSignals(True)
        self.filter_combo.clear()
        options = [
            ("all", tr("main.filter_all")),
            ("attention", tr("main.filter_attention")),
            ("equal", tr("status.equal")),
            ("different", tr("status.different")),
            ("unlinked", tr("status.unlinked")),
            ("running", tr("status.running")),
        ]
        for value, label in options:
            self.filter_combo.addItem(label, value)
        idx = self.filter_combo.findData(current)
        self.filter_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.filter_combo.blockSignals(False)

    def _sort_button_label(self, column: str, title: str) -> str:
        if self._list_sort != column:
            return title
        arrow = "▲" if self._list_sort_asc else "▼"
        return f"{title} {arrow}"

    def _refresh_sort_buttons(self) -> None:
        if not hasattr(self, "sort_name_btn"):
            return
        self.sort_name_btn.setText(self._sort_button_label("name", tr("main.sort_name")))
        self.sort_status_btn.setText(
            self._sort_button_label("status", tr("main.sort_status"))
        )
        for btn, column in (
            (self.sort_name_btn, "name"),
            (self.sort_status_btn, "status"),
        ):
            active = self._list_sort == column
            btn.setProperty("sortActive", active)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _persist_list_prefs(self) -> None:
        self.config.app_settings["list_sort"] = self._list_sort
        self.config.app_settings["list_sort_asc"] = self._list_sort_asc
        self.config.app_settings["list_filter_status"] = self._list_filter_status
        self.config.save()

    def _toggle_sort(self, column: str) -> None:
        if self._list_sort == column:
            self._list_sort_asc = not self._list_sort_asc
        else:
            self._list_sort = column
            self._list_sort_asc = True
        self._persist_list_prefs()
        self._refresh_sort_buttons()
        self._render_lists()

    def _on_list_filter_changed(self, text: str) -> None:
        self._list_filter_text = text.strip().lower()
        self._render_lists()

    def _on_list_filter_combo(self, _index: int) -> None:
        value = str(self.filter_combo.currentData() or "all")
        self._list_filter_status = value
        self._persist_list_prefs()
        self._render_lists()

    def _status_matches_filter(self, status_key: str) -> bool:
        selected = self._list_filter_status or "all"
        if selected == "all":
            return True
        if selected == "attention":
            return status_key in _FILTER_ATTENTION
        if selected == "different":
            return status_key in {"different", "local_only", "cloud_only"}
        if selected == "running":
            return status_key in {"running", "syncing"}
        return status_key == selected

    def _name_matches_filter(self, name: str, subtitle: str = "") -> bool:
        needle = self._list_filter_text
        if not needle:
            return True
        hay = f"{name}\n{subtitle}".lower()
        return needle in hay

    def _sorted_entries(
        self,
        entries: list[tuple[str, str, str, dict[str, Any]]],
    ) -> list[tuple[str, str, str, dict[str, Any]]]:
        """entries = (game_id, name, status_key, payload)."""

        def sort_key(item: tuple[str, str, str, dict[str, Any]]) -> tuple:
            _gid, name, status, _payload = item
            if self._list_sort == "status":
                return (_STATUS_SORT_RANK.get(status, 50), name.casefold(), _gid)
            return (name.casefold(), _STATUS_SORT_RANK.get(status, 50), _gid)

        return sorted(entries, key=sort_key, reverse=not self._list_sort_asc)

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            QMessageBox.critical(
                self,
                tr("main.tray_unavailable_title"),
                tr("main.tray_unavailable"),
            )

        self.tray = QSystemTrayIcon(self)
        icon = build_app_icon()
        self.tray.setIcon(icon)
        self.setWindowIcon(icon)
        self.tray.setToolTip(tr("main.tray_tip"))
        self.tray.setVisible(True)

        menu = QMenu()
        open_action = QAction(tr("main.tray_open"), self)
        open_action.triggered.connect(self._show_from_tray)
        sync_action = QAction(tr("main.tray_sync"), self)
        sync_action.triggered.connect(lambda: self.refresh_from_cloud(auto_conflicts=True))
        update_action = QAction(tr("main.tray_updates"), self)
        update_action.triggered.connect(lambda: self.check_for_updates(manual=True))
        quit_action = QAction(tr("main.tray_quit"), self)
        quit_action.triggered.connect(self._quit_app)

        menu.addAction(open_action)
        menu.addAction(sync_action)
        menu.addAction(update_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _setup_watcher(self) -> None:
        self.watcher = ProcessWatcher()
        self.watcher.game_started.connect(self._on_game_started)
        self.watcher.game_closed.connect(self._on_game_closed)
        self.watcher.status_changed.connect(self._on_watcher_status)
        self._update_watcher_games()
        self.watcher.start()

    def _reload_user_combo(self) -> None:
        self.user_combo.blockSignals(True)
        self.user_combo.clear()
        users = self.config.list_users()
        if self.config.active_user and self.config.active_user not in users:
            users.append(self.config.active_user)
        for user in users:
            self.user_combo.addItem(user)
        if self.config.active_user:
            idx = self.user_combo.findText(self.config.active_user)
            if idx >= 0:
                self.user_combo.setCurrentIndex(idx)
        self.user_combo.blockSignals(False)

    # ------------------------------------------------------------------ Modal singleton

    def _begin_modal(self, key: str) -> bool:
        """Empêche d'ouvrir deux dialogues (settings / update / conflit…)."""
        if self._open_modals:
            return False
        self._open_modals.add(key)
        return True

    def _end_modal(self, key: str) -> None:
        self._open_modals.discard(key)

    def _modal_busy(self) -> bool:
        return bool(self._open_modals)

    # ------------------------------------------------------------------ Updates

    def check_for_updates(self, manual: bool = False) -> None:
        if self._modal_busy() or (
            self._update_worker and self._update_worker.isRunning()
        ):
            if manual:
                return
            # Auto : ne pas abandonner silencieusement (conflits / sync au démarrage)
            if self._update_check_retries >= 20:
                return
            self._update_check_retries += 1
            QTimer.singleShot(4000, lambda: self.check_for_updates(manual=False))
            return
        if not GITHUB_REPO:
            if manual:
                QMessageBox.information(
                    self,
                    _UPDATE_DIALOG_TITLE,
                    "Le dépôt GitHub n'est pas configuré dans cette build.\n"
                    "Les releases CI injectent automatiquement owner/repo.",
                )
            return

        self._update_check_retries = 0
        self._startup_update_check = not manual
        self.statusBar().showMessage("Vérification des mises à jour…")
        worker = UpdateCheckWorker(GITHUB_REPO)
        self._update_worker = worker
        self._keep_worker(worker)
        worker.update_available.connect(
            lambda info, m=manual: self._on_update_available(info, manual=m)
        )
        worker.up_to_date.connect(
            lambda ver: self._on_up_to_date(ver, manual=manual)
        )
        worker.check_failed.connect(
            lambda err: self._on_update_check_failed(err, manual=manual)
        )
        worker.start()

    def _schedule_pending_update_flush(self, delay_ms: int = 800) -> None:
        if self._pending_update_flush_scheduled or not self._pending_update_info:
            return
        self._pending_update_flush_scheduled = True

        def _run() -> None:
            self._pending_update_flush_scheduled = False
            self._maybe_flush_pending_update()
            if self._pending_update_info:
                self._schedule_pending_update_flush(2500)

        QTimer.singleShot(delay_ms, _run)

    def _on_update_available(self, info: object, manual: bool = False) -> None:
        if not isinstance(info, UpdateInfo):
            return
        if self._modal_busy():
            self._pending_update_info = info
            self._schedule_pending_update_flush()
            return
        self.statusBar().showMessage(f"Mise à jour disponible : {info.latest_version}")
        self.tray.showMessage(
            "SlotKeeper",
            f"Nouvelle version {info.latest_version} disponible.",
            QSystemTrayIcon.MessageIcon.Information,
            4000,
        )
        # Au démarrage auto : ne pas forcer de modal pendant sync / tray
        if not manual and (
            self._syncing_games
            or (self._refresh_worker and self._refresh_worker.isRunning())
            or not self.isVisible()
        ):
            self._pending_update_info = info
            self.statusBar().showMessage(
                f"Mise à jour {info.latest_version} en attente — ouvrez SlotKeeper pour l'installer"
            )
            self._schedule_pending_update_flush()
            return
        self._start_update_flow(info)

    def _start_update_flow(self, info: UpdateInfo) -> None:
        if not self._begin_modal("update"):
            self._pending_update_info = info
            return
        self._pending_update_info = None
        try:
            if self._busy_workers():
                answer = QMessageBox.question(
                    self,
                    self._UPDATE_DIALOG_TITLE,
                    "Une synchronisation est en cours. Annuler et mettre à jour maintenant ?\n"
                    "(Sinon la mise à jour sera proposée plus tard.)",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    self._pending_update_info = info
                    return
                self._interrupt_workers()
            script = prompt_and_prepare_update(self, info)
            if script is None:
                self.statusBar().showMessage("Mise à jour annulée")
                return
            restart = QMessageBox.question(
                self,
                self._UPDATE_DIALOG_TITLE,
                "La mise à jour est prête.\n\n"
                "Redémarrer maintenant pour l'appliquer ?\n"
                "(Non = application au prochain démarrage)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if restart != QMessageBox.StandardButton.Yes:
                defer_prepared_update(info, script)
                self.statusBar().showMessage(
                    f"Mise à jour {info.latest_version} reportée au prochain démarrage"
                )
                return
            self._apply_prepared_update(script)
        finally:
            self._end_modal("update")

    def _busy_workers(self) -> bool:
        if self._syncing_games:
            return True
        for worker in self._workers:
            if getattr(worker, "isRunning", lambda: False)():
                return True
        return False

    def _interrupt_workers(self) -> None:
        for worker in tuple(self._workers):
            try:
                if getattr(worker, "isRunning", lambda: False)():
                    worker.requestInterruption()
            except RuntimeError:
                pass
        self._syncing_games.clear()

    def _wait_workers(self, timeout_ms: int = 8000) -> None:
        for worker in self._workers:
            try:
                if worker.isRunning():
                    worker.wait(timeout_ms)
            except RuntimeError:
                pass

    def _maybe_apply_pending_update(self) -> None:
        if self._modal_busy():
            return
        pending = load_pending_update()
        if not pending:
            return
        script = Path(str(pending.get("script") or ""))
        if not script.is_file():
            return
        if not self._begin_modal("update"):
            return
        try:
            version = str(pending.get("latest_version") or "")
            answer = QMessageBox.question(
                self,
                self._UPDATE_DIALOG_TITLE,
                f"Une mise à jour ({version or 'nouvelle version'}) est prête.\n"
                "L'appliquer maintenant ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._apply_prepared_update(script)
        finally:
            self._end_modal("update")

    def _apply_prepared_update(self, script) -> None:
        """Lance le helper externe puis quitte immédiatement (downtime minimal)."""
        self.statusBar().showMessage("Installation de la mise à jour…")
        self._interrupt_workers()
        try:
            handoff_and_quit(script)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(
                self,
                self._UPDATE_DIALOG_TITLE,
                f"Impossible de démarrer l'installateur : {exc}",
            )
            return
        self._quit_requested = True
        try:
            if self.watcher is not None:
                self.watcher.stop()
        except Exception:
            pass
        self.tray.hide()
        self.hide()
        # Quit immédiat — le helper attend le PID (pas de wait UI bloquant)
        QTimer.singleShot(50, lambda: QApplication.instance().quit())

    def _on_up_to_date(self, latest: str, manual: bool = False) -> None:
        self.statusBar().showMessage(f"À jour (v{APP_VERSION})")
        if manual:
            QMessageBox.information(
                self,
                _UPDATE_DIALOG_TITLE,
                f"SlotKeeper est à jour.\nVersion actuelle : {APP_VERSION}\nDernière release : {latest}",
            )

    def _on_update_check_failed(self, error: str, manual: bool = False) -> None:
        self.statusBar().showMessage("Vérification des mises à jour impossible")
        if manual:
            QMessageBox.warning(self, _UPDATE_DIALOG_TITLE, error)

    # ------------------------------------------------------------------ Helpers

    def _can_connect(self) -> bool:
        sftp = self.config.sftp
        return bool(
            sftp.get("host")
            and sftp.get("username")
            and sftp.get("private_key_path")
            and self.config.active_user
        )

    def _keep_worker(self, worker: Any) -> None:
        self._workers.append(worker)

        def _cleanup() -> None:
            if worker in self._workers:
                self._workers.remove(worker)

        worker.finished.connect(_cleanup)

    def _update_watcher_games(self) -> None:
        if self.watcher is None:
            return
        installed = self.config.get_installed_games()
        catalog_games = self.catalog.get("games", {})
        watched: dict[str, dict] = {}
        for game_id, info in installed.items():
            exe_paths = ConfigManager.game_all_exe_paths(info)
            catalog_name = catalog_games.get(game_id, {}).get("exe_name")
            exe_names = [catalog_name] if catalog_name else []
            watched[game_id] = {
                "exe_path": exe_paths[0] if exe_paths else "",
                "exe_paths": exe_paths,
                "exe_name": catalog_name or (Path(exe_paths[0]).name if exe_paths else ""),
                "exe_names": exe_names,
            }
        self.watcher.set_games(watched)

    def _game_display_name(self, game_id: str) -> str:
        return self.catalog.get("games", {}).get(game_id, {}).get("name") or game_id

    # ------------------------------------------------------------------ Refresh

    def refresh_from_cloud(self, auto_conflicts: bool = False, *, quiet: bool = False) -> None:
        if not self._can_connect():
            if not quiet:
                QMessageBox.information(
                    self,
                    tr("main.config_required"),
                    tr("main.config_required_body"),
                )
                self._open_settings()
            return

        if self._refresh_worker and self._refresh_worker.isRunning():
            self._refresh_pending = True
            self._refresh_pending_conflicts = auto_conflicts or self._refresh_pending_conflicts
            return

        self.refresh_btn.setEnabled(False)
        self.statusBar().showMessage("Connexion au Cloud…")
        worker = ConnectAndRefreshWorker(self.config)
        self._refresh_worker = worker
        self._keep_worker(worker)
        worker.progress.connect(lambda msg: self.statusBar().showMessage(msg))
        worker.finished_ok.connect(lambda payload: self._on_refresh_ok(payload, auto_conflicts))
        worker.finished_error.connect(
            lambda msg, q=quiet: self._on_refresh_error(msg, quiet=q)
        )
        worker.start()

    def _apply_refresh_payload(self, payload: dict[str, Any]) -> None:
        self.catalog = payload.get("catalog") or {"games": {}}
        self.comparisons = payload.get("comparisons") or {}
        self.unlinked = payload.get("unlinked") or {}
        self._update_watcher_games()
        self._render_lists()
        self.statusBar().showMessage("Catalogue synchronisé.")

    def _maybe_flush_pending_refresh(self) -> bool:
        if not self._refresh_pending:
            return False
        pending_conflicts = self._refresh_pending_conflicts
        self._refresh_pending = False
        self._refresh_pending_conflicts = False
        QTimer.singleShot(0, lambda: self.refresh_from_cloud(auto_conflicts=pending_conflicts))
        return True

    def _maybe_flush_pending_update(self) -> None:
        if not (
            self._pending_update_info
            and self.isVisible()
            and not self._syncing_games
            and not self._modal_busy()
        ):
            return
        info = self._pending_update_info
        self._pending_update_info = None
        QTimer.singleShot(500, lambda: self._start_update_flow(info))

    def _on_refresh_ok(self, payload: dict[str, Any], auto_conflicts: bool) -> None:
        self.refresh_btn.setEnabled(True)
        self._apply_refresh_payload(payload)
        if auto_conflicts:
            self._prompt_conflicts_for_all()
        if not self._maybe_flush_pending_refresh():
            self._maybe_flush_pending_update()
        # Après le 1er refresh (et les dialogues conflit), proposer la MAJ
        QTimer.singleShot(600, self._maybe_startup_update_check)
        self._schedule_pending_update_flush(600)

    def _on_refresh_error(self, message: str, quiet: bool = False) -> None:
        self.refresh_btn.setEnabled(True)
        self.statusBar().showMessage("Erreur de connexion")
        QTimer.singleShot(600, self._maybe_startup_update_check)
        self._schedule_pending_update_flush(600)
        if quiet and QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.showMessage(
                "SlotKeeper",
                f"Connexion Cloud impossible : {message}",
                QSystemTrayIcon.MessageIcon.Warning,
                4000,
            )
            QTimer.singleShot(
                30_000,
                lambda: self.refresh_from_cloud(auto_conflicts=False, quiet=True),
            )
        elif not quiet:
            QMessageBox.critical(self, "Erreur SFTP", message)
        self._render_lists()
        if self._refresh_pending:
            pending_conflicts = self._refresh_pending_conflicts
            self._refresh_pending = False
            self._refresh_pending_conflicts = False
            QTimer.singleShot(0, lambda: self.refresh_from_cloud(auto_conflicts=pending_conflicts))

    def _prompt_conflicts_for_all(self) -> None:
        from core.sync_engine import locals_diverge

        for game_id, comparison in self.comparisons.items():
            if game_id in self.running_games:
                continue
            if comparison.get("result") in _CONFLICT_RESULTS or locals_diverge(
                comparison.get("local_variants") or []
            ):
                self._resolve_conflict(game_id, comparison)

    # ------------------------------------------------------------------ Render

    def _clear_list(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _add_section(self, title: str) -> None:
        label = QLabel(title)
        label.setObjectName("sectionLabel")
        self.list_layout.addWidget(label)

    def _game_status_key(self, game_id: str) -> str:
        if game_id in self.running_games:
            return "running"
        if game_id in self._syncing_games:
            return "syncing"
        return self.comparisons.get(game_id, {}).get("result", "missing_both")

    def _linked_search_blob(self, name: str, info: dict[str, Any]) -> str:
        """Texte de recherche : nom + chemins (même s'ils ne sont pas affichés)."""
        parts = [
            name,
            str(info.get("local_save_path") or ""),
            str(info.get("exe_path") or ""),
            *ConfigManager.game_save_mirrors(info),
            *ConfigManager.game_extra_exes(info),
        ]
        return "\n".join(parts)

    def _render_linked_games(self, installed: dict[str, Any], catalog_games: dict) -> None:
        self._add_section(tr("main.section_linked"))
        if not installed:
            empty = QLabel(tr("main.empty_linked"))
            empty.setObjectName("mutedLabel")
            self.list_layout.addWidget(empty)
            return

        entries: list[tuple[str, str, str, dict[str, Any]]] = []
        for game_id, info in installed.items():
            name = str(catalog_games.get(game_id, {}).get("name") or game_id)
            status = self._game_status_key(game_id)
            if not self._status_matches_filter(status):
                continue
            if not self._name_matches_filter(self._linked_search_blob(name, info)):
                continue
            entries.append((game_id, name, status, info))

        if not entries:
            empty = QLabel(tr("main.filter_empty"))
            empty.setObjectName("mutedLabel")
            self.list_layout.addWidget(empty)
            return

        for game_id, name, status, info in self._sorted_entries(entries):
            actions = [
                (tr("main.sync"), "primaryButton", lambda gid=game_id: self._sync_game(gid)),
                (tr("main.edit"), "", lambda gid=game_id: self._edit_game(gid)),
                (tr("main.remove"), "dangerButton", lambda gid=game_id: self._unlink_game(gid)),
            ]
            exe_path = str(info.get("exe_path") or "")
            card = GameCard(
                game_id,
                name,
                "",
                status,
                actions,
                icon=icon_for_game(
                    title=name,
                    exe_path=exe_path,
                    icon_path=str(info.get("icon_path") or ""),
                    extra_exe_paths=ConfigManager.game_extra_exes(info),
                ),
            )
            self.list_layout.addWidget(card)

    def _render_cloud_games(self) -> None:
        self._add_section(tr("main.section_cloud"))
        if not self.unlinked:
            empty = QLabel(tr("main.empty_cloud"))
            empty.setObjectName("mutedLabel")
            self.list_layout.addWidget(empty)
            return

        entries: list[tuple[str, str, str, dict[str, Any]]] = []
        for game_id, info in self.unlinked.items():
            name = str(info.get("name") or game_id)
            status = "unlinked"
            search_blob = f"{name}\n{info.get('save_template_path') or ''}"
            if not self._status_matches_filter(status):
                continue
            if not self._name_matches_filter(search_blob):
                continue
            entries.append((game_id, name, status, info))

        if not entries:
            empty = QLabel(tr("main.filter_empty"))
            empty.setObjectName("mutedLabel")
            self.list_layout.addWidget(empty)
            return

        for game_id, name, status, info in self._sorted_entries(entries):
            actions = [
                (
                    tr("main.configure_pc"),
                    "primaryButton",
                    lambda gid=game_id, ginfo=info: self._link_cloud_game(gid, ginfo),
                )
            ]
            card = GameCard(
                game_id,
                name,
                "",
                status,
                actions,
                icon=icon_for_game(title=name),
            )
            self.list_layout.addWidget(card)

    def _render_lists(self) -> None:
        self._clear_list()
        installed = self.config.get_installed_games()
        catalog_games = self.catalog.get("games", {})
        self._render_linked_games(installed, catalog_games)
        self._render_cloud_games()
        self.list_layout.addStretch(1)

    # ------------------------------------------------------------------ Actions

    def _on_user_changed(self, user: str) -> None:
        user = user.strip()
        if not user or user == self.config.active_user:
            return
        self.config.active_user = user
        self.comparisons = {}
        self.unlinked = {}
        self.catalog = {"games": {}}
        self._update_watcher_games()
        self._render_lists()
        self.refresh_from_cloud(auto_conflicts=False)

    def _open_settings(self) -> None:
        if not self._begin_modal("settings"):
            return
        try:
            dialog = SettingsDialog(self.config, self)
            if dialog.exec():
                set_language(str(self.config.app_settings.get("language", "system")))
                apply_theme(
                    QApplication.instance(),
                    str(self.config.app_settings.get("theme", "system")),
                )
                self._retranslate_chrome()
                self._render_lists()
                self._reload_user_combo()
                self.statusBar().showMessage(tr("main.settings_saved"))
                if self._can_connect():
                    self.refresh_from_cloud(auto_conflicts=False)
        finally:
            self._end_modal("settings")

    def _add_game(self) -> None:
        if not self.config.active_user:
            QMessageBox.information(self, "Profil", "Définissez d'abord un utilisateur actif.")
            self._open_settings()
            return
        if not self._begin_modal("add_game"):
            return
        try:
            dialog = GameDialog(self)
            if dialog.exec() != dialog.DialogCode.Accepted:
                return
            # Réutilise l'id catalogue si même template (évite death-stranding-2-2 après un échec)
            from core.catalog_service import CatalogService

            preview = dialog.result_data(existing_ids=[])
            template, _ = CatalogService.build_template_from_local(
                preview["local_save_path"]
            )
            reuse_id = CatalogService.find_game_id_by_template(
                self.catalog.get("games") or {}, template
            )
            existing = set(self.config.get_installed_games().keys()) | set(
                self.catalog.get("games", {}).keys()
            )
            data = dialog.result_data(
                existing_ids=existing,
                game_id=reuse_id,
            )
            self.statusBar().showMessage("Publication du jeu…")
            worker = PublishGameWorker(
                config=self.config,
                game_id=data["game_id"],
                name=data["name"],
                exe_path=data["exe_path"],
                local_save_path=data["local_save_path"],
                upload_now=data["upload_now"],
                local_save_mirrors=data.get("local_save_mirrors") or [],
                extra_exes=data.get("extra_exes") or [],
                icon_path=str(data.get("icon_path") or ""),
            )
            self._keep_worker(worker)
            worker.progress.connect(lambda msg: self.statusBar().showMessage(msg))
            worker.finished_ok.connect(self._on_publish_ok)
            worker.finished_error.connect(lambda err: QMessageBox.critical(self, "Erreur", err))
            worker.start()
        finally:
            self._end_modal("add_game")

    def _on_publish_ok(self, game_id: str) -> None:
        self.statusBar().showMessage(f"Jeu publié : {game_id}")
        self.tray.showMessage("SlotKeeper", f"Jeu ajouté : {game_id}", QSystemTrayIcon.MessageIcon.Information, 2000)
        self.refresh_from_cloud(auto_conflicts=False)

    def _edit_game(self, game_id: str) -> None:
        """Modifie un jeu lié : exe, save principale, miroirs (+ catalogue Cloud)."""
        if not game_id or not isinstance(game_id, str):
            return
        game = self.config.get_game(game_id)
        if not game:
            return
        if not self._begin_modal("edit_game"):
            return
        try:
            catalog_info = self.catalog.get("games", {}).get(game_id, {})
            dialog = GameDialog(
                self,
                name=str(catalog_info.get("name") or game_id),
                exe_path=str(game.get("exe_path") or ""),
                save_path=str(game.get("local_save_path") or ""),
                save_mirrors=ConfigManager.game_save_mirrors(game),
                extra_exes=ConfigManager.game_extra_exes(game),
                icon_path=str(game.get("icon_path") or ""),
                edit_mode=True,
            )
            if dialog.exec() != dialog.DialogCode.Accepted:
                return
            data = dialog.result_data(game_id=game_id)
            self.statusBar().showMessage(f"Mise à jour de {game_id}…")
            worker = UpdateGameWorker(
                config=self.config,
                game_id=game_id,
                name=data["name"],
                exe_path=data["exe_path"],
                local_save_path=data["local_save_path"],
                local_save_mirrors=data.get("local_save_mirrors") or [],
                extra_exes=data.get("extra_exes") or [],
                icon_path=str(data.get("icon_path") or ""),
                update_catalog=self._can_connect(),
                realign_mirrors=True,
            )
            self._keep_worker(worker)
            worker.progress.connect(lambda msg: self.statusBar().showMessage(msg))
            worker.finished_ok.connect(self._on_edit_ok)
            worker.finished_error.connect(lambda err: QMessageBox.critical(self, "Erreur", err))
            worker.start()
        finally:
            self._end_modal("edit_game")

    def _on_edit_ok(self, game_id: str) -> None:
        self.statusBar().showMessage(f"Jeu mis à jour : {game_id}")
        self._update_watcher_games()
        self._render_lists()
        if self._can_connect():
            self.refresh_from_cloud(auto_conflicts=False)

    def _link_cloud_game(self, game_id: str, game_info: dict[str, Any]) -> None:
        if not self._begin_modal("link_cloud"):
            return
        try:
            dialog = LinkCloudDialog(game_id, game_info, self)
            if dialog.exec() != dialog.DialogCode.Accepted:
                return
            data = dialog.result_data()
            worker = LinkCloudGameWorker(
                config=self.config,
                game_id=data["game_id"],
                exe_path=data["exe_path"],
                local_save_path=data["local_save_path"],
                download_now=data["download_now"],
                create_path=data["create_path"],
                is_single_file=data["is_single_file"],
                local_save_mirrors=data.get("local_save_mirrors") or [],
                extra_exes=data.get("extra_exes") or [],
            )
            self._keep_worker(worker)
            self.statusBar().showMessage("Liaison du jeu Cloud…")
            worker.progress.connect(lambda msg: self.statusBar().showMessage(msg))
            worker.finished_ok.connect(lambda gid: self._on_link_ok(gid))
            worker.finished_error.connect(lambda err: QMessageBox.critical(self, "Erreur", err))
            worker.start()
        finally:
            self._end_modal("link_cloud")

    def _on_link_ok(self, game_id: str) -> None:
        self.statusBar().showMessage(f"Jeu lié : {game_id}")
        self.refresh_from_cloud(auto_conflicts=False)

    def _unlink_game(self, game_id: str) -> None:
        if not game_id or not isinstance(game_id, str):
            return
        if not self._begin_modal("unlink"):
            return
        try:
            reply = QMessageBox.question(
                self,
                "Retirer le jeu",
                "Retirer ce jeu de la configuration locale ?\n(Les données Cloud resteront intactes.)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
            self.config.remove_game(game_id)
            self.comparisons.pop(game_id, None)
            self.refresh_from_cloud(auto_conflicts=False)
        finally:
            self._end_modal("unlink")

    def _sync_game(self, game_id: str) -> None:
        if self._modal_busy():
            return
        if game_id in self.running_games:
            QMessageBox.information(
                self,
                "Jeu en cours",
                "Impossible de synchroniser pendant que le jeu est lancé.",
            )
            return
        comparison = self.comparisons.get(game_id)
        if not comparison:
            self.refresh_from_cloud(auto_conflicts=False)
            QMessageBox.information(self, "Sync", "Actualisation… relancez la synchro ensuite.")
            return
        result = comparison.get("result")
        from core.sync_engine import locals_diverge

        if result == CompareResult.EQUAL.value and not locals_diverge(
            comparison.get("local_variants") or []
        ):
            QMessageBox.information(self, "À jour", "Local et Cloud sont déjà synchronisés.")
            return
        self._resolve_conflict(game_id, comparison)

    def _resolve_conflict(self, game_id: str, comparison: dict[str, Any]) -> None:
        # Clé par jeu : évite deux conflits du même jeu ; la boucle auto ouvre un par un
        key = f"conflict:{game_id}"
        if not self._begin_modal(key):
            return
        try:
            name = self._game_display_name(game_id)
            dialog = ConflictDialog(name, comparison, self)
            if dialog.exec() != dialog.DialogCode.Accepted:
                return
            if dialog.decision == SyncDecision.IGNORE:
                return
            self._run_sync_action(
                game_id,
                dialog.decision,
                preferred_local_path=dialog.selected_local_path,
            )
        finally:
            self._end_modal(key)
            self._schedule_pending_update_flush(400)

    def _run_sync_action(
        self,
        game_id: str,
        decision: SyncDecision,
        preferred_local_path: str | None = None,
    ) -> None:
        if game_id in self._syncing_games:
            self.statusBar().showMessage(f"{game_id} : synchronisation déjà en cours")
            return
        self._syncing_games.add(game_id)
        self._render_lists()
        is_single = self.catalog.get("games", {}).get(game_id, {}).get("is_single_file")
        single_flag: bool | None = is_single if isinstance(is_single, bool) else None
        worker = SyncActionWorker(
            self.config,
            game_id,
            decision,
            is_single_file=single_flag,
            preferred_local_path=preferred_local_path,
        )
        self._keep_worker(worker)
        self.statusBar().showMessage(f"Synchronisation de {game_id}…")
        worker.progress.connect(lambda gid, msg: self.statusBar().showMessage(f"{gid}: {msg}"))
        worker.finished_ok.connect(self._on_sync_ok)
        worker.finished_error.connect(self._on_sync_error)
        worker.start()

    def _on_sync_ok(self, game_id: str, action: str) -> None:
        self._syncing_games.discard(game_id)
        labels = {"uploaded": "Upload terminé", "downloaded": "Download terminé", "ignored": "Ignoré"}
        msg = f"{self._game_display_name(game_id)} — {labels.get(action, action)}"
        self.statusBar().showMessage(msg)
        self.tray.showMessage("SlotKeeper", msg, QSystemTrayIcon.MessageIcon.Information, 2500)
        if not self._syncing_games:
            self._schedule_pending_update_flush(400)
        self.refresh_from_cloud(auto_conflicts=False)

    def _on_sync_error(self, game_id: str, error: str) -> None:
        self._syncing_games.discard(game_id)
        self._render_lists()
        if not self._syncing_games:
            self._schedule_pending_update_flush(400)
        QMessageBox.critical(self, f"Erreur — {game_id}", error)

    # ------------------------------------------------------------------ Watcher

    def _on_game_started(self, game_id: str) -> None:
        self.running_games.add(game_id)
        self._render_lists()
        self.statusBar().showMessage(f"Jeu lancé : {self._game_display_name(game_id)}")

    def _comparison_for_local_diverge(
        self,
        game_id: str,
        variants: list,
        newest_meta,
        cloud: dict,
    ) -> dict:
        from core.sync_engine import format_mtime, format_size

        comparison = dict(self.comparisons.get(game_id) or {})
        comparison["local_variants"] = variants
        if "local" not in comparison and newest_meta.exists:
            comparison["local"] = newest_meta.to_dict()
            comparison.setdefault(
                "local_mtime_label", format_mtime(newest_meta.latest_mtime)
            )
            comparison.setdefault(
                "local_size_label", format_size(newest_meta.total_size)
            )
        if "cloud" not in comparison:
            comparison["cloud"] = cloud
        return comparison

    def _align_mirrors_after_close(
        self,
        game_id: str,
        name: str,
        newest_path: str,
        all_paths: list[str],
    ) -> None:
        from core.sync_engine import SyncEngine

        try:
            catalog_flag = self.catalog.get("games", {}).get(game_id, {}).get(
                "is_single_file"
            )
            SyncEngine.sync_all_local_copies(
                newest_path,
                all_paths,
                is_single_file=bool(catalog_flag) if catalog_flag is not None else None,
                keep_local_backup=bool(
                    self.config.app_settings.get("keep_local_backup", True)
                ),
            )
            self.statusBar().showMessage(
                f"Jeu fermé : {name} — miroirs alignés (déjà sync Cloud)"
            )
        except OSError as exc:
            QMessageBox.warning(self, name, f"Alignement des miroirs impossible : {exc}")

    def _on_game_closed(self, game_id: str) -> None:
        from core.sync_engine import (
            collect_local_variants,
            locals_diverge,
            pick_newest_local_save,
        )

        self.running_games.discard(game_id)
        self._render_lists()
        name = self._game_display_name(game_id)

        game = self.config.get_game(game_id)
        all_paths = ConfigManager.game_all_save_paths(game)
        variants = collect_local_variants(all_paths)
        newest_path, newest_meta = pick_newest_local_save(all_paths)
        cloud = (self.comparisons.get(game_id) or {}).get("cloud") or {}
        cloud_sig = str(cloud.get("content_sig") or "")
        local_matches_cloud = bool(
            newest_meta.exists
            and cloud_sig
            and newest_meta.content_sig
            and newest_meta.content_sig == cloud_sig
        )

        if locals_diverge(variants):
            comparison = self._comparison_for_local_diverge(
                game_id, variants, newest_meta, cloud
            )
            self.statusBar().showMessage(f"Jeu fermé : {name} — copies locales différentes")
            self._resolve_conflict(game_id, comparison)
            return

        if local_matches_cloud and len(all_paths) <= 1:
            self.statusBar().showMessage(f"Jeu fermé : {name} (déjà synchronisé)")
            return

        if local_matches_cloud and newest_path and len(all_paths) > 1:
            self._align_mirrors_after_close(game_id, name, newest_path, all_paths)
            return

        self.statusBar().showMessage(f"Jeu fermé — sync Cloud + miroirs : {name}")
        self.tray.showMessage(
            "SlotKeeper",
            f"Sync après fermeture de {name}"
            + (f" (depuis {newest_path})" if newest_path else ""),
            QSystemTrayIcon.MessageIcon.Information,
            2500,
        )
        self._run_sync_action(
            game_id,
            SyncDecision.KEEP_LOCAL,
            preferred_local_path=newest_path,
        )

    def _on_watcher_status(self, game_id: str, state: str) -> None:
        if state == "running":
            self.running_games.add(game_id)
        elif state in {"idle", "closed"}:
            # closed est transitoire ; idle finalise
            if state == "idle":
                self.running_games.discard(game_id)
        self._render_lists()

    # ------------------------------------------------------------------ Tray / Close

    def _hide_to_tray(self, notify: bool = True) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.showMinimized()
            return
        self.hide()
        self.tray.show()
        if notify:
            self.tray.showMessage(
                "SlotKeeper",
                "Toujours actif — ouvrez la flèche ^ en bas à droite de la barre des tâches.",
                QSystemTrayIcon.MessageIcon.Information,
                3000,
            )

    def _show_from_tray(self) -> None:
        self.showNormal()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.activateWindow()
        self.raise_()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self.isVisible():
                self._hide_to_tray(notify=False)
            else:
                self._show_from_tray()

    def _quit_app(self) -> None:
        if self._modal_busy():
            return
        if self._busy_workers():
            if not self._begin_modal("quit"):
                return
            try:
                answer = QMessageBox.question(
                    self,
                    "Quitter",
                    "Une synchronisation est en cours. Quitter quand même ?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
            finally:
                self._end_modal("quit")
        self._quit_requested = True
        self._interrupt_workers()
        if self.watcher is not None:
            self.watcher.stop()
            self.watcher.wait(2000)
        self.tray.hide()
        QApplication.instance().quit()

    def changeEvent(self, event) -> None:  # noqa: N802
        if event.type() == QEvent.Type.WindowStateChange and self.isMinimized():
            if QSystemTrayIcon.isSystemTrayAvailable():
                QTimer.singleShot(0, lambda: self._hide_to_tray(notify=False))
        elif event.type() == QEvent.Type.WindowStateChange and self.isVisible():
            if (
                self._pending_update_info
                and not self._syncing_games
                and not self._modal_busy()
            ):
                info = self._pending_update_info
                self._pending_update_info = None
                QTimer.singleShot(400, lambda: self._start_update_flow(info))
        super().changeEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._quit_requested or not QSystemTrayIcon.isSystemTrayAvailable():
            if self.watcher is not None:
                self.watcher.stop()
            event.accept()
            return
        event.ignore()
        self._hide_to_tray(notify=True)
