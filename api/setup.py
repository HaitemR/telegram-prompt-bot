import hmac
import json
import os
import urllib.request
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs


def tg(token, method, payload):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


class handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # setup URL contains the secret; never log it
        pass

    """One-time: GET /api/setup?key=<WEBHOOK_SECRET> registers the webhook + commands."""

    def do_GET(self):
        qs = parse_qs(urlparse(self.path).query)
        secret = os.environ.get("WEBHOOK_SECRET", "")
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        if not secret or not hmac.compare_digest(qs.get("key", [""])[0], secret):
            return self._reply(403, {"ok": False, "error": "bad key"})
        if not token:
            return self._reply(500, {"ok": False, "error": "TELEGRAM_BOT_TOKEN not set"})
        if qs.get("test", [""])[0] == "1":
            # Protected self-test: verify the Gemini key/model without exposing them.
            try:
                key = os.environ.get("GEMINI_API_KEY", "").strip().strip("\"'")
                model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
                req = urllib.request.Request(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    data=json.dumps({"contents": [{"parts": [{"text": "Reply with exactly: OK"}]}]}).encode(),
                    headers={"Content-Type": "application/json", "x-goog-api-key": key},
                )
                with urllib.request.urlopen(req, timeout=55) as r:
                    data = json.loads(r.read())
                text = "".join(part.get("text", "") for part in data["candidates"][0]["content"]["parts"]).strip()
                return self._reply(200, {"ok": True, "gemini": text[:50], "model": model})
            except Exception as e:  # noqa: BLE001
                detail = ""
                if hasattr(e, "read"):
                    try:
                        detail = e.read().decode()[:300]
                    except Exception:
                        pass
                return self._reply(200, {"ok": False, "error": f"{e} {detail}".strip()[:400]})
        host = self.headers.get("x-forwarded-host") or self.headers.get("host")
        webhook = tg(token, "setWebhook", {
            "url": f"https://{host}/api/webhook",
            "secret_token": secret,
            "allowed_updates": ["message"],
            "drop_pending_updates": True,
        })
        commands = tg(token, "setMyCommands", {"commands": [
            {"command": "start", "description": "Start / help"},
            {"command": "code", "description": "Turn an idea into a coding prompt"},
            {"command": "image", "description": "Turn an idea into an image prompt"},
            {"command": "short", "description": "Concise one-paragraph prompt"},
            {"command": "help", "description": "Show help"},
        ]})
        self._reply(200, {"webhook": webhook, "commands": commands})

    def _reply(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
