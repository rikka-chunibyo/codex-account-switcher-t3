"""Persistent desktop preferences and opt-in expiring reset credits."""
import hashlib
import json
import os
import time
from pathlib import Path

import core

DEFAULTS = dict(percentage=True, period=10080, five=True, language="system",
                auto_reset=False, threshold=0)


def read():
    path = core.ROOT / "preferences.json"
    if not path.exists():
        return DEFAULTS.copy()
    data = json.loads(path.read_text())
    return {k: data[k] if type(data.get(k)) is type(v) else v for k, v in DEFAULTS.items()}


def save(settings):
    core.write(core.ROOT / "preferences.json", json.dumps(settings).encode())


def startup_path():
    return Path(os.getenv("XDG_CONFIG_HOME") or core.HOME / ".config") / "autostart/codex-switcher.desktop"


def startup_enabled():
    path = startup_path()
    return path.exists() and "Hidden=true" not in path.read_text()


def startup(enabled):
    path = startup_path()
    if not enabled:
        path.unlink(missing_ok=True)
        return
    source = Path(os.getenv("XDG_DATA_HOME") or core.HOME / ".local/share") / "applications/codex-switcher.desktop"
    lines = source.read_text().splitlines()
    path.parent.mkdir(exist_ok=True, parents=True)
    core.write(path, "".join(line + (" --tray" if line.startswith("Exec=") else "") + "\n"
                             for line in lines).encode())


def quota(info, period):
    windows = [w for w in (info.get("limits", {}).get(k) for k in ("primary", "secondary"))
               if w and w.get("usedPercent") is not None]
    if not windows:
        return None
    w = next((w for w in windows if w.get("windowDurationMins") == period), windows[-1])
    return w.get("windowDurationMins"), max(0, min(100, 100 - round(w["usedPercent"])))


def log_path():
    return core.ROOT / "resets.json"


def checkpoints(call, key, credits):
    if not credits or not read()["auto_reset"]:
        return None
    path = log_path()
    events = json.loads(path.read_text()) if path.exists() else []
    now = time.time()
    upcoming = []
    for credit in credits:
        expiry = credit.get("expiresAt")
        if (credit.get("status") != "available" or credit.get("resetType") != "codexRateLimits"
                or not expiry or expiry <= now or not credit.get("id")):
            continue
        digest = hashlib.sha256(f"{key}/{credit['id']}".encode()).hexdigest()
        previous = [e for e in events if e["credit"] == digest]
        if previous and previous[-1]["result"] != "nothingToReset":
            continue
        stage = None
        for minutes in (10, 5, 1):
            when = expiry - minutes * 60
            if when > now:
                upcoming.append(when)
            else:
                stage = minutes
        if not stage or any(e["minutes"] == stage for e in previous):
            continue
        event = dict(account=key[:8], credit=digest, expires=expiry, minutes=stage,
                     time=now, result="pending")
        events.append(event)
        events = [e for i, e in enumerate(events) if i >= len(events)-250 or e["expires"] > now]
        def persist():
            core.write(path, json.dumps(events, indent=2).encode())
        # An ambiguous response must never trigger a second spend.
        persist()
        result = call("account/rateLimitResetCredit/consume",
                      {"creditId": credit["id"], "idempotencyKey": f"{digest}-{stage}"}, 3 + len(events))
        event["result"] = result["outcome"]
        persist()
    return min(upcoming, default=None)
