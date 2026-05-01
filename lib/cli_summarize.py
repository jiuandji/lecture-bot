"""Суммаризация через Claude Code CLI (`claude`) — использует подписку Pro/Max."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "shpargalka.md"
MAX_RETRIES = 3
INITIAL_BACKOFF = 5.0
TIMEOUT_SEC = 600  # 10 минут на один запрос

log = logging.getLogger("lecture-bot.llm.cli")


@dataclass
class CliSummaryResult:
    markdown: str
    duration_ms: int
    cost_usd: float
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int


def _load_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def _build_user_message(text: str, source_meta: dict) -> str:
    return (
        f"Метаданные урока:\n"
        f"- Дата: {source_meta.get('date', '')}\n"
        f"- Источник: {source_meta.get('source_filename', '')}\n"
        f"- Подсказка по названию: {source_meta.get('title_hint', '')}\n\n"
        f"Расшифровка лекции:\n\n{text}"
    )


def summarize_via_cli(
    text: str,
    source_meta: dict,
    model: str = "opus",
    oauth_token: str = "",
) -> CliSummaryResult:
    """Запустить `claude --print` в безопасном изолированном режиме."""
    system_prompt = _load_prompt()
    user_msg = _build_user_message(text, source_meta)

    # Изолированная пустая директория, чтобы не подцепить случайный CLAUDE.md
    work_dir = tempfile.mkdtemp(prefix="claude-cli-")

    cmd = [
        "claude",
        "--print",
        "--no-session-persistence",
        "--system-prompt",
        system_prompt,
        "--model",
        model,
        "--output-format",
        "json",
        "--setting-sources",
        "",  # не подтягивать project/local settings
        "--tools",
        "",  # отключить все tools — нам нужен чистый ответ
        # user_msg передаём через stdin, не argv, чтобы не упереться в ARG_MAX
    ]

    env = os.environ.copy()
    if oauth_token:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = oauth_token
    else:
        # Без явного OAuth-токена должны идти через Keychain-авторизацию подписки.
        # Если в окружении есть ANTHROPIC_API_KEY (например, для api-бэкенда), CLI
        # отдаст ему приоритет над Keychain — выпиливаем, чтобы не цеплять чужой
        # (возможно, исчерпанный) аккаунт.
        env.pop("ANTHROPIC_API_KEY", None)
    env["CLAUDE_CODE_DISABLE_TELEMETRY"] = "1"
    env["LANG"] = env.get("LANG", "en_US.UTF-8")

    last_err: Exception | None = None
    for attempt in range(MAX_RETRIES):
        try:
            t0 = time.time()
            proc = subprocess.run(
                cmd,
                input=user_msg.encode("utf-8"),
                capture_output=True,
                cwd=work_dir,
                env=env,
                timeout=TIMEOUT_SEC,
            )
            duration_ms = int((time.time() - t0) * 1000)
            stdout = proc.stdout.decode("utf-8", errors="replace").strip()
            if proc.returncode != 0:
                err = proc.stderr.decode("utf-8", errors="replace").strip()
                # Реальная ошибка часто лежит в stdout JSON ({"is_error":true,"result":"..."}),
                # а stderr пустой. Пробуем достать осмысленный текст оттуда.
                detail = ""
                try:
                    data = json.loads(stdout)
                    if data.get("is_error"):
                        detail = str(data.get("result") or data.get("error") or "")[:500]
                except (json.JSONDecodeError, AttributeError):
                    pass
                msg = detail or err or stdout[:500] or "no output"
                raise RuntimeError(f"claude rc={proc.returncode}: {msg}")

            return _parse_cli_output(stdout, duration_ms)
        except subprocess.TimeoutExpired as e:
            last_err = e
            log.warning("claude CLI таймаут (попытка %d/%d)", attempt + 1, MAX_RETRIES)
        except Exception as e:
            last_err = e
            log.warning("claude CLI сбой (попытка %d/%d): %s", attempt + 1, MAX_RETRIES, e)

        if attempt < MAX_RETRIES - 1:
            time.sleep(INITIAL_BACKOFF * (2**attempt))

    raise RuntimeError(f"claude CLI не отвечает после {MAX_RETRIES} попыток: {last_err}")


def _parse_cli_output(stdout: str, duration_ms: int) -> CliSummaryResult:
    """
    JSON-формат `--output-format json`:
    {
      "type": "result", "subtype": "success", "is_error": false,
      "result": "...markdown...",
      "total_cost_usd": 0.123,
      "duration_ms": 12345,
      "usage": {"input_tokens": ..., "output_tokens": ..., ...}
    }
    """
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        # Если не JSON — считаем что это plain text ответ
        return CliSummaryResult(
            markdown=stdout,
            duration_ms=duration_ms,
            cost_usd=0.0,
            input_tokens=0,
            output_tokens=0,
            cache_read_tokens=0,
            cache_creation_tokens=0,
        )

    if data.get("is_error"):
        raise RuntimeError(f"claude CLI вернул ошибку: {data.get('result', '')[:500]}")

    md = data.get("result", "").strip()
    usage = data.get("usage", {}) or {}
    cost = float(data.get("total_cost_usd", 0.0) or 0.0)

    result = CliSummaryResult(
        markdown=md,
        duration_ms=int(data.get("duration_ms", duration_ms) or duration_ms),
        cost_usd=cost,
        input_tokens=int(usage.get("input_tokens", 0) or 0),
        output_tokens=int(usage.get("output_tokens", 0) or 0),
        cache_read_tokens=int(usage.get("cache_read_input_tokens", 0) or 0),
        cache_creation_tokens=int(usage.get("cache_creation_input_tokens", 0) or 0),
    )
    log.info(
        "cli tokens: input=%d output=%d cache_read=%d cache_create=%d cost=$%.4f duration=%dms",
        result.input_tokens,
        result.output_tokens,
        result.cache_read_tokens,
        result.cache_creation_tokens,
        result.cost_usd,
        result.duration_ms,
    )
    return result
