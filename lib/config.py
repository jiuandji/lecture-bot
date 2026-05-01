"""Загрузка конфигурации из ~/.bot_state/.env."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ENV_PATH = Path.home() / ".bot_state" / ".env"
STATE_DIR = Path.home() / ".bot_state"
STATE_FILE = STATE_DIR / "state.json"
LOCK_FILE = STATE_DIR / ".lock"


@dataclass(frozen=True)
class Config:
    llm_backend: str
    anthropic_api_key: str
    claude_code_oauth_token: str
    telegram_bot_token: str
    tg_owner_id: int
    tg_reader_ids: tuple[int, ...]
    lectures_dir: Path
    shpargalki_dir: Path
    anthropic_model: str
    timezone: str

    @property
    def logs_dir(self) -> Path:
        return self.shpargalki_dir / ".logs"

    @property
    def all_recipients(self) -> tuple[int, ...]:
        """Все, кому шлём дайджест: владелец + read-only подписчики."""
        seen: set[int] = set()
        out: list[int] = []
        for cid in (self.tg_owner_id, *self.tg_reader_ids):
            if cid and cid not in seen:
                seen.add(cid)
                out.append(cid)
        return tuple(out)


def _require(name: str, value: str | None) -> str:
    if not value:
        sys.stderr.write(f"ERROR: переменная {name} не задана в {ENV_PATH}\n")
        sys.exit(2)
    return value


def load_config(strict: bool = True) -> Config:
    load_dotenv(ENV_PATH)
    backend = os.environ.get("LLM_BACKEND", "api").strip().lower()
    if backend not in ("api", "cli"):
        sys.stderr.write(f"ERROR: LLM_BACKEND должен быть 'api' или 'cli', получили {backend!r}\n")
        sys.exit(2)

    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    oauth_token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    owner = os.environ.get("TG_OWNER_ID", "")
    readers_raw = os.environ.get("TG_READER_IDS", "")
    lectures = os.environ.get(
        "LECTURES_DIR", str(Path.home() / "Desktop" / "лекции")
    )
    shpargalki = os.environ.get(
        "SHPARGALKI_DIR", str(Path.home() / "Desktop" / "шпаргалки")
    )
    model = os.environ.get("ANTHROPIC_MODEL", "claude-opus-4-7")
    tz = os.environ.get("TIMEZONE", "Europe/Moscow")

    if strict:
        if backend == "api":
            api_key = _require("ANTHROPIC_API_KEY", api_key)
        else:
            # cli: токен можно не требовать, если уже залогинен через `claude /login`
            pass
        tg_token = _require("TELEGRAM_BOT_TOKEN", tg_token)
        owner = _require("TG_OWNER_ID", owner)

    try:
        owner_id = int(owner) if owner else 0
    except ValueError:
        sys.stderr.write("ERROR: TG_OWNER_ID должен быть числом\n")
        sys.exit(2)

    reader_ids: list[int] = []
    for token in readers_raw.replace(";", ",").split(","):
        token = token.strip()
        if not token:
            continue
        try:
            reader_ids.append(int(token))
        except ValueError:
            sys.stderr.write(f"ERROR: TG_READER_IDS содержит не-число: {token!r}\n")
            sys.exit(2)

    return Config(
        llm_backend=backend,
        anthropic_api_key=api_key,
        claude_code_oauth_token=oauth_token,
        telegram_bot_token=tg_token,
        tg_owner_id=owner_id,
        tg_reader_ids=tuple(reader_ids),
        lectures_dir=Path(lectures).expanduser(),
        shpargalki_dir=Path(shpargalki).expanduser(),
        anthropic_model=model,
        timezone=tz,
    )


def check_env_permissions(cfg: Config) -> bool:
    """True — если права 600 или строже. False — иначе (надо алертить)."""
    if not ENV_PATH.exists():
        return False
    mode = ENV_PATH.stat().st_mode & 0o777
    return mode <= 0o600
