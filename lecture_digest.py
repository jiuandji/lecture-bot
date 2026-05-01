#!/usr/bin/env python3
"""
Ежедневный прогон в 11:00.
Сканирует ~/Desktop/лекции/, обрабатывает новые .docx, шлёт в Telegram.

Режимы:
  --dry-run             — не отправлять в TG, не записывать state, но шпаргалки сохранить
  --bootstrap           — пометить все существующие .docx как processed без рассылки
  --test-message        — послать одно проверочное сообщение в TG
  --include-all-existing — вместе с --test-message: послать дайджест по 4 существующим шпаргалкам
"""
from __future__ import annotations

import argparse
import logging
import socket
import sys
from datetime import datetime
from pathlib import Path

from lib import claude_summarize, docx_extract, hashing, shpargalka_io, slugify, state, tg_sender
from lib.config import load_config, check_env_permissions
from lib.lock import AlreadyRunning, with_lock
from lib.logging_setup import cleanup_old_logs, setup_logger


def online() -> bool:
    try:
        socket.create_connection(("8.8.8.8", 53), timeout=3).close()
        return True
    except OSError:
        return False


def alert(cfg, log, text: str) -> None:
    """Послать TG-алерт ТОЛЬКО владельцу (читателям не шлём)."""
    if not cfg.tg_owner_id:
        log.error("alert: %s", text)
        return
    tg_sender.send(cfg.telegram_bot_token, cfg.tg_owner_id, f"⚠️ {text}")


def broadcast(cfg, text: str, recipients: tuple[int, ...] | None = None) -> bool:
    """Послать длинное сообщение всем получателям (по умолчанию — всем, кому положено)."""
    targets = recipients if recipients is not None else cfg.all_recipients
    ok_all = True
    for chat_id in targets:
        if not tg_sender.send_long(cfg.telegram_bot_token, chat_id, text):
            ok_all = False
    return ok_all


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Lecture digest runner")
    p.add_argument("--dry-run", action="store_true",
                   help="Не отправлять в TG, не записывать state")
    p.add_argument("--bootstrap", action="store_true",
                   help="Пометить все существующие .docx как processed, не отправляя")
    p.add_argument("--test-message", action="store_true",
                   help="Послать тестовое сообщение в TG")
    p.add_argument("--include-all-existing", action="store_true",
                   help="Вместе с --test-message: послать дайджест по существующим шпаргалкам")
    p.add_argument("--onboard", type=int, metavar="CHAT_ID",
                   help="Принудительно онбордить chat_id (отправить полный архив сейчас)")
    p.add_argument("--reset-onboarding", type=int, metavar="CHAT_ID",
                   help="Снять отметку об онбординге, чтобы при следующем запуске отправить заново")
    p.add_argument("--mark-onboarded", type=int, metavar="CHAT_ID",
                   help="Пометить chat_id как уже онбордённого без отправки сообщений")
    return p.parse_args()


def _send_one(cfg, chat_id: int, text: str) -> bool:
    return tg_sender.send_long(cfg.telegram_bot_token, chat_id, text)


def onboard_one(cfg, log, st, chat_id: int) -> bool:
    """Отправить одному chat_id полный архив шпаргалок (приветствие + все .md + завершение)."""
    sh_files = shpargalka_io.list_shpargalki(cfg.shpargalki_dir)

    if not sh_files:
        intro = (
            "🤖 Привет! Я учебный бот.\n\n"
            "Когда в папке учёбы появится первый урок — пришлю тебе короткую шпаргалку и список «к внедрению» каждое утро в 11:00.\n\n"
            "Пока — ничего нового. Жди."
        )
        ok = _send_one(cfg, chat_id, intro)
        if ok:
            state.mark_onboarded(st, chat_id)
        return ok

    intro = (
        "🤖 Привет! Я учебный бот.\n\n"
        f"Каждый день в 11:00 я буду присылать тебе короткие шпаргалки по новым лекциям.\n\n"
        f"Для разгона — напомню тебе {len(sh_files)} уже прошедших уроков. "
        "По каждому короткая шпаргалка и список «к внедрению».\n\n"
        "Поехали 👇"
    )
    if not _send_one(cfg, chat_id, intro):
        log.warning("онбординг %d: не удалось отправить приветствие", chat_id)
        return False

    for idx, p in enumerate(sh_files, 1):
        try:
            md = p.read_text(encoding="utf-8")
        except OSError as e:
            log.warning("онбординг %d: не смог прочитать %s: %s", chat_id, p.name, e)
            continue
        msgs = shpargalka_io.format_for_telegram(md)
        if msgs:
            msgs[0] = f"Урок {idx} из {len(sh_files)} (напоминание)\n" + msgs[0]
        for m in msgs:
            _send_one(cfg, chat_id, m)

    outro = (
        "✅ Всё. Дальше — каждый день в 11:00, если в учебной папке появится новый урок.\n\n"
        "Если уроков нет — молчу. По понедельникам пришлю «всё спокойно».\n\n"
        "Учиться, не забывать 💪"
    )
    _send_one(cfg, chat_id, outro)

    state.mark_onboarded(st, chat_id)
    log.info("онбординг %d завершён: %d уроков", chat_id, len(sh_files))
    return True


def onboard_pending(cfg, log, st) -> list[int]:
    """
    Онбордим всех получателей, кого ещё не онбордили.
    Owner считается онбордённым автоматически — пометка проставляется один раз.
    Возвращает список chat_id, которые были онбордены в этом запуске.
    """
    onboarded_now: list[int] = []

    # Owner — автоматически онбордён (он сам сделал бота)
    if cfg.tg_owner_id and not state.is_onboarded(st, cfg.tg_owner_id):
        state.mark_onboarded(st, cfg.tg_owner_id)
        log.info("owner %d помечен как онбордённый автоматически", cfg.tg_owner_id)

    for chat_id in cfg.tg_reader_ids:
        if state.is_onboarded(st, chat_id):
            continue
        if onboard_one(cfg, log, st, chat_id):
            onboarded_now.append(chat_id)
        else:
            log.warning("онбординг %d не удался, попробую в следующий запуск", chat_id)
    return onboarded_now


def cmd_test_message(cfg, log, include_all: bool) -> int:
    if include_all:
        return _send_full_digest_test(cfg, log)
    text = f"🤖 Тестовое сообщение. Бот жив. {datetime.now().isoformat(timespec='seconds')}"
    ok = broadcast(cfg, text)
    log.info("test_message ok=%s recipients=%d", ok, len(cfg.all_recipients))
    return 0 if ok else 1


def _send_full_digest_test(cfg, log) -> int:
    """Послать макет из ТЗ §09: приветствие + 4 урока + завершение."""
    sh_files = shpargalka_io.list_shpargalki(cfg.shpargalki_dir)
    if not sh_files:
        log.error("в %s нет шпаргалок — нечего отправлять", cfg.shpargalki_dir)
        return 1

    intro = (
        "🤖 Привет! Я твой учебный бот.\n\n"
        "С этого момента я буду присылать тебе шпаргалки по новым лекциям "
        "из ~/Desktop/лекции/ каждый день в 11:00.\n\n"
        f"Сегодня для разгона — напомню тебе, что было на {len(sh_files)} уже прошедших уроках. "
        "Каждый — короткой шпаргалкой и списком «к внедрению».\n\n"
        "Команды:\n"
        "/last — последняя шпаргалка\n"
        "/all — индекс всех шпаргалок\n"
        "/find <тема> — поиск\n"
        "/redo <дата> — пересобрать конкретную\n"
        "/help — список команд\n\n"
        "Поехали 👇"
    )
    if not broadcast(cfg, intro):
        return 1

    for idx, p in enumerate(sh_files, 1):
        md = p.read_text(encoding="utf-8")
        msgs = shpargalka_io.format_for_telegram(md)
        # В первом сообщении (карточке) добавим счётчик
        if msgs:
            msgs[0] = f"Урок {idx} из {len(sh_files)} (напоминание)\n" + msgs[0]
        for msg in msgs:
            broadcast(cfg, msg)

    outro = (
        "✅ Всё. Дальше — каждый день в 11:00, если в ~/Desktop/лекции/ появится новый урок.\n\n"
        "Если уроков нет — молчу. По понедельникам пришлю «всё спокойно».\n\n"
        "Учиться, не забывать 💪"
    )
    broadcast(cfg, outro)
    log.info(
        "test_message_full отправлен: %d уроков, %d получателей",
        len(sh_files), len(cfg.all_recipients),
    )
    return 0


def cmd_onboard(cfg, log, chat_id: int) -> int:
    st = state.load_state()
    ok = onboard_one(cfg, log, st, chat_id)
    state.save_state(st)
    return 0 if ok else 1


def cmd_reset_onboarding(cfg, log, chat_id: int) -> int:
    st = state.load_state()
    changed = state.reset_onboarding(st, chat_id)
    state.save_state(st)
    log.info("reset_onboarding %d: changed=%s", chat_id, changed)
    return 0


def cmd_mark_onboarded(cfg, log, chat_id: int) -> int:
    st = state.load_state()
    state.mark_onboarded(st, chat_id)
    state.save_state(st)
    log.info("mark_onboarded %d", chat_id)
    return 0


def cmd_bootstrap(cfg, log) -> int:
    """Пометить все существующие .docx как processed без отправки."""
    st = state.load_state()
    files = sorted(cfg.lectures_dir.glob("*.docx"))
    log.info("bootstrap: найдено %d .docx в %s", len(files), cfg.lectures_dir)

    groups = docx_extract.classify_files(files)
    processed = 0
    for key, group in groups.items():
        primary = docx_extract.pick_primary(group)
        if not primary:
            continue
        for f in group["all"]:
            try:
                h = hashing.sha256_file(f)
            except OSError as e:
                log.warning("не смог прочитать %s: %s", f.name, e)
                continue
            status = "ok" if f == primary else "skipped"
            # Угадаем имя шпаргалки, если она уже создана руками
            output_path = _guess_existing_shpargalka(cfg, f) if f == primary else None
            state.record(
                st,
                f.name,
                h,
                str(output_path) if output_path else None,
                status,
                size=f.stat().st_size,
            )
            processed += 1

    state.save_state(st)
    log.info("bootstrap: помечено %d файлов", processed)
    return 0


def _guess_existing_shpargalka(cfg, docx_path: Path) -> Path | None:
    """Найти готовую шпаргалку (для bootstrap-режима)."""
    if not cfg.shpargalki_dir.exists():
        return None
    # Сначала пробуем дату из текста (надёжнее, особенно при опечатках в имени)
    try:
        text = docx_extract.extract_text(docx_path)
        date_in_text = docx_extract.extract_date_from_text(text)
    except Exception:
        date_in_text = None
    candidates_dates = []
    if date_in_text:
        candidates_dates.append(date_in_text)
    candidates_dates.append(
        slugify.extract_date(docx_path.name, docx_path.stat().st_mtime)
    )
    for d in candidates_dates:
        candidates = list(cfg.shpargalki_dir.glob(f"{d}-*.md"))
        if candidates:
            return candidates[0]
    return None


def run_digest(cfg, log, dry_run: bool) -> int:
    """Главный pipeline: сканирование → обработка → отправка."""
    if not cfg.lectures_dir.exists():
        msg = f"папка лекций не найдена: {cfg.lectures_dir}"
        log.error(msg)
        if not dry_run:
            alert(cfg, log, msg)
        return 1

    if not online():
        log.error("нет интернета, выходим до следующего запуска")
        return 1

    if not check_env_permissions(cfg) and not dry_run:
        alert(cfg, log, f"права на {cfg.lectures_dir} шире 600 — проверь .env")

    st = state.load_state()
    files = sorted(cfg.lectures_dir.glob("*.docx"))
    groups = docx_extract.classify_files(files)

    queue: list[tuple[str, Path]] = []  # (key, primary_path)
    for key, group in groups.items():
        primary = docx_extract.pick_primary(group)
        if not primary:
            continue
        try:
            h = hashing.sha256_file(primary)
        except OSError as e:
            log.warning("не смог прочитать %s: %s", primary.name, e)
            continue
        if state.is_processed(st, primary.name, h):
            continue
        queue.append((key, primary))

    log.info("в очереди обработки: %d уроков", len(queue))

    # Сначала обрабатываем новые .docx (создаём шпаргалки), но рассылку откладываем —
    # чтобы при онбординге новых читателей в архиве уже были эти новые .md.
    pending_to_announce: list[Path] = []
    for _, primary in queue:
        out_path = _process_one(cfg, log, st, primary, dry_run, send_to_subscribers=False)
        if out_path:
            pending_to_announce.append(out_path)
        else:
            log.warning("урок %s не удалось обработать, пропуск", primary.name)

    # Онбордим всех новых получателей (полный архив включая только что созданные .md).
    # Список тех, кто уже был онбордён ДО этого запуска — им идёт обычный дайджест.
    if not dry_run:
        already_onboarded_before = set(int(x) for x in st.get("onboarded_ids", []))
        onboarded_now = onboard_pending(cfg, log, st)
        if onboarded_now:
            log.info("онбордено в этом запуске: %d", len(onboarded_now))
    else:
        already_onboarded_before = set(cfg.all_recipients)

    # Целевая аудитория для дайджеста: уже-онбордённые ранее (исключая новеньких,
    # которые только что получили полный архив).
    digest_audience = tuple(
        cid for cid in cfg.all_recipients if cid in already_onboarded_before
    )

    if not pending_to_announce:
        # Новых уроков нет. По понедельникам — "всё спокойно" уже-онбордённым.
        if datetime.now().weekday() == 0 and not dry_run and digest_audience:
            broadcast(
                cfg,
                "👋 Понедельник, 11:00. Новых уроков с прошлой недели нет.\n"
                "Если хочешь освежить — /last или /find <тема>.",
                recipients=digest_audience,
            )
        if not dry_run:
            state.save_state(st)
        return 0

    # Карточка дайджеста по новым урокам — только тем, кто был онбордён ранее.
    if not dry_run and digest_audience:
        intro = f"👋 Доброе утро. Сегодня {len(pending_to_announce)} новых уроков:\n"
        for i, p in enumerate(pending_to_announce, 1):
            sections = shpargalka_io.parse_sections(p.read_text(encoding="utf-8"))
            intro += f"{i}. {sections.get('title') or p.stem}\n"
        intro += "\nСейчас пришлю по каждому шпаргалку и «к внедрению»."
        broadcast(cfg, intro, recipients=digest_audience)

        for out_path in pending_to_announce:
            md = out_path.read_text(encoding="utf-8")
            for msg in shpargalka_io.format_for_telegram(md):
                broadcast(cfg, msg, recipients=digest_audience)

    if not dry_run:
        state.save_state(st)
    return 0


def _process_one(cfg, log, st, primary: Path, dry_run: bool, send_to_subscribers: bool = True) -> Path | None:
    """
    Обработать один docx → создать .md шпаргалку.
    Возвращает Path созданной шпаргалки (или None при ошибке).
    Если send_to_subscribers=True — сразу шлёт всем получателям (старое поведение).
    Если False — только сохраняет файл и обновляет state, рассылку оставляет наружу.
    """
    log.info("обработка: %s", primary.name)
    try:
        text = docx_extract.extract_text(primary)
    except Exception as e:
        log.error("не удалось извлечь текст из %s: %s", primary.name, e)
        if not dry_run:
            alert(cfg, log, f"не открылся файл {primary.name}: {e}")
            h = hashing.sha256_file(primary) if primary.exists() else ""
            state.record(st, primary.name, h, None, "failed", primary.stat().st_size)
        return None

    title_hint = slugify.title_from_docx_name(primary.name)
    date_iso = (
        docx_extract.extract_date_from_text(text)
        or slugify.extract_date(primary.name, primary.stat().st_mtime)
    )

    try:
        result = claude_summarize.summarize_dispatch(
            text=text,
            source_meta={
                "date": date_iso,
                "source_filename": primary.name,
                "title_hint": title_hint,
            },
            backend=cfg.llm_backend,
            api_key=cfg.anthropic_api_key,
            oauth_token=cfg.claude_code_oauth_token,
            model=cfg.anthropic_model,
        )
    except Exception as e:
        log.error("LLM не справился с %s: %s", primary.name, e)
        if not dry_run:
            alert(cfg, log, f"LLM сбой на {primary.name}, попробую завтра")
            h = hashing.sha256_file(primary)
            state.record(st, primary.name, h, None, "failed", primary.stat().st_size)
        return None

    ok, reason = claude_summarize.validate(result.markdown)
    if not ok:
        log.error("ответ LLM не прошёл валидацию (%s): %s", reason, primary.name)
        if not dry_run:
            alert(cfg, log, f"невалидная шпаргалка для {primary.name}: {reason}")
            h = hashing.sha256_file(primary)
            state.record(st, primary.name, h, None, "failed", primary.stat().st_size)
        return None

    out_name = slugify.make_filename(date_iso, title_hint)
    out_path = cfg.shpargalki_dir / out_name
    cfg.shpargalki_dir.mkdir(parents=True, exist_ok=True)

    # backup существующего, если есть
    shpargalka_io.backup_existing(out_path, cfg.logs_dir)
    out_path.write_text(result.markdown, encoding="utf-8")
    log.info("шпаргалка сохранена: %s", out_path)

    if not dry_run:
        if send_to_subscribers:
            for msg in shpargalka_io.format_for_telegram(result.markdown):
                broadcast(cfg, msg)
        h = hashing.sha256_file(primary)
        state.record(st, primary.name, h, str(out_path), "ok", primary.stat().st_size)

    return out_path


def main() -> int:
    args = parse_args()
    cfg = load_config(strict=not args.dry_run)
    log = setup_logger(cfg.logs_dir)
    cleanup_old_logs(cfg.logs_dir, days=30)

    log.info("=== старт lecture_digest %s ===", datetime.now().isoformat(timespec="seconds"))
    log.info("режим: dry_run=%s bootstrap=%s test_message=%s include_all=%s",
             args.dry_run, args.bootstrap, args.test_message, args.include_all_existing)

    try:
        with with_lock():
            if args.mark_onboarded is not None:
                rc = cmd_mark_onboarded(cfg, log, args.mark_onboarded)
            elif args.reset_onboarding is not None:
                rc = cmd_reset_onboarding(cfg, log, args.reset_onboarding)
            elif args.onboard is not None:
                rc = cmd_onboard(cfg, log, args.onboard)
            elif args.test_message:
                rc = cmd_test_message(cfg, log, args.include_all_existing)
            elif args.bootstrap:
                rc = cmd_bootstrap(cfg, log)
            else:
                rc = run_digest(cfg, log, args.dry_run)
    except AlreadyRunning as e:
        log.error("блокировка: %s", e)
        return 3
    except Exception as e:
        log.exception("необработанное исключение: %s", e)
        try:
            alert(cfg, log, f"критическая ошибка: {e}")
        except Exception:
            pass
        return 1

    log.info("=== конец, rc=%d ===", rc)
    return rc


if __name__ == "__main__":
    sys.exit(main())
