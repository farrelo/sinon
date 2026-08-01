"""sinon — IDX breakout signals.

Loads a project-root .env on import so tokens and broker settings live in one file instead
of the shell. Real environment variables always win, so CI or a one-off `set` still
overrides the file. Secrets stay out of git: .env is ignored, .env.example is the template.
"""

from __future__ import annotations

import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def load_env(path: Path = ENV_FILE) -> None:
    """Minimal KEY=VALUE reader. Not python-dotenv — this is the whole format we use."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env()
