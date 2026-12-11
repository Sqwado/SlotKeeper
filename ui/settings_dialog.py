"""Configuration SFTP et options Windows."""

from __future__ import annotations

from pathlib import Path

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
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.config_manager import ConfigManager
from core.sftp_service import SftpConnectionInfo
from core.windows_integration import is_start_with_windows_enabled, set_start_with_windows
from core.workers import TestConnectionWorker
from ui.i18n import tr
from ui.section import SectionFrame
from ui.switch import SwitchRow


class SettingsDialog(QDialog):
    def __init__(self, config: ConfigManager, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.setMinimumWidth(560)
        self._test_worker: TestConnectionWorker | None = None

        root = QVBoxLayout(self)
        root.setSpacing(16)

        # --- SFTP ---
        self.sftp_box = SectionFrame(parent=self)
        sftp_host = QWidget(self.sftp_box)
        sftp_form = QFormLayout(sftp_host)
        sftp_form.setContentsMargins(0, 0, 0, 0)
        sftp_form.setSpacing(8)

        sftp = config.sftp
        self.host_edit = QLineEdit(sftp.get("host", ""))
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(int(sftp.get("port", 22)))
        self.user_edit = QLineEdit(sftp.get("username", ""))
        self.root_edit = QLineEdit(sftp.get("remote_root", "/saves"))

        key_row = QHBoxLayout()
        self.key_edit = QLineEdit(sftp.get("private_key_path", ""))
        self.browse_key = QPushButton()
        self.browse_key.clicked.connect(self._browse_key)
        key_row.addWidget(self.key_edit, 1)
        key_row.addWidget(self.browse_key)

        self.passphrase_edit = QLineEdit(sftp.get("passphrase", ""))
        self.passphrase_edit.setEchoMode(QLineEdit.EchoMode.Password)

        self._host_label = QLabel()
        self._port_label = QLabel()
        self._user_label = QLabel()
        self._key_label = QLabel()
        self._pass_label = QLabel()
        self._root_label = QLabel()
        self._host_label.setBuddy(self.host_edit)
        self._port_label.setBuddy(self.port_spin)
        self._user_label.setBuddy(self.user_edit)
        self._key_label.setBuddy(self.key_edit)
        self._pass_label.setBuddy(self.passphrase_edit)
        self._root_label.setBuddy(self.root_edit)

        sftp_form.addRow(self._host_label, self.host_edit)
        sftp_form.addRow(self._port_label, self.port_spin)
        sftp_form.addRow(self._user_label, self.user_edit)
        sftp_form.addRow(self._key_label, key_row)
        sftp_form.addRow(self._pass_label, self.passphrase_edit)
        sftp_form.addRow(self._root_label, self.root_edit)

        test_row = QHBoxLayout()
        self.test_btn = QPushButton()
        self.test_btn.setObjectName("primaryButton")
        self.test_btn.clicked.connect(self._test_connection)
        self.test_label = QLabel("")
        self.test_label.setObjectName("mutedLabel")
        self.test_label.setWordWrap(True)
        test_row.addWidget(self.test_btn)
        test_row.addWidget(self.test_label, 1)
        sftp_form.addRow("", test_row)

        self.sftp_box.addWidget(sftp_host)
        root.addWidget(self.sftp_box)

        # --- Profil ---
        self.profile_box = SectionFrame(parent=self)
        profile_host = QWidget(self.profile_box)
        profile_form = QFormLayout(profile_host)
        profile_form.setContentsMargins(0, 0, 0, 0)
        self.active_user_edit = QLineEdit(config.active_user)
        self._active_user_label = QLabel()
        self._active_user_label.setBuddy(self.active_user_edit)
        profile_form.addRow(self._active_user_label, self.active_user_edit)
        self.profile_box.addWidget(profile_host)
        root.addWidget(self.profile_box)

        # --- Apparence ---
        self.appearance_box = SectionFrame(parent=self)
        appearance_host = QWidget(self.appearance_box)
        appearance_form = QFormLayout(appearance_host)
        appearance_form.setContentsMargins(0, 0, 0, 0)
        settings = config.app_settings

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("", "system")
        self.theme_combo.addItem("", "dark")
        self.theme_combo.addItem("", "light")
        theme_pref = str(settings.get("theme", "system")).lower()
        idx = self.theme_combo.findData(theme_pref)
        self.theme_combo.setCurrentIndex(idx if idx >= 0 else 0)

        self.lang_combo = QComboBox()
        self.lang_combo.addItem("", "system")
        self.lang_combo.addItem("", "fr")
        self.lang_combo.addItem("", "en")
        lang_pref = str(settings.get("language", "system")).lower()
        idx = self.lang_combo.findData(lang_pref)
        self.lang_combo.setCurrentIndex(idx if idx >= 0 else 0)

        self._theme_label = QLabel()
        self._lang_label = QLabel()
        self._theme_label.setBuddy(self.theme_combo)
        self._lang_label.setBuddy(self.lang_combo)
        appearance_form.addRow(self._theme_label, self.theme_combo)
        appearance_form.addRow(self._lang_label, self.lang_combo)
        self.appearance_box.addWidget(appearance_host)
        root.addWidget(self.appearance_box)

        # --- App ---
        self.app_box = SectionFrame(parent=self)

        self.start_windows = SwitchRow()
        self.start_windows.setChecked(
            bool(settings.get("start_with_windows", False)) or is_start_with_windows_enabled()
        )

        self.sync_startup = SwitchRow()
        self.sync_startup.setChecked(bool(settings.get("sync_on_app_startup", True)))
        self.check_updates = SwitchRow()
        self.check_updates.setChecked(bool(settings.get("check_updates_on_startup", True)))
        self.keep_backup = SwitchRow()
        self.keep_backup.setChecked(bool(settings.get("keep_local_backup", True)))

        archives_row = QHBoxLayout()
        self.archives_label = QLabel()
        archives_row.addWidget(self.archives_label)
        self.archives_spin = QSpinBox()
        self.archives_spin.setRange(0, 50)
        self.archives_spin.setValue(int(settings.get("max_remote_archives", 5)))
        self.archives_label.setBuddy(self.archives_spin)
        archives_row.addWidget(self.archives_spin)
        archives_row.addStretch(1)

        self.app_box.addWidget(self.start_windows)
        self.app_box.addWidget(self.sync_startup)
        self.app_box.addWidget(self.check_updates)
        self.app_box.addWidget(self.keep_backup)
        self.app_box.addLayout(archives_row)
        root.addWidget(self.app_box)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self._save)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

        self._retranslate()

    def _retranslate(self) -> None:
        self.setWindowTitle(tr("settings.title"))
        self.sftp_box.setTitle(tr("settings.sftp"))
        self._host_label.setText(tr("settings.host"))
        self._port_label.setText(tr("settings.port"))
        self._user_label.setText(tr("settings.user"))
        self._key_label.setText(tr("settings.private_key"))
        self._pass_label.setText(tr("settings.passphrase"))
        self._root_label.setText(tr("settings.remote_root"))
        self.key_edit.setPlaceholderText(tr("settings.key_placeholder"))
        self.browse_key.setText(tr("settings.browse"))
        self.test_btn.setText(tr("settings.test"))

        self.profile_box.setTitle(tr("settings.profile"))
        self._active_user_label.setText(tr("settings.active_user"))
        self.active_user_edit.setPlaceholderText(tr("settings.active_user_ph"))

        self.appearance_box.setTitle(tr("settings.appearance"))
        self._theme_label.setText(tr("settings.theme"))
        self._lang_label.setText(tr("settings.language"))
        self.theme_combo.setItemText(0, tr("settings.theme_system"))
        self.theme_combo.setItemText(1, tr("settings.theme_dark"))
        self.theme_combo.setItemText(2, tr("settings.theme_light"))
        self.lang_combo.setItemText(0, tr("settings.lang_system"))
        self.lang_combo.setItemText(1, tr("settings.lang_fr"))
        self.lang_combo.setItemText(2, tr("settings.lang_en"))

        self.app_box.setTitle(tr("settings.app"))
        self.start_windows.setText(tr("settings.start_windows"))
        # Aide en bulle (tooltip Windows), plus de paragraphe dans la zone
        tip = f"{tr('settings.start_windows_tip')}\n\n{tr('settings.tray_hint')}"
        self.start_windows.setToolTip(tip)
        self.sync_startup.setText(tr("settings.sync_startup"))
        self.check_updates.setText(tr("settings.check_updates"))
        self.keep_backup.setText(tr("settings.keep_backup"))
        self.archives_label.setText(tr("settings.archives"))

        save_btn = self.buttons.button(QDialogButtonBox.StandardButton.Save)
        cancel_btn = self.buttons.button(QDialogButtonBox.StandardButton.Cancel)
        if save_btn:
            save_btn.setText(tr("settings.save"))
        if cancel_btn:
            cancel_btn.setText(tr("settings.cancel"))

    def _browse_key(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("settings.select_key"),
            str(Path.home()),
            tr("settings.all_files"),
        )
        if path:
            self.key_edit.setText(path)

    def _connection_info(self) -> SftpConnectionInfo:
        return SftpConnectionInfo(
            host=self.host_edit.text().strip(),
            port=int(self.port_spin.value()),
            username=self.user_edit.text().strip(),
            private_key_path=self.key_edit.text().strip(),
            passphrase=self.passphrase_edit.text(),
            remote_root=self.root_edit.text().strip() or "/saves",
        )

    def _test_connection(self) -> None:
        if self._test_worker is not None and self._test_worker.isRunning():
            return
        info = self._connection_info()
        if not info.host or not info.username or not info.private_key_path:
            QMessageBox.warning(self, tr("settings.test_title"), tr("settings.test_need"))
            return
        self.test_btn.setEnabled(False)
        self.test_label.setText(tr("settings.test_running"))
        self._test_worker = TestConnectionWorker(info)
        self._test_worker.finished_ok.connect(self._on_test_ok)
        self._test_worker.finished_error.connect(self._on_test_error)
        self._test_worker.start()

    def _on_test_ok(self, message: str) -> None:
        self.test_btn.setEnabled(True)
        self.test_label.setText(message)
        self.test_label.setStyleSheet("color: #3DDC97;")

    def _on_test_error(self, message: str) -> None:
        self.test_btn.setEnabled(True)
        self.test_label.setText(tr("settings.test_fail", msg=message))
        self.test_label.setStyleSheet("color: #F07178;")

    def _save(self) -> None:
        user = self.active_user_edit.text().strip()
        if not user:
            QMessageBox.warning(self, tr("settings.validation"), tr("settings.validation_user"))
            return

        info = self._connection_info()
        self.config.update_sftp(
            host=info.host,
            port=info.port,
            username=info.username,
            private_key_path=info.private_key_path,
            passphrase=info.passphrase,
            remote_root=info.remote_root,
        )
        self.config.active_user = user
        self.config.ensure_user(user)

        start_with_windows = self.start_windows.isChecked()

        try:
            command = set_start_with_windows(start_with_windows)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(
                self,
                tr("settings.win_start_title"),
                tr("settings.win_start_fail", exc=exc),
            )
            command = None
        else:
            if start_with_windows and command:
                QMessageBox.information(
                    self,
                    tr("settings.win_start_title"),
                    tr("settings.win_start_ok", command=command),
                )

        self.config.update_app_settings(
            start_with_windows=start_with_windows,
            start_minimized_to_tray=False,
            sync_on_app_startup=self.sync_startup.isChecked(),
            check_updates_on_startup=self.check_updates.isChecked(),
            keep_local_backup=self.keep_backup.isChecked(),
            max_remote_archives=int(self.archives_spin.value()),
            theme=str(self.theme_combo.currentData() or "system"),
            language=str(self.lang_combo.currentData() or "system"),
        )
        self.accept()
