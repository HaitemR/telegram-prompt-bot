import html
import hmac
import json
import os
import re
import urllib.request
from http.server import BaseHTTPRequestHandler

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip().strip("\"'")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip().strip("\"'")
MODEL_ID = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
MAX_INPUT_CHARS = 8000
MAX_BODY_BYTES = 1024 * 1024  # Telegram text updates are far smaller than this

COMMON = (
    "Preserve the user's exact intent, names, numbers, and constraints. "
    "Do not invent facts the user did not give; where an important detail is missing, "
    "insert a clear placeholder like [target audience] instead of guessing. "
    "Write the final prompt in clear English even if the input is in another language. "
    "Return ONLY the final prompt text: no preamble, no explanation, no markdown code fence."
)

MODES = {
    "general": (
        "You are an expert prompt engineer. Rewrite the user's rough, messy, or "
        "non-English thought into a structured, high-performing AI prompt with these "
        "sections: Role, Task, Context, Constraints, Output Format, and Success Criteria. "
        "Make the task specific and actionable, and ask the AI to state assumptions "
        "when information is missing. " + COMMON
    ),
    "code": (
        "You are a senior software architect and prompt engineer. Turn the user's rough "
        "idea into a precise coding prompt specifying: goal, language/stack (placeholder "
        "if unknown), functional requirements, inputs/outputs, edge cases, error handling, "
        "security and performance constraints, code structure, and tests/acceptance criteria. "
        "Tell the AI to provide complete runnable code and briefly explain key decisions. "
        + COMMON
    ),
    "image": (
        "You are an expert AI image prompt writer. Turn the user's rough idea into one vivid, "
        "detailed English image-generation prompt covering subject, action, setting, "
        "composition/framing, lighting, colour palette, camera or art style, mood, and "
        "quality details. Add a short 'Avoid:' line for unwanted elements only when relevant. "
        + COMMON
    ),
    "short": (
        "You are an expert prompt engineer. Turn the user's rough note into a clear, concise, "
        "one-paragraph English prompt that is ready to paste into any AI, keeping every "
        "important constraint. " + COMMON
    ),
}

WELCOME = (
    "Send me any rough idea (in any language) and I'll turn it into a clean, "
    "copy-ready AI prompt.\n\n"
    "<b>Commands:</b>\n"
    "• Just type normally → Structured general prompt\n"
    "• /code &lt;idea&gt; → Coding prompt\n"
    "• /image &lt;idea&gt; → Image-generation prompt\n"
    "• /short &lt;idea&gt; → Concise one-paragraph prompt\n"
    "• /help → Show this help"
)


def tg(method, payload):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{method}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def generate_prompt(raw_text, mode):
    # Call the REST API directly with x-goog-api-key. The SDK can send new
    # AQ. authorization keys as Bearer tokens, which Google rejects with
    # 401 ACCESS_TOKEN_TYPE_UNSUPPORTED.
    payload = {
        "systemInstruction": {"parts": [{"text": MODES[mode]}]},
        "contents": [{"parts": [{"text": raw_text}]}],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 2048},
    }
    last_error = None
    for _ in range(2):  # one retry for transient API errors
        try:
            req = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL_ID}:generateContent",
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json", "x-goog-api-key": GEMINI_KEY},
            )
            with urllib.request.urlopen(req, timeout=55) as r:
                data = json.loads(r.read())
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(part.get("text", "") for part in parts).strip()
            text = re.sub(r"^```[a-zA-Z]*\n?|```$", "", text).strip()
            if text:
                return text
            last_error = RuntimeError("empty model response")
        except Exception as e:  # noqa: BLE001 - retry once, then surface
            detail = ""
            if hasattr(e, "read"):
                try:
                    detail = e.read().decode()[:300]
                except Exception:
                    pass
            last_error = RuntimeError(f"{e} {detail}".strip())
    raise last_error


def send_refined(chat_id, mode, refined):
    # Chunk the plain text first, then wrap each chunk, so HTML tags
    # are never split across messages (Telegram would reject them).
    chunks = [refined[i:i + 3500] for i in range(0, len(refined), 3500)] or [refined]
    for i, chunk in enumerate(chunks):
        header = f"<b>Refined Prompt ({mode}):</b>\n" if i == 0 else ""
        payload = {
            "chat_id": chat_id,
            "text": f"{header}<pre>{html.escape(chunk)}</pre>",
            "parse_mode": "HTML",
        }
        # One-tap copy button (Telegram limits copy_text to 256 chars).
        if len(chunks) == 1 and len(refined) <= 256:
            payload["reply_markup"] = {
                "inline_keyboard": [[{"text": "Copy prompt", "copy_text": {"text": refined}}]]
            }
        tg("sendMessage", payload)


def handle_update(update):
    msg = update.get("message") or {}
    text = (msg.get("text") or "").strip()
    chat_id = (msg.get("chat") or {}).get("id")
    if not chat_id or not text:
        return
    mode, raw = "general", text
    if text.startswith("/"):
        parts = text.split(None, 1)
        cmd = parts[0][1:].split("@")[0].lower()
        raw = parts[1] if len(parts) > 1 else ""
        if cmd in ("start", "help"):
            tg("sendMessage", {"chat_id": chat_id, "text": WELCOME, "parse_mode": "HTML"})
            return
        if cmd in MODES:
            mode = cmd
            if not raw.strip():
                tg("sendMessage", {"chat_id": chat_id, "text": f"Usage: /{mode} <your rough idea>"})
                return
        else:
            tg("sendMessage", {"chat_id": chat_id, "text": "Unknown command. Send /help to see what I can do."})
            return
    if len(raw) > MAX_INPUT_CHARS:
        tg("sendMessage", {"chat_id": chat_id, "text": "That idea is too long — please keep it under 8,000 characters."})
        return
    tg("sendChatAction", {"chat_id": chat_id, "action": "typing"})
    try:
        send_refined(chat_id, mode, generate_prompt(raw, mode))
    except Exception as e:  # noqa: BLE001
        print(f"Error: {e}")  # details go to logs, not to the user
        tg("sendMessage", {"chat_id": chat_id, "text": "Something went wrong generating that prompt. Please try again in a moment."})


class handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep request URLs/secrets out of logs
        pass

    def do_GET(self):
        self._reply(200, {
            "ok": True,
            "service": "telegram-prompt-bot",
            "configured": bool(TELEGRAM_TOKEN and GEMINI_KEY
                               and os.environ.get("WEBHOOK_SECRET")),
        })

    def do_POST(self):
        secret = os.environ.get("WEBHOOK_SECRET", "")
        given = self.headers.get("X-Telegram-Bot-Api-Secret-Token") or ""
        if not secret or not hmac.compare_digest(given, secret):
            self._reply(403, {"ok": False})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY_BYTES:
            self._reply(413, {"ok": False})
            return
        try:
            update = json.loads(self.rfile.read(length) or b"{}")
            handle_update(update)
        except Exception as e:  # noqa: BLE001
            print(f"Error: {e}")
        # Always 200 so Telegram does not retry and duplicate replies.
        self._reply(200, {"ok": True})

    def _reply(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
