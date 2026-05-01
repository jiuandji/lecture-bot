"""Состояние бота: какие файлы обработаны (state.json)."""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import STATE_FILE

VERSION = 1


def _empty_state() -> dict[str, Any]:
    return {
        "version": VERSION,
        "last_run_at": None,
        "owner_chat_id": None,
        "files": {},
        "onboarded_ids": [],
        "stats": {
            "total_processed": 0,
            "total_failed": 0,
            "last_failure_at": None,
        },
    }


def load_state(path: Path = STATE_FILE) -> dict[str, Any]:
    if not path.exists():
        return _empty_state()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict) or "version" not in data:
            raise ValueError("invalid schema")
        # Миграция: добавить отсутствующие поля
        empty = _empty_state()
        for k, v in empty.items():
            data.setdefault(k, v)
        return data
    except (json.JSONDecodeError, ValueError, OSError):
        # Сохранить битый файл и вернуть пустой state
        if path.exists():
            ts = datetime.now().strftime("%Y%m%d-%H%M%S")
            path.rename(path.with_suffix(f".json.broken-{ts}"))
        return _empty_state()


def save_state(state: dict[str, Any], path: Path = STATE_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    state["last_run_at"] = datetime.now().astimezone().isoformat()
    fd, tmp = tempfile.mkstemp(prefix=".state-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def is_processed(state: dict[str, Any], filename: str, file_hash: str) -> bool:
    rec = state.get("files", {}).get(filename)
    if not rec:
        return False
    return rec.get("hash") == file_hash and rec.get("status") == "ok"


def record(
    state: dict[str, Any],
    filename: str,
    file_hash: str,
    output_path: str | None,
    status: str,
    size: int | None = None,
) -> None:
    state.setdefault("files", {})
    state["files"][filename] = {
        "hash": file_hash,
        "size": size,
        "processed_at": datetime.now().astimezone().isoformat(),
        "output_path": output_path,
        "status": status,
    }
    stats = state.setdefault("stats", {})
    if status == "ok":
        stats["total_processed"] = stats.get("total_processed", 0) + 1
    elif status == "failed":
        stats["total_failed"] = stats.get("total_failed", 0) + 1
        stats["last_failure_at"] = datetime.now().astimezone().isoformat()


def remove(state: dict[str, Any], filename: str) -> bool:
    return state.get("files", {}).pop(filename, None) is not None


def is_onboarded(state: dict[str, Any], chat_id: int) -> bool:
    return int(chat_id) in [int(x) for x in state.get("onboarded_ids", [])]


def mark_onboarded(state: dict[str, Any], chat_id: int) -> None:
    ids = state.setdefault("onboarded_ids", [])
    if int(chat_id) not in [int(x) for x in ids]:
        ids.append(int(chat_id))


def reset_onboarding(state: dict[str, Any], chat_id: int) -> bool:
    ids = state.setdefault("onboarded_ids", [])
    new = [x for x in ids if int(x) != int(chat_id)]
    changed = len(new) != len(ids)
    state["onboarded_ids"] = new
    return changed
