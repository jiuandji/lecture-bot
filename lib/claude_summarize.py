"""Суммаризация лекции в шпаргалку. Поддержка двух бэкендов: API и Claude Code CLI."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

import anthropic

from . import cli_summarize

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "shpargalka.md"
MAX_RETRIES = 3
INITIAL_BACKOFF = 2.0

# Цена Opus 4.7 на 2026-04 (USD за 1M токенов). Корректировать при необходимости.
PRICE_INPUT_PER_M = 15.0
PRICE_OUTPUT_PER_M = 75.0

log = logging.getLogger("lecture-bot.llm")


@dataclass
class SummaryResult:
    markdown: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int

    @property
    def cost_usd(self) -> float:
        billable_input = self.input_tokens + self.cache_creation_tokens
        return (
            billable_input / 1_000_000 * PRICE_INPUT_PER_M
            + self.output_tokens / 1_000_000 * PRICE_OUTPUT_PER_M
        )


def _load_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def summarize(
    text: str,
    source_meta: dict,
    api_key: str,
    model: str = "claude-opus-4-7",
) -> SummaryResult:
    """
    text — извлечённый из docx текст лекции
    source_meta — {'date': 'YYYY-MM-DD', 'source_filename': '...', 'title_hint': '...'}
    """
    system_prompt = _load_prompt()
    client = anthropic.Anthropic(api_key=api_key)

    user_msg = (
        f"Метаданные урока:\n"
        f"- Дата: {source_meta.get('date', '')}\n"
        f"- Источник: {source_meta.get('source_filename', '')}\n"
        f"- Подсказка по названию: {source_meta.get('title_hint', '')}\n\n"
        f"Расшифровка лекции:\n\n{text}"
    )

    last_err: Exception | None = None
    for attempt in range(MAX_RETRIES):
        try:
            resp = client.messages.create(
                model=model,
                max_tokens=4096,
                system=[
                    {
                        "type": "text",
                        "text": system_prompt,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=[{"role": "user", "content": user_msg}],
            )
            md = "".join(
                block.text for block in resp.content if hasattr(block, "text")
            )
            usage = resp.usage
            result = SummaryResult(
                markdown=md.strip(),
                input_tokens=getattr(usage, "input_tokens", 0),
                output_tokens=getattr(usage, "output_tokens", 0),
                cache_read_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
                cache_creation_tokens=getattr(usage, "cache_creation_input_tokens", 0)
                or 0,
            )
            log.info(
                "tokens: input=%d output=%d cache_read=%d cache_create=%d cost=$%.4f",
                result.input_tokens,
                result.output_tokens,
                result.cache_read_tokens,
                result.cache_creation_tokens,
                result.cost_usd,
            )
            return result
        except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
            last_err = e
            wait = INITIAL_BACKOFF * (2**attempt)
            log.warning(
                "Anthropic API сбой (попытка %d/%d): %s. Повтор через %.1fс",
                attempt + 1,
                MAX_RETRIES,
                e,
                wait,
            )
            time.sleep(wait)

    raise RuntimeError(f"Anthropic API не отвечает после {MAX_RETRIES} попыток: {last_err}")


def summarize_dispatch(
    text: str,
    source_meta: dict,
    backend: str,
    api_key: str = "",
    oauth_token: str = "",
    model: str = "claude-opus-4-7",
) -> SummaryResult:
    """
    Унифицированный вход. backend = 'api' или 'cli'.
    Возвращает SummaryResult в обоих случаях.
    """
    if backend == "cli":
        cli_model = "opus" if "opus" in model else model
        cli_result = cli_summarize.summarize_via_cli(
            text=text,
            source_meta=source_meta,
            model=cli_model,
            oauth_token=oauth_token,
        )
        return SummaryResult(
            markdown=cli_result.markdown,
            input_tokens=cli_result.input_tokens,
            output_tokens=cli_result.output_tokens,
            cache_read_tokens=cli_result.cache_read_tokens,
            cache_creation_tokens=cli_result.cache_creation_tokens,
        )

    # API backend (по умолчанию)
    if not api_key:
        raise RuntimeError("LLM_BACKEND=api, но ANTHROPIC_API_KEY не задан")
    return summarize(
        text=text,
        source_meta=source_meta,
        api_key=api_key,
        model=model,
    )


def validate(markdown: str) -> tuple[bool, str]:
    """Проверить, что ответ — валидная шпаргалка."""
    if not markdown or len(markdown) < 500:
        return False, f"слишком короткий ответ ({len(markdown)} символов)"
    md = markdown.lower()
    if "## шпаргалка" not in md:
        return False, "нет секции «Шпаргалка»"
    if "## к внедрению" not in md:
        return False, "нет секции «К внедрению»"
    return True, "ok"
