#!/usr/bin/env python3
"""
Фоновый Telegram-бот: команды /start /last /all /find /redo /help.
Слушает long-polling, реагирует только на TG_OWNER_ID.
"""
from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from lib import shpargalka_io, state
from lib.config import load_config
from lib.logging_setup import setup_logger

cfg = load_config(strict=True)
log = setup_logger(cfg.logs_dir, name="lecture-bot.tg")

# Лог чужих обращений
UNKNOWN_LOG = cfg.logs_dir / "unknown-callers.log"


def _is_owner(update: Update) -> bool:
    user = update.effective_user
    return bool(user and user.id == cfg.tg_owner_id)


def _is_reader(update: Update) -> bool:
    """True если пользователь — read-only подписчик."""
    user = update.effective_user
    if not user:
        return False
    return user.id in cfg.tg_reader_ids


READER_REPLY = (
    "👋 Привет! Ты подписан на учебные дайджесты.\n\n"
    "Каждый день в 11:00 ты будешь получать короткие шпаргалки по новым лекциям. "
    "Если новых лекций нет — буду молчать.\n\n"
    "Команды бота тут только у владельца. Если что-то нужно — напиши ему напрямую."
)


def _log_unknown(update: Update) -> None:
    UNKNOWN_LOG.parent.mkdir(parents=True, exist_ok=True)
    user = update.effective_user
    chat = update.effective_chat
    line = (
        f"{datetime.now().isoformat(timespec='seconds')} "
        f"user={user.id if user else '?'} "
        f"chat={chat.id if chat else '?'} "
        f"username={user.username if user else '?'} "
        f"text={(update.message.text if update.message else '')[:200]!r}\n"
    )
    with open(UNKNOWN_LOG, "a", encoding="utf-8") as fh:
        fh.write(line)


async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update):
        if _is_reader(update):
            await update.message.reply_text(READER_REPLY)
        else:
            _log_unknown(update)
        return
    await update.message.reply_text(
        "🤖 Бот запущен. Жду новых лекций в ~/Desktop/лекции/.\n\n"
        "Команды:\n"
        "/last — последняя шпаргалка\n"
        "/all — индекс всех\n"
        "/find <тема> — поиск\n"
        "/redo <дата|all> — пересобрать\n"
        "/help — помощь"
    )


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update):
        if _is_reader(update):
            await update.message.reply_text(READER_REPLY)
        else:
            _log_unknown(update)
        return
    await update.message.reply_text(
        "Команды:\n"
        "/last — последняя шпаргалка\n"
        "/all — индекс всех шпаргалок\n"
        "/find <тема> — поиск по содержимому\n"
        "/redo <YYYY-MM-DD|all> — пересобрать шпаргалку\n"
        "/help — это сообщение"
    )


async def cmd_last(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update):
        if _is_reader(update):
            await update.message.reply_text(READER_REPLY)
        else:
            _log_unknown(update)
        return
    files = shpargalka_io.list_shpargalki(cfg.shpargalki_dir)
    if not files:
        await update.message.reply_text("Шпаргалок пока нет.")
        return
    md = files[-1].read_text(encoding="utf-8")
    msgs = shpargalka_io.format_for_telegram(md)
    for m in msgs:
        await update.message.reply_text(m)


async def cmd_all(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update):
        if _is_reader(update):
            await update.message.reply_text(READER_REPLY)
        else:
            _log_unknown(update)
        return
    files = shpargalka_io.list_shpargalki(cfg.shpargalki_dir)
    if not files:
        await update.message.reply_text("Шпаргалок пока нет.")
        return

    lines = ["📚 Все шпаргалки:\n"]
    for i, p in enumerate(files, 1):
        date_str, slug = shpargalka_io.parse_filename(p)
        title = shpargalka_io.parse_sections(p.read_text(encoding="utf-8")).get("title") or slug
        lines.append(f"{i}. {date_str} — {title}")
    lines.append("\nЧтобы пересобрать конкретную: /redo <дата>")
    await update.message.reply_text("\n".join(lines))


async def cmd_find(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update):
        if _is_reader(update):
            await update.message.reply_text(READER_REPLY)
        else:
            _log_unknown(update)
        return
    if not ctx.args:
        await update.message.reply_text("Использование: /find <тема>")
        return
    query = " ".join(ctx.args)
    hits = shpargalka_io.find_by_query(cfg.shpargalki_dir, query, max_hits=15)
    if not hits:
        await update.message.reply_text(f"🔎 По запросу «{query}» совпадений нет.")
        return
    out = [f"🔎 По запросу «{query}» нашёл:\n"]
    for h in hits:
        out.append(f"▸ {h['date']} — {h['title']}")
        out.append(f"   «...{h['snippet']}...»\n")
    out.append(f"\n({len(hits)} совпадений)")
    await update.message.reply_text("\n".join(out))


async def cmd_redo(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update):
        if _is_reader(update):
            await update.message.reply_text(READER_REPLY)
        else:
            _log_unknown(update)
        return
    if not ctx.args:
        await update.message.reply_text("Использование: /redo <YYYY-MM-DD|all>")
        return

    target = ctx.args[0].strip().lower()
    st = state.load_state()
    files = st.get("files", {})
    removed = 0

    if target == "all":
        st["files"] = {}
        removed = len(files)
    else:
        # удалить записи, у которых дата в имени совпадает
        for fname in list(files.keys()):
            if target in fname or target.replace("-", ".") in fname or target.replace("-", "_") in fname:
                if state.remove(st, fname):
                    removed += 1

    state.save_state(st)
    await update.message.reply_text(
        f"✅ Удалил {removed} записей. Запускаю пересборку (это может занять минуту)."
    )

    # запустить lecture_digest как подпроцесс
    here = Path(__file__).resolve().parent
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        str(here / "lecture_digest.py"),
        cwd=str(here),
    )
    rc = await proc.wait()
    await update.message.reply_text(
        "✅ Пересборка завершена." if rc == 0 else f"⚠️ Пересборка завершилась с ошибкой (rc={rc})."
    )


async def on_unknown(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update):
        if _is_reader(update):
            await update.message.reply_text(READER_REPLY)
        else:
            _log_unknown(update)
        return
    if update.message:
        await update.message.reply_text("Не понял. /help для списка команд.")


def main() -> int:
    log.info("=== lecture_bot стартует ===")
    if not cfg.telegram_bot_token or not cfg.tg_owner_id:
        log.error("нужны TELEGRAM_BOT_TOKEN и TG_OWNER_ID в ~/.bot_state/.env")
        return 2

    app = Application.builder().token(cfg.telegram_bot_token).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("last", cmd_last))
    app.add_handler(CommandHandler("all", cmd_all))
    app.add_handler(CommandHandler("find", cmd_find))
    app.add_handler(CommandHandler("redo", cmd_redo))
    app.add_handler(MessageHandler(filters.ALL, on_unknown))

    log.info("слушаем long-polling, owner=%d", cfg.tg_owner_id)
    app.run_polling(allowed_updates=Update.ALL_TYPES)
    return 0


if __name__ == "__main__":
    # Заглушим лишний шум от python-telegram-bot
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("telegram.ext.Application").setLevel(logging.WARNING)
    sys.exit(main())
