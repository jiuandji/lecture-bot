"""Отправка сообщений в Telegram через HTTP API (sync, без asyncio)."""
from __future__ import annotations

import logging
import time

import requests

TG_API = "https://api.telegram.org/bot{token}/{method}"
MAX_LEN = 4000  # запас от лимита 4096
MAX_RETRIES = 5
INITIAL_BACKOFF = 1.0

log = logging.getLogger("lecture-bot.tg")


def send(token: str, chat_id: int, text: str, parse_mode: str | None = None) -> bool:
    """Послать одно сообщение. С retry. True — если успех."""
    url = TG_API.format(token=token, method="sendMessage")
    payload: dict = {"chat_id": chat_id, "text": text}
    if parse_mode:
        payload["parse_mode"] = parse_mode

    last_err: Exception | None = None
    for attempt in range(MAX_RETRIES):
        try:
            r = requests.post(url, json=payload, timeout=30)
            if r.status_code == 200:
                return True
            if r.status_code in (400, 401, 403):
                # Не ретраим: токен битый или whitelist отказ
                log.error("TG отказ %d: %s", r.status_code, r.text[:200])
                return False
            last_err = RuntimeError(f"TG HTTP {r.status_code}: {r.text[:200]}")
        except requests.RequestException as e:
            last_err = e

        wait = INITIAL_BACKOFF * (2**attempt)
        log.warning("TG send retry %d/%d через %.1fс: %s",
                    attempt + 1, MAX_RETRIES, wait, last_err)
        time.sleep(wait)

    log.error("TG send провалился после %d попыток: %s", MAX_RETRIES, last_err)
    return False


def send_long(token: str, chat_id: int, text: str) -> bool:
    """Послать длинный текст, разбивая по абзацам/пунктам."""
    if len(text) <= MAX_LEN:
        return send(token, chat_id, text)

    parts = _split_smart(text, MAX_LEN)
    ok_all = True
    for i, part in enumerate(parts):
        if not send(token, chat_id, part):
            ok_all = False
        if i < len(parts) - 1:
            time.sleep(0.3)
    return ok_all


def _split_smart(text: str, max_len: int) -> list[str]:
    """Резать по двойным переносам, потом по одиночным, потом жёстко."""
    if len(text) <= max_len:
        return [text]

    parts: list[str] = []
    remaining = text
    while len(remaining) > max_len:
        cut = remaining.rfind("\n\n", 0, max_len)
        if cut < max_len // 2:
            cut = remaining.rfind("\n", 0, max_len)
        if cut < max_len // 2:
            cut = max_len
        parts.append(remaining[:cut].rstrip())
        remaining = remaining[cut:].lstrip()
    if remaining:
        parts.append(remaining)
    return parts
