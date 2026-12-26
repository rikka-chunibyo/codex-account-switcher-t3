"""Linux file-backed Codex accounts. Only Codex communicates with the service."""
import base64
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import selectors
import shutil
import sqlite3
import subprocess
import tempfile
import time
import tomllib
from contextlib import contextmanager

HOME = Path.home()
ROOT = Path(os.getenv("XDG_DATA_HOME", HOME / ".local/share")) / "codex-switcher"
LIVE = Path(os.getenv("CODEX_HOME", HOME / ".codex")).expanduser()
DAY = 86400


class Problem(Exception):
    pass


def private(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)
    return path


def write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def identity(home):
    try:
        raw = (home / "auth.json").read_bytes()
        auth = json.loads(raw)
        tokens = auth["tokens"]
        if not tokens.get("refresh_token") or auth.get("OPENAI_API_KEY"):
            raise ValueError
        def claims(token):
            return json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "==="))
        user = claims(tokens["id_token"])
        email = user["email"]
        account = tokens["account_id"]
        subject = user["sub"]
        if not all(isinstance(x, str) and x for x in (email, account, subject)):
            raise ValueError
        key = hashlib.sha256(json.dumps([subject, account]).encode()).hexdigest()
        expiry = float(claims(tokens["access_token"])["exp"])
        last = dt.datetime.fromisoformat(auth["last_refresh"]).timestamp() if auth.get("last_refresh") else 0
        return key, email, raw, expiry, last
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError):
        raise Problem("No usable file-backed ChatGPT login. Sign in again.") from None


def ensure_idle():
    for root in {HOME / ".t3", Path(os.getenv("T3CODE_HOME") or HOME / ".t3")}:
        state = root / "userdata"
        try:
            try:
                runtime = json.loads((state / "server-runtime.json").read_text())
            except FileNotFoundError:
                continue
            pid = runtime["pid"]
            if type(pid) != int or pid <= 0:
                raise ValueError
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                continue
            db = sqlite3.connect((state / "statev2.sqlite").resolve().as_uri() + "?mode=ro",
                                 uri=True, timeout=0.5)
            try:
                if db.execute("""SELECT 1 FROM orchestration_v2_projection_runs
                        WHERE status IN ('preparing','queued','starting','running','waiting')
                        LIMIT 1""").fetchone():
                    raise Problem("Wait for active and queued T3 tasks to finish.")
            finally:
                db.close()
        except (OSError, ValueError, KeyError, TypeError, OverflowError, sqlite3.Error):
            raise Problem("Cannot verify T3 activity. Switching paused.") from None


def environment(home):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("OPENAI_", "CODEX_"))}
    env["CODEX_HOME"] = str(home)
    env["PATH"] += ":" + str(HOME / ".local/bin")
    return env


@contextmanager
def server(home, cancelled=None):
    args = ["codex", "app-server", "-c", 'cli_auth_credentials_store="file"']
    for name in ("plugins", "remote_plugin", "apps", "shell_snapshot"):
        args.extend(["-c", f"features.{name}=false"])
    with subprocess.Popen(args, env=environment(home), cwd=home, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, bufsize=0) as proc, selectors.DefaultSelector() as sel:
        sel.register(proc.stdout, selectors.EVENT_READ)
        pending = bytearray()
        completed = {}
        def call(method, params, rid):
            waiting = method == "account/login/completed"
            msg = dict(method=method, params=params)
            if rid is not None:
                msg["id"] = rid
            if not waiting:
                proc.stdin.write(json.dumps(msg).encode() + b"\n")
            deadline = time.monotonic() + (600 if waiting else 30)
            while waiting or rid is not None:
                if waiting and params["loginId"] in completed:
                    return completed.pop(params["loginId"])
                if cancelled and cancelled():
                    if waiting:
                        proc.stdin.write(json.dumps(dict(method="account/login/cancel",
                                                         params=params, id=99)).encode() + b"\n")
                    raise Problem("Sign-in cancelled.")
                while b"\n" not in pending:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError
                    if not sel.select(min(remaining, 0.25) if cancelled else remaining):
                        if cancelled and cancelled():
                            break
                        continue
                    chunk = os.read(proc.stdout.fileno(), 65536)
                    if not chunk:
                        raise Problem("Codex stopped. Check your CLI installation.")
                    pending.extend(chunk)
                if b"\n" not in pending:
                    continue
                line, _, rest = pending.partition(b"\n")
                pending[:] = rest
                reply = json.loads(line)
                if reply.get("method") == "account/login/completed":
                    data = reply["params"]
                    completed[data["loginId"]] = data
                if not waiting and reply.get("id") == rid and "method" not in reply:
                    if "error" in reply:
                        message = str(reply["error"]).lower()
                        if any(x in message for x in ("401", "revoked", "expired", "reused", "invalid_grant")):
                            raise Problem("Sign in again. Codex rejected this login.")
                        raise Problem("Codex request failed. Will retry.")
                    return reply["result"]
        try:
            call("initialize", {"clientInfo": {"name": "codex_switcher", "version": "1.0"}}, 0)
            call("initialized", {}, None)
            yield call
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()


def check(home, key, usage=True, *, automation=False):
    current, email, _, expiry, last = identity(home)
    if current != key:
        raise Problem("Profile identity changed. Register it again.")
    now = time.time()
    due = usage and (expiry < now + DAY or last < now - 3 * DAY)
    with server(home) as call:
        account = call("account/read", {"refreshToken": due}, 1)["account"]
        if not account or account.get("email", "").casefold() != email.casefold():
            raise Problem("Could not verify this login. Sign in again.")
        limits = {}
        usage_error = None
        checkpoint = None
        if usage:
            try:
                limits = call("account/rateLimits/read", {}, 2)
                if automation and identity(home)[0] == key:
                    from preferences import checkpoints
                    checkpoint = checkpoints(call, key, (limits.get("rateLimitResetCredits") or {}).get("credits"))
            except (Problem, OSError) as exc:
                usage_error = error_text(exc)
    current, _, _, expiry, last = identity(home)
    if current != key or expiry <= time.time():
        raise Problem("Login expired or changed. Sign in again.")
    bucket = (limits.get("rateLimitsByLimitId") or {}).get("codex") or limits.get("rateLimits") or {}
    info = dict(plan=account.get("planType"), limits=bucket, last=last, checked=time.time())
    info["checkpoint"] = checkpoint
    info["credits"] = (limits.get("rateLimitResetCredits") or {}).get("availableCount")
    if usage_error:
        info["error"] = usage_error
    elif due and (last < now - 3 * DAY or expiry < now + DAY):
        info["error"] = "Renewal still pending. Will retry."
    return info


def live():
    path = LIVE / "auth.json"
    if path.is_symlink():
        raise Problem("Symlinked auth.json is unsupported.")
    config = LIVE / "config.toml"
    if config.exists() and tomllib.loads(config.read_text()).get("cli_auth_credentials_store", "file") != "file":
        raise Problem("Set cli_auth_credentials_store to file before switching.")
    return identity(LIVE) if path.exists() else None


def register(home, expected=None):
    key, email, raw, _, _ = identity(home)
    if expected and expected != key:
        raise Problem("Signed into a different account. No changes made.")
    if home != LIVE:
        active = live()
        if active and active[0] == key:
            raise Problem("Already active. Use codex login for the active account.")
    profile = private(ROOT / key)
    write(profile / "auth.json", raw)
    write(profile / "email", email.encode())
    if home == LIVE:
        write(ROOT / "active", key.encode())
    return key


def login(home, device, present, cancelled):
    # Always run a dedicated app-server. Never sign in on T3's running session.
    if home.resolve() == LIVE.resolve() or (home / "auth.json").exists():
        raise Problem("Sign-in requires an empty temporary profile.")
    with server(home, cancelled) as call:
        kind = "chatgptDeviceCode" if device else "chatgpt"
        start = call("account/login/start", {"type": kind}, 1)
        login_id = start["loginId"]
        url = start["verificationUrl" if device else "authUrl"]
        code = start["userCode"] if device else ""
        if not login_id or not url.startswith("https://auth.openai.com/") or (device and not code):
            raise Problem("Unexpected Codex sign-in response.")
        if not cancelled():
            present(url, code)
        result = call("account/login/completed", {"loginId": login_id}, None)
        if result.get("success") is not True:
            raise Problem("Sign-in failed or expired. Try again.")
    identity(home)


def switch(key):
    ensure_idle()
    before = live()
    if before and before[0] == key:
        return
    profile = ROOT / key
    check(profile, key)
    target = identity(profile)[2]
    if before:
        register(LIVE)
    else:
        LIVE.mkdir(mode=0o700, exist_ok=True)
    if live() != before:
        raise Problem("Active login changed. Try again.")
    ensure_idle()
    path = LIVE / "auth.json"
    write(path, target)
    try:
        check(LIVE, key, usage=False)
        write(ROOT / "active", key.encode())
    except Exception:
        if path.read_bytes() == target:
            if before:
                write(path, before[2])
            else:
                path.unlink()
        raise


def error_text(exc):
    if isinstance(exc, Problem):
        return str(exc)
    if isinstance(exc, FileNotFoundError):
        return "Missing file or Codex CLI. Check your installation."
    return "Check failed. Verify connectivity and file permissions."


def profiles():
    return sorted(p for p in ROOT.iterdir() if len(p.name) == 64 and (p / "email").is_file())


def refresh(report):
    for profile in profiles():
        key = profile.name
        try:
            try:
                active = live()
            except (Problem, OSError, ValueError):
                # An unreadable active login must not stop unrelated saved accounts.
                marker = ROOT / "active"
                if not marker.exists() or marker.read_text() == key:
                    raise
                active = None
            home = LIVE if active and active[0] == key else profile
            info = check(home, key, automation=True)
            if home == LIVE and identity(LIVE)[0] == key:
                register(LIVE)
            report(key, info)
        except Exception as exc:
            report(key, {"error": error_text(exc)})


def forget(key):
    active = live()
    if active and active[0] == key:
        raise Problem("Switch away before removing the active account.")
    shutil.rmtree(ROOT / key)
