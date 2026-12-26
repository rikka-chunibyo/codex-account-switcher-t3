#!/usr/bin/python3
import fcntl
import os
import sys
import time
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QSystemTrayIcon,
    QVBoxLayout, QWidget, QLineEdit, QSplitter,
)
import core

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


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.resize(870, 540)
        self.info = {}
        self.busy = False
        self.tray = QSystemTrayIcon(QApplication.windowIcon(), self)
        self.menu = QMenu(self)
        self.menu.addAction("Manage accounts", self.open)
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
        self.setCentralWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(20, 16, 20, 14)
        top = QHBoxLayout()
        layout.addLayout(top)
        label(top, "Accounts", "font-size:23px; font-weight:600")
        top.addStretch()
        self.register = button(top, "Save current login", lambda: self.start(lambda: core.register(core.LIVE)))
        self.add = button(top, "+ Add account", lambda: self.start(core.login, "Complete sign-in in your browser…"))
        self.update_all = button(top, "Refresh all", self.start)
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
        self.reload()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.start)
        self.timer.start(300000)
        self.start()

    def activate(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.open()

    def open(self):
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
        status = "Active" if key == self.active else "Saved"
        if info.get("error"):
            status += "  ·  Check login"
        elif info.get("plan"):
            status += "  ·  " + info["plan"].title()
        item.setText(self.names[key] + "\n" + status)

    def details(self, *_):
        key = self.key()
        self.name.setText(self.names.get(key, "Connect your first account"))
        self.plan.setText("Save the current Codex login or add an account in your browser.")
        self.note.setVisible(bool(key))
        self.note.setEnabled(not self.busy)
        if key:
            info = self.info.get(key, {})
            self.plan.setText(("Active" if key == self.active else "Saved") + "   ·   " +
                              (info.get("plan") or "Plan unavailable").title() + "   ·   " + key[:8])
            path = core.ROOT / key / "note"
            if not self.note.hasFocus():
                self.note.setText(path.read_text() if path.exists() else "")
                self.note.setProperty("profile", key)
            self.health.setText(info.get("error") or ("Login verified" if info else "Waiting for first check"))
            self.timestamps.setText(f"Last verified   {stamp(info.get('checked'))}\nAuth refreshed   {stamp(info.get('last'))}")
        else:
            self.health.setText("Keep the tray app running to check all saved accounts every five minutes.")
            self.timestamps.clear()
        limits = self.info.get(key, {}).get("limits", {})
        for (caption, bar), field in zip(self.meters, ("primary", "secondary")):
            window = limits.get(field) or {}
            used = window.get("usedPercent")
            caption.setVisible(used is not None)
            bar.setVisible(used is not None)
            if used is not None:
                minutes = window.get("windowDurationMins")
                period = {300: "5 hours", 10080: "Weekly"}.get(minutes, f"{minutes} min" if minutes else field.title())
                left = max(0, 100 - round(used))
                caption.setText(f"{period}    {left}% left     ·     Resets {stamp(window.get('resetsAt'))}")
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
        self.status.setText(message)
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
            self.tray.showMessage("Codex account needs attention", self.names.get(key, "") + "\n" + info["error"])
        self.info[key] = info
        for i in range(self.accounts.count()):
            self.decorate(self.accounts.item(i))
        self.details()

    def done(self):
        self.busy = False
        self.reload()
        for control in (self.add, self.register, self.update_all, self.refresh_action, self.quit_action):
            control.setEnabled(True)
        errors = sum("error" in self.info.get(k, {}) for k in self.names)
        summary = f"{len(self.names)} saved   ·   {errors} need attention   ·   Checks every 5 minutes"
        self.status.setText(summary)
        self.tray.setToolTip(TITLE + "\n" + self.names.get(self.active, "No saved login active") + "\n" + summary)

    def switch(self):
        key = self.key()
        if QMessageBox.question(self, TITLE, f"Switch local Codex to {self.names[key]}?\n"
                                "The current login will be saved. Existing clients may need a restart.") == QMessageBox.StandardButton.Yes:
            self.start(lambda: core.switch(key), "Checking T3 and switching…")

    def forget(self):
        key = self.key()
        if QMessageBox.question(self, TITLE, f"Delete the saved login and notes for {self.names[key]}?") == QMessageBox.StandardButton.Yes:
            self.start(lambda: core.forget(key))

    def relogin(self):
        key = self.key()
        if key == self.active:
            QMessageBox.information(self, TITLE, "Run codex login in a terminal for the active account, then click Save current login.")
            return
        self.start(lambda: core.login(key), "Complete sign-in in your browser…")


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
    if "--tray" not in sys.argv or not QSystemTrayIcon.isSystemTrayAvailable():
        window.open()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
