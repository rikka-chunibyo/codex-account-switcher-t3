#!/usr/bin/python3
import fcntl
import os
import sys
import time
import tempfile
from pathlib import Path

from PyQt6.QtCore import Qt, QUrl, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon, QDesktopServices
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (
    QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QSystemTrayIcon,
    QVBoxLayout, QWidget, QLineEdit, QSplitter, QStackedWidget,
)
import core
import preferences as prefs
import settings_ui

TITLE = "Codex Account Switcher"


def stamp(value):
    return time.strftime("%b %d, %H:%M", time.localtime(value)) if value else "—"


class Worker(QThread):
    result = pyqtSignal(str, dict)
    failure = pyqtSignal(str)
    changed = pyqtSignal()

    def __init__(self, action):
        super().__init__()
        self.action = action

    def run(self):
        try:
            if self.action:
                self.action()
                self.changed.emit()
            core.refresh(self.result.emit)
        except Exception as exc:
            self.failure.emit(core.error_text(exc))


def button(layout, text, handler):
    b = QPushButton(text)
    b.clicked.connect(handler)
    layout.addWidget(b)
    return b


def label(layout, text="", style=""):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setWordWrap(True)
    w.setStyleSheet(style)
    layout.addWidget(w)
    return w


class SignIn(QThread):
    prompt = pyqtSignal(str, str)

    def __init__(self, home, device):
        super().__init__()
        self.home = home
        self.device = device
        self.error = None

    def run(self):
        try:
            core.login(self.home, self.device, self.prompt.emit, self.isInterruptionRequested)
        except Exception:
            self.error = "Sign-in failed or expired. Try again."


class LoginDialog(QDialog):
    def __init__(self, window, home, expected):
        super().__init__(window)
        self.t = window.t
        self.home = home
        self.job = None
        self.cancelled = False
        self.setWindowTitle(self.t("Sign in again" if expected else "+ Add account"))
        self.setMinimumWidth(420)
        self.panel = QVBoxLayout(self)
        self.panel.setContentsMargins(22, 20, 22, 20)
        if expected:
            label(self.panel, window.names[expected])
        self.hint = label(self.panel, self.t("Choose how to sign in"), "font-size:17px;font-weight:600")
        self.web = button(self.panel, self.t("Continue in browser"), lambda: self.begin(False))
        self.device = button(self.panel, self.t("Use device code"), lambda: self.begin(True))
        self.link = button(self.panel, "", self.open_url)
        self.code = label(self.panel, "", "font-size:24px;font-weight:600")
        self.code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.copy_url = button(self.panel, self.t("Copy link"), lambda: QApplication.clipboard().setText(self.url))
        self.copy_code = button(self.panel, self.t("Copy code"), lambda: QApplication.clipboard().setText(self.code.text()))
        for widget in (self.link, self.code, self.copy_url, self.copy_code):
            widget.hide()
        self.cancel = button(self.panel, self.t("Cancel"), self.reject)

    def begin(self, device):
        self.device.hide()
        self.web.hide()
        self.hint.setText(self.t("Starting sign-in…"))
        self.job = SignIn(self.home, device)
        self.job.prompt.connect(self.present)
        self.job.finished.connect(self.finish)
        self.job.start()

    def present(self, url, code):
        if self.cancelled:
            return
        self.url = url
        self.link.show()
        if code:
            self.hint.setText(self.t("Open this link on any device and enter the code."))
            self.link.setText(url)
            self.code.setText(code)
            for widget in (self.code, self.copy_url, self.copy_code):
                widget.show()
        else:
            self.hint.setText(self.t("Complete sign-in in your browser…"))
            self.link.setText(self.t("Continue in browser"))
            self.open_url()

    def open_url(self):
        QDesktopServices.openUrl(QUrl(self.url))

    def reject(self):
        self.cancelled = True
        if self.job and self.job.isRunning():
            self.cancel.setEnabled(False)
            self.job.requestInterruption()
        else:
            super().reject()

    def finish(self):
        if self.cancelled:
            super().reject()
        elif self.job.error:
            QMessageBox.warning(self, TITLE, self.t(self.job.error))
            super().reject()
        else:
            self.accept()


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.resize(870, 540)
        self.options = prefs.read()
        self.info = {}
        self.login_pending = False
        self.busy = False
        self.tray = QSystemTrayIcon(QApplication.windowIcon(), self)
        self.menu = QMenu(self)
        self.manage = self.menu.addAction("Manage accounts", self.open)
        self.settings_action = self.menu.addAction("Settings", self.show_settings)
        self.refresh_action = self.menu.addAction("Refresh all", self.start)
        self.menu.addSeparator()
        self.quit_action = self.menu.addAction("Quit", QApplication.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.activate)
        self.tray.show()
        self.setStyleSheet("""
            QPushButton {padding: 7px 12px}
            QListWidget {border: 0; background: transparent}
            QListWidget::item {padding: 11px 7px; border-radius: 6px}
            QListWidget::item:selected {background: palette(highlight); color: palette(highlighted-text)}
            QProgressBar {height: 9px; border-radius: 4px; background: palette(midlight)}
            QProgressBar::chunk {background: palette(highlight); border-radius: 4px}
            QLineEdit {padding: 6px}
        """)
        body = QWidget()
        self.pages = QStackedWidget()
        self.setCentralWidget(self.pages)
        self.pages.addWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(20, 16, 20, 14)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.heading = label(top, "Accounts", "font-size:23px; font-weight:600")
        top.addStretch()
        self.register = button(top, "Save current login", lambda: self.start(lambda: core.register(core.LIVE)))
        self.add = button(top, "+ Add account", lambda: self.choose_login())
        self.update_all = button(top, "Refresh all", self.start)
        self.settings_button = button(top, "Settings", self.show_settings)
        split = QSplitter()
        layout.addWidget(split, 1)
        self.accounts = QListWidget()
        self.accounts.setMinimumWidth(235)
        self.accounts.currentRowChanged.connect(self.details)
        split.addWidget(self.accounts)
        self.card = QFrame()
        self.card.setFrameShape(QFrame.Shape.StyledPanel)
        split.addWidget(self.card)
        split.setStretchFactor(1, 1)
        panel = QVBoxLayout(self.card)
        panel.setContentsMargins(22, 18, 22, 18)
        self.name = label(panel, "", "font-size:19px; font-weight:600")
        self.plan = label(panel)
        self.note = QLineEdit()
        self.note.setPlaceholderText("Add a note or nickname")
        self.note.editingFinished.connect(self.save_note)
        panel.addWidget(self.note)
        panel.addSpacing(9)
        self.meters = []
        for i in range(2):
            caption = label(panel)
            meter = QProgressBar()
            meter.setTextVisible(False)
            panel.addWidget(meter)
            self.meters.append((caption, meter))
        panel.addStretch()
        self.health = label(panel)
        self.timestamps = label(panel)
        panel.addSpacing(10)
        row = QHBoxLayout()
        panel.addLayout(row)
        self.remove = button(row, "Remove", self.forget)
        row.addStretch()
        self.signin = button(row, "Sign in again", self.relogin)
        self.use = button(row, "Switch account", self.switch)
        self.use.setDefault(True)
        self.status = label(layout)
        self.translate_ui()
        self.reload()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.start)
        self.timer.start(300000)
        self.start()

    def t(self, text):
        return settings_ui.translate(self.options["language"], text)

    def translate_ui(self):
        for widget, text in ((self.heading, "Accounts"), (self.settings_button, "Settings"),
                             (self.settings_action, "Settings"), (self.manage, "Manage accounts"),
                             (self.register, "Save current login"), (self.add, "+ Add account"),
                             (self.update_all, "Refresh all"), (self.refresh_action, "Refresh all"),
                             (self.quit_action, "Quit"), (self.remove, "Remove"),
                             (self.signin, "Sign in again"), (self.use, "Switch account")):
            widget.setText(self.t(text))
        self.note.setPlaceholderText(self.t("Add a note or nickname"))
        old = self.pages.widget(1)
        self.pages.addWidget(settings_ui.page(self))
        if old:
            self.pages.removeWidget(old)
            old.deleteLater()
            self.pages.setCurrentIndex(1)

    def show_settings(self):
        self.open()
        self.pages.setCurrentIndex(1)

    def setting(self, key, value):
        try:
            if key == "startup":
                prefs.startup(value)
                return
            options = dict(self.options, **{key: value})
            prefs.save(options)
            self.options = options
        except OSError as exc:
            self.translate_ui()
            QMessageBox.warning(self, TITLE, str(exc))
            return
        if key == "language":
            self.translate_ui()
        self.reload()
        self.summary()
        if key == "auto_reset" and value:
            self.start()

    def activate(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.open()

    def open(self):
        self.pages.setCurrentIndex(0)
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.hide()
            event.ignore()
        elif self.busy:
            event.ignore()
        else:
            QApplication.quit()

    def key(self):
        item = self.accounts.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def reload(self):
        selected = self.key()
        self.accounts.blockSignals(True)
        self.accounts.clear()
        self.names = {}
        try:
            active = core.live()
            self.active = active[0] if active else None
        except Exception:
            self.active = None
        for profile in core.profiles():
            key = profile.name
            self.names[key] = (profile / "email").read_text()
            item = QListWidgetItem(self.accounts)
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.decorate(item)
            if key == selected or (not selected and key == self.active):
                self.accounts.setCurrentItem(item)
        if not self.key():
            self.accounts.setCurrentRow(0)
        self.accounts.blockSignals(False)
        self.details()

    def decorate(self, item):
        key = item.data(Qt.ItemDataRole.UserRole)
        info = self.info.get(key, {})
        status = self.t("Active" if key == self.active else "Saved")
        if info.get("error"):
            status += "  ·  " + self.t("Check login")
        elif info.get("plan"):
            status += "  ·  " + info["plan"].title()
        item.setText(self.names[key] + "\n" + status)

    def details(self, *_):
        key = self.key()
        self.name.setText(self.names.get(key, self.t("Connect your first account")))
        self.plan.setText(self.t("Save the current Codex login or add an account in your browser."))
        self.note.setVisible(bool(key))
        self.note.setEnabled(not self.busy)
        if key:
            info = self.info.get(key, {})
            self.plan.setText((self.t("Active" if key == self.active else "Saved")) + "   ·   " +
                              (info.get("plan") or self.t("Plan unavailable")).title() + "   ·   " + key[:8])
            if info.get("credits") is not None:
                self.plan.setText(self.plan.text() + "   ·   " + self.t("Reset credits") + " " + str(info["credits"]))
            path = core.ROOT / key / "note"
            if not self.note.hasFocus():
                self.note.setText(path.read_text() if path.exists() else "")
                self.note.setProperty("profile", key)
            self.health.setText(info.get("error") or (self.t("Login verified") if info else self.t("Waiting for first check")))
            self.timestamps.setText(f"{self.t('Last verified')}   {stamp(info.get('checked'))}\n{self.t('Auth refreshed')}   {stamp(info.get('last'))}")
        else:
            self.health.setText(self.t("Keep the tray app running to check all saved accounts every five minutes."))
            self.timestamps.clear()
        limits = self.info.get(key, {}).get("limits", {})
        for (caption, bar), field in zip(self.meters, ("primary", "secondary")):
            window = limits.get(field) or {}
            used = window.get("usedPercent")
            if not self.options["five"] and window.get("windowDurationMins") == 300:
                used = None
            caption.setVisible(used is not None)
            bar.setVisible(used is not None)
            if used is not None:
                minutes = window.get("windowDurationMins")
                period = {300: "5 hours", 10080: "Weekly"}.get(minutes, f"{minutes} min" if minutes else field.title())
                left = max(0, 100 - round(used))
                caption.setText(self.t(period) + "    " + self.t("{0}% left").format(left) +
                                "     ·     " + self.t("Resets") + " " + stamp(window.get("resetsAt")))
                bar.setValue(left)
        self.signin.setEnabled(bool(key) and not self.busy)
        for b in (self.remove, self.use):
            b.setEnabled(bool(key) and key != self.active and not self.busy)

    def save_note(self):
        key = self.note.property("profile")
        if key and (core.ROOT / key).is_dir():
            core.write(core.ROOT / key / "note", self.note.text().encode())

    def start(self, action=None, message="Checking all accounts…"):
        if self.busy:
            return
        self.busy = True
        self.status.setText(self.t(message))
        for control in (self.add, self.register, self.update_all, self.refresh_action, self.quit_action):
            control.setEnabled(False)
        self.details()
        self.worker = Worker(action)
        self.worker.changed.connect(self.reload)
        self.worker.failure.connect(self.failed)
        self.worker.result.connect(self.result)
        self.worker.finished.connect(self.done)
        self.worker.start()

    def failed(self, message):
        self.open()
        QMessageBox.warning(self, TITLE, message)

    def result(self, key, info):
        if info.get("error") and info["error"] != self.info.get(key, {}).get("error"):
            self.tray.showMessage(self.t("Codex account needs attention"), self.names.get(key, "") + "\n" + info["error"])
        period = self.options["period"]
        old = prefs.quota(self.info.get(key, {}), period)
        new = prefs.quota(info, period)
        threshold = self.options["threshold"]
        if (threshold and key == self.active and old and new and old[0] == new[0]
                and old[1] > threshold >= new[1]):
            self.tray.showMessage(self.t("Low quota"), self.names[key] + " · " + self.t("{0}% left").format(new[1]))
        self.info[key] = info
        for i in range(self.accounts.count()):
            self.decorate(self.accounts.item(i))
        self.details()

    def done(self):
        self.busy = False
        self.reload()
        for control in (self.add, self.register, self.update_all, self.refresh_action, self.quit_action):
            control.setEnabled(True)
        self.quit_action.setEnabled(not self.login_pending)
        self.summary()
        due = [self.info[key]["checkpoint"] for key in self.names if self.info.get(key, {}).get("checkpoint")]
        delay = min(300, min(due) - time.time()) if due and self.options["auto_reset"] else 300
        self.timer.start(max(1000, int(delay * 1000) + 1))

    def summary(self):
        value = prefs.quota(self.info.get(self.active, {}), self.options["period"])
        enabled = self.options["percentage"] and value
        self.tray.setIcon(settings_ui.tray_icon(value[1]) if enabled else QApplication.windowIcon())
        errors = sum("error" in self.info.get(k, {}) for k in self.names)
        summary = self.t("{0} saved   ·   {1} need attention   ·   Checks every 5 minutes").format(len(self.names), errors)
        self.status.setText(summary)
        title = self.names.get(self.active, self.t("No saved login active"))
        if enabled:
            title += " · " + self.t("{0}% left").format(value[1])
        self.tray.setToolTip(TITLE + "\n" + title + "\n" + summary)

    def switch(self):
        key = self.key()
        if QMessageBox.question(self, TITLE, self.t("Switch local Codex to {0}?").format(self.names[key]) + "\n" +
                                self.t("The current login will be saved. Existing clients may need a restart.")) == QMessageBox.StandardButton.Yes:
            self.start(lambda: core.switch(key), "Checking T3 and switching…")

    def forget(self):
        key = self.key()
        if QMessageBox.question(self, TITLE, self.t("Delete the saved login and notes for {0}?").format(self.names[key])) == QMessageBox.StandardButton.Yes:
            self.start(lambda: core.forget(key))

    def relogin(self):
        key = self.key()
        if key == self.active:
            QMessageBox.information(self, TITLE, self.t("Run codex login in a terminal for the active account, then click Save current login."))
            return
        self.choose_login(key)

    def choose_login(self, expected=None):
        if self.login_pending or self.busy:
            return
        self.login_pending = True
        self.quit_action.setEnabled(False)
        tmp = tempfile.TemporaryDirectory(dir=core.ROOT)
        dialog = LoginDialog(self, Path(tmp.name), expected)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        if not accepted:
            tmp.cleanup()
            self.login_pending = False
            self.quit_action.setEnabled(not self.busy)
            return

        def save():
            with tmp as home:
                core.register(Path(home), expected)

        # Serialize profile replacement with periodic token rotation.
        def commit():
            if self.busy:
                QTimer.singleShot(100, commit)
                return
            self.login_pending = False
            self.start(save)
        commit()


def main():
    os.umask(0o077)
    core.private(core.ROOT)
    app = QApplication(sys.argv)
    app.setApplicationName(TITLE)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("switcher.svg"))))
    socket = str(core.ROOT / "ui.sock")
    lock = (core.ROOT / "ui.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        if "--tray" in sys.argv:
            return
        client = QLocalSocket()
        client.connectToServer(socket)
        client.waitForConnected(500)
        return
    server = QLocalServer()
    QLocalServer.removeServer(socket)
    if not server.listen(socket):
        sys.exit("Cannot start the account manager.")
    window = Window()
    def restore():
        server.nextPendingConnection().deleteLater()
        window.open()
    server.newConnection.connect(restore)
    if "--tray" not in sys.argv:
        window.open()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
