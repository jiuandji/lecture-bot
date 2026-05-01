"""Логирование в файл и stderr."""
from __future__ import annotations

import logging
import sys
from datetime import date, datetime, timedelta
from pathlib import Path


def setup_logger(logs_dir: Path, name: str = "lecture-bot") -> logging.Logger:
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / f"run-{date.today().isoformat()}.log"

    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        "%Y-%m-%d %H:%M:%S",
    )

    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    sh = logging.StreamHandler(sys.stderr)
    sh.setFormatter(fmt)
    logger.addHandler(sh)

    return logger


def cleanup_old_logs(logs_dir: Path, days: int = 30) -> int:
    """Удалить логи старше N дней. Возвращает число удалённых."""
    if not logs_dir.exists():
        return 0
    cutoff = datetime.now() - timedelta(days=days)
    removed = 0
    for entry in logs_dir.iterdir():
        if not entry.is_file():
            continue
        if entry.suffix not in (".log", ".bak"):
            continue
        if datetime.fromtimestamp(entry.stat().st_mtime) < cutoff:
            entry.unlink()
            removed += 1
    return removed
