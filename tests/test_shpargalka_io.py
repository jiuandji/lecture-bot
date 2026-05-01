from lib.shpargalka_io import format_for_telegram, parse_sections


SAMPLE = """# Блок 0. Знакомство. Шпаргалка

> Дата: 2026-04-20
> Источник: x.docx

## Кратко
Установочная встреча.

## Шпаргалка
1. Стэк: Codex + Claude Code.
2. Antigravity убираем.

## К внедрению
- Перейти на Codex
- Подписаться на Pro

## Термины
- **MCP** — протокол подключения внешних приложений.
"""


def test_parse_sections():
    s = parse_sections(SAMPLE)
    assert "Блок 0" in s["title"]
    assert "Установочная" in s["kratko"]
    assert "Codex" in s["shpargalka"]
    assert "Pro" in s["k_vnedreniyu"]
    assert "MCP" in s["terminy"]


def test_format_for_telegram_three_messages():
    msgs = format_for_telegram(SAMPLE)
    assert len(msgs) == 3
    assert "📚" in msgs[0]
    assert "✏️" in msgs[1]
    assert "🛠" in msgs[2]
    # карточка содержит дату
    assert "2026-04-20" in msgs[0]
