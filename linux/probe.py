"""Optional integration check with synthetic credentials and a local token endpoint."""
import base64
import http.server
import json
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import core


def token(**data):
    def encode(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return encode({"alg": "RS256"}) + "." + encode(data) + ".test"


def fake(name, days=7):
    claims = {
        "sub": name, "email": name + "@example.org", "exp": int(time.time() + days * 86400),
        "https://api.openai.com/auth": {
            "chatgpt_account_id": name, "chatgpt_plan_type": "plus", "chatgpt_user_id": name,
        },
    }
    return dict(id_token=token(**claims), access_token=token(**claims),
                account_id=name, refresh_token="test")


def setup(home, name, days=7):
    home.mkdir(exist_ok=True)
    data = dict(auth_mode="chatgpt", tokens=fake(name, days), last_refresh="2026-01-01T00:00:00Z")
    core.write(home / "auth.json", json.dumps(data).encode())


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def do_POST(self):
        self.send_response(200)
        self.end_headers()
        if self.path == "/token":
            self.wfile.write(json.dumps(dict(fake("ada"), refresh_token="rotated")).encode())
        else:
            self.wfile.write(b"{}")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d, http.server.HTTPServer(("127.0.0.1", 0), Handler) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_port}"
        home = Path(d)
        env = dict(core.environment(home), CODEX_REFRESH_TOKEN_URL_OVERRIDE=url + "/token")
        (home / "config.toml").write_text(f'chatgpt_base_url = "{url}/backend-api"')
        with patch.object(core, "environment", return_value=env):
            for days in (7, -1):
                setup(home, "ada", days)
                with core.server(home) as rpc:
                    try:
                        rpc("account/read", {"refreshToken": True}, 1)
                    except core.Problem as exc:
                        # The stub has no workspace routing service. Only assert token persistence.
                        print("Account lookup incomplete:", exc)
                _, _, raw, expiry, last = core.identity(home)
                assert json.loads(raw)["tokens"]["refresh_token"] == "rotated"
                assert expiry > time.time() and last > time.time() - 60
                print("Verified saved token rotation, initial validity in days:", days)
        srv.shutdown()
