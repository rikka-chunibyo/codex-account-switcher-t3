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
            window.timer.stop()
            window.hide()
            window.tray.hide()


if __name__ == "__main__":
    unittest.main()
