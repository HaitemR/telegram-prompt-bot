# PromptsTranslator — Telegram Prompt Bot

Turns rough, messy or non-English ideas into clean, structured AI prompts.
Runs 24/7 as a Vercel webhook function — no polling server needed.

## Modes

- Send any message → structured general prompt (role, task, context,
  constraints, output format, success criteria)
- `/code <idea>` → coding prompt with requirements, edge cases and tests
- `/image <idea>` → image-generation prompt (subject, composition, lighting,
  palette, style)
- `/short <idea>` → concise one-paragraph prompt
- `/start`, `/help` → welcome and help

Prompts preserve your exact intent, names, numbers and constraints, and use
placeholders instead of inventing facts.

## Stack

- Python serverless functions on Vercel (`api/webhook.py`, `api/setup.py`)
- Gemini via REST (`gemini-3.5-flash-lite` by default, override with
  `GEMINI_MODEL`)
- Telegram Bot API webhooks

## Deploy your own

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. Get a Gemini API key from Google AI Studio.
3. Deploy this repo to Vercel and set the environment variables below
   (Production).
4. Redeploy, then call the protected setup endpoint once to register the
   Telegram webhook and bot commands.

## Environment variables

See `.env.example`. Never commit real values.

- `TELEGRAM_BOT_TOKEN` — from @BotFather
- `GEMINI_API_KEY` — from Google AI Studio
- `WEBHOOK_SECRET` — a long random string you choose; protects the setup
  endpoint
- `GEMINI_MODEL` — optional model override
