"""Telegram delivery for the daily brief.

Setup, once:
  1. message @BotFather on Telegram, /newbot, copy the token
  2. message your own bot once, then open
     https://api.telegram.org/bot<TOKEN>/getUpdates to read your chat id
  3. put both in the environment (never commit them):

       setx TELEGRAM_BOT_TOKEN 123456:AA...      # Windows; open a new shell after
       setx TELEGRAM_CHAT_ID   123456789

    python -m sinon.notify
"""

from __future__ import annotations

import os
import subprocess
import sys

TOKEN_VAR = "TELEGRAM_BOT_TOKEN"
CHAT_VAR = "TELEGRAM_CHAT_ID"
LIMIT = 4000  # Telegram hard-caps a message at 4096 characters


def configured() -> bool:
    return bool(os.environ.get(TOKEN_VAR) and os.environ.get(CHAT_VAR))


def send(text: str, quiet: bool = False) -> bool:
    """Send `text` to the configured chat. Returns False instead of raising — a broken
    notifier must never take down the brief that produced the message."""
    token, chat = os.environ.get(TOKEN_VAR), os.environ.get(CHAT_VAR)
    if not token or not chat:
        if not quiet:
            print(f"[notify] {TOKEN_VAR}/{CHAT_VAR} not set — skipping", file=sys.stderr)
        return False

    body = text if len(text) <= LIMIT else text[:LIMIT] + "\n...(truncated)"
    try:
        proc = subprocess.run(
            ["curl", "-sS", "--fail", "--max-time", "30",
             f"https://api.telegram.org/bot{token}/sendMessage",
             "--data-urlencode", f"chat_id={chat}",
             "--data-urlencode", f"text=<pre>{_escape(body)}</pre>",
             "--data-urlencode", "parse_mode=HTML"],
            capture_output=True, timeout=60,
        )
    except Exception as e:  # notifier problems are never fatal
        print(f"[notify] failed: {type(e).__name__}: {e}", file=sys.stderr)
        return False
    if proc.returncode != 0:
        print(f"[notify] failed: {proc.stderr.decode(errors='replace')[:200]}", file=sys.stderr)
        return False
    return True


def _escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


if __name__ == "__main__":
    ok = send("sinon test message — if you can read this, notifications work.")
    print("sent" if ok else "not sent")
    sys.exit(0 if ok else 1)
