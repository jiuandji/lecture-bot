"""Lock-файл для защиты от двойного запуска lecture_digest."""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path

from .config import LOCK_FILE


class AlreadyRunning(RuntimeError):
    pass


@contextmanager
def with_lock(path: Path = LOCK_FILE):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        # Проверим, что владелец lock'а ещё жив.
        try:
            pid = int(path.read_text().strip() or "0")
        except (ValueError, OSError):
            pid = 0
        if pid > 0 and _pid_alive(pid):
            raise AlreadyRunning(f"уже запущен под pid={pid}")
        # Stale lock — удалим
        path.unlink(missing_ok=True)

    path.write_text(str(os.getpid()))
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
