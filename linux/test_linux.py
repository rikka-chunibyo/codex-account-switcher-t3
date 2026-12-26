import json
import os
import sqlite3
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import core
import preferences as prefs
from probe import setup


class Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        for p in (patch.multiple(core, HOME=home, ROOT=home / "saved", LIVE=home / "active"),
                  patch.dict(os.environ, T3CODE_HOME=str(home / ".t3"))):
            p.start()
            self.addCleanup(p.stop)
        core.private(core.ROOT)
        setup(core.LIVE, "ada")
        self.ada = core.register(core.LIVE)
        setup(home / "tmp", "grace")
        self.grace = core.register(home / "tmp")

    def test_switch_and_rollback(self):
        before = core.live()
        with patch.object(core, "check", side_effect=[{}, core.Problem("failed")]):
            with self.assertRaises(core.Problem):
                core.switch(self.grace)
        self.assertEqual(core.live(), before)
        with patch.object(core, "check"):
            core.switch(self.grace)
        self.assertEqual(core.live()[0], self.grace)
        self.assertEqual(core.identity(core.ROOT / self.ada)[2], before[2])
        self.assertEqual((core.LIVE / "auth.json").stat().st_mode & 0o777, 0o600)

    def test_guard(self):
        state = core.HOME / ".t3/userdata"
        state.mkdir(parents=True)
        (state / "server-runtime.json").write_text(json.dumps({"pid": os.getpid()}))
        with self.assertRaises(core.Problem):
            core.ensure_idle()
        db = sqlite3.connect(state / "statev2.sqlite")
        self.addCleanup(db.close)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE orchestration_v2_projection_runs(status)")
        db.execute("INSERT INTO orchestration_v2_projection_runs VALUES ('waiting')")
        db.commit()
        with self.assertRaises(core.Problem):
            core.switch(self.grace)
        db.execute("UPDATE orchestration_v2_projection_runs SET status='completed'")
        db.commit()
        core.ensure_idle()

    def test_refresh(self):
        calls = []
        @contextmanager
        def fake(home):
            def rpc(method, params, rid):
                if rid == 1:
                    calls.append((home, params["refreshToken"]))
                    if home == core.LIVE:
                        raise core.Problem("offline")
                    path = home / "auth.json"
                    obj = json.loads(path.read_bytes())
                    obj["last_refresh"] = core.dt.datetime.now(core.dt.UTC).isoformat()
                    core.write(path, json.dumps(obj).encode())
                    return {"account": {"email": "grace@example.org", "planType": "plus"}}
                return {"rateLimits": {"primary": {"usedPercent": 13}}}
            yield rpc
        results = {}
        with patch.object(core, "server", fake):
            core.refresh(results.__setitem__)
            core.refresh(results.__setitem__)
        self.assertIn((core.LIVE, True), calls)
        self.assertNotIn((core.ROOT / self.ada, True), calls)
        self.assertIn((core.ROOT / self.grace, True), calls)
        self.assertIn((core.ROOT / self.grace, False), calls)
        self.assertEqual(results[self.ada]["error"], "offline")
        self.assertEqual(results[self.grace]["plan"], "plus")

    def test_autostart(self):
        with patch.dict(os.environ, XDG_DATA_HOME=str(core.HOME), XDG_CONFIG_HOME=str(core.HOME)):
            source = core.HOME / "applications/codex-switcher.desktop"
            source.parent.mkdir()
            source.write_text('[Desktop Entry]\nExec="/home/test/Codex Switcher"\n')
            prefs.startup(True)
            self.assertTrue(prefs.startup_enabled())
            self.assertIn('" --tray', prefs.startup_path().read_text())
            prefs.startup(False)
            self.assertFalse(prefs.startup_enabled())
            self.assertTrue(source.exists())

    def test_quota(self):
        info = {"limits": {"primary": {"usedPercent": 98, "windowDurationMins": 300},
                           "secondary": {"usedPercent": 30, "windowDurationMins": 10080}}}
        self.assertEqual(prefs.quota(info, 300), (300, 2))
        self.assertEqual(prefs.quota(info, 10080), (10080, 70))

    def test_reset_checkpoints(self):
        credit = dict(id="sample", status="available", resetType="codexRateLimits", expiresAt=2000)
        calls = []
        def consume(method, params, rid):
            calls.append(params["idempotencyKey"])
            return {"outcome": "nothingToReset" if len(calls) == 1 else "reset"}
        def checkpoint(at):
            with patch("time.time", return_value=at):
                return prefs.checkpoints(consume, self.ada, [credit])
        self.assertIsNone(checkpoint(1401))
        self.assertFalse(calls)
        prefs.save(dict(prefs.DEFAULTS, auto_reset=True))
        self.assertEqual(checkpoint(1000), 1400)
        self.assertEqual(checkpoint(1401), 1700)
        checkpoint(1500)
        self.assertEqual(len(calls), 1)
        checkpoint(1701)
        checkpoint(1941)
        self.assertEqual(len(set(calls)), 2)
        self.assertEqual(len(calls), 2)

    def test_ambiguous_reset_is_not_repeated(self):
        prefs.save(dict(prefs.DEFAULTS, auto_reset=True))
        credit = dict(id="sample", status="available", resetType="codexRateLimits", expiresAt=2000)
        with patch("time.time", return_value=1400), self.assertRaises(TimeoutError):
            prefs.checkpoints(lambda *_: (_ for _ in ()).throw(TimeoutError()), self.ada, [credit])
        with patch("time.time", return_value=1950):
            prefs.checkpoints(lambda *_: self.fail("repeated reset"), self.ada, [credit])

    def test_isolated_login(self):
        before = core.live()
        for device in (True, False):
            home = core.HOME / ("device" if device else "browser")
            home.mkdir()
            @contextmanager
            def fake(path, cancelled):
                self.assertEqual(path, home)
                def call(method, params, rid):
                    if method == "account/login/start":
                        self.assertEqual(params["type"], "chatgptDeviceCode" if device else "chatgpt")
                        return dict(loginId="fixture", verificationUrl="https://auth.openai.com/codex/device",
                                    userCode="SAMPLE", authUrl="https://auth.openai.com/test")
                    self.assertEqual((method, params), ("account/login/completed", {"loginId": "fixture"}))
                    setup(path, "grace")
                    return dict(success=True)
                yield call
            prompts = []
            with patch.object(core, "server", fake):
                core.login(home, device, lambda *args: prompts.append(args), lambda: False)
            self.assertEqual(prompts[0][1], "SAMPLE" if device else "")
            with self.assertRaises(core.Problem):
                core.register(home, self.ada)
            self.assertEqual(core.register(home, self.grace), self.grace)
            self.assertEqual(core.live(), before)

    def test_device_transport(self):
        home = core.HOME / "session"
        home.mkdir()
        cli = home / "codex"
        cli.write_text("""#!/usr/bin/python3
import json, sys
from pathlib import Path
for line in sys.stdin:
    msg = json.loads(line)
    if msg["method"] == "initialize":
        print(json.dumps(dict(id=0, result={})), flush=True)
    if msg["method"] == "account/login/start":
        for login in ("other", "right"):
            print(json.dumps(dict(method="account/login/completed",
                                  params=dict(loginId=login, success=login=="right"))), flush=True)
        print(json.dumps(dict(id=1, result=dict(loginId="right"))), flush=True)
    if msg["method"] == "account/login/cancel":
        Path("cancelled").write_text(msg["params"]["loginId"])
""")
        cli.chmod(0o700)
        with patch.dict(os.environ, PATH=str(home)):
            with core.server(home, lambda: False) as call:
                start = call("account/login/start", {}, 1)
                self.assertTrue(call("account/login/completed", start, None)["success"])
            stop = False
            with core.server(home, lambda: stop) as call:
                stop = True
                with self.assertRaises(core.Problem):
                    call("account/login/completed", {"loginId": "cancel-me"}, None)
        self.assertEqual((home / "cancelled").read_text(), "cancel-me")

    def test_ui(self):
        import app
        qt = app.QApplication.instance() or app.QApplication([])
        qt.setWindowIcon(app.QIcon(str(Path(app.__file__).with_name("switcher.svg"))))
        def report(send):
            for key in (self.ada, self.grace):
                send(key, dict(plan="plus", checked=time.time(), limits={
                    "primary": dict(usedPercent=12, windowDurationMins=300)}))
        with patch.object(core, "refresh", report):
            window = app.Window()
            window.show()
            self.assertTrue(window.worker.wait(5000))
            qt.processEvents()
            self.assertEqual(window.accounts.count(), 2)
            self.assertEqual(window.key(), self.ada)
            self.assertEqual(window.meters[0][1].value(), 88)
            self.assertFalse(window.use.isEnabled())
            window.accounts.setCurrentRow(1 - window.accounts.currentRow())
            self.assertTrue(window.use.isEnabled())
            from PyQt6.QtWidgets import QCheckBox, QComboBox
            def pending_login(home, device, show, cancelled):
                show("https://auth.openai.com/codex/device", "SAMPLE")
                while not cancelled():
                    time.sleep(0.01)
            with patch.object(core, "login", pending_login):
                dialog = app.LoginDialog(window, core.HOME, self.grace)
                dialog.device.click()
                for _ in range(100):
                    qt.processEvents()
                    if dialog.code.text():
                        break
                    time.sleep(0.01)
                self.assertEqual(dialog.code.text(), "SAMPLE")
                window.start()
                self.assertTrue(window.worker.wait(5000))
                qt.processEvents()
                self.assertTrue(dialog.job.isRunning())
                dialog.cancel.click()
                self.assertTrue(dialog.job.wait(5000))
                qt.processEvents()
                self.assertTrue(dialog.cancelled)
            window.settings_button.click()
            self.assertEqual(window.pages.currentIndex(), 1)
            page = window.pages.currentWidget()
            page.findChild(QCheckBox, "five").click()
            self.assertTrue(window.meters[0][1].isHidden())
            page.findChild(QComboBox, "threshold").setCurrentIndex(10)
            page.findChild(QComboBox, "language").setCurrentIndex(3)
            qt.processEvents()
            self.assertEqual(window.settings_button.text(), "Impostazioni")
            self.assertEqual(prefs.read()["threshold"], 10)
            self.assertFalse(prefs.read()["five"])
            with patch.object(window.tray, "showMessage") as message:
                for used in (90, 91):
                    window.result(self.ada, {"limits": {"primary": {
                        "windowDurationMins": 300, "usedPercent": used}}})
                message.assert_called_once()
            window.timer.stop()
            window.hide()
            window.tray.hide()


if __name__ == "__main__":
    unittest.main()
