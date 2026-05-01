"""Извлечение текста из .docx и определение версии (Полная/Чистая)."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_HEAD_BYTES = 200
_DATE_IN_TEXT = re.compile(r"Дата\s*создания:\s*\D{0,3}(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4})")


def extract_text(path: Path | str) -> str:
    """Распаковать .docx как zip, прочитать word/document.xml, очистить теги."""
    path = Path(path)
    with zipfile.ZipFile(path, "r") as zf:
        with zf.open("word/document.xml") as fh:
            xml = fh.read().decode("utf-8", errors="replace")
    text = _TAG_RE.sub(" ", xml)
    text = _WS_RE.sub(" ", text)
    return text.strip()


def extract_date_from_text(text: str) -> str | None:
    """Найти 'Дата создания: DD.MM.YYYY' в начале расшифровки. Вернуть YYYY-MM-DD или None."""
    head = text[:500]
    m = _DATE_IN_TEXT.search(head)
    if not m:
        return None
    d, mo, y = m.groups()
    try:
        from datetime import date
        return date(int(y), int(mo), int(d)).isoformat()
    except ValueError:
        return None


def detect_version(text: str) -> str:
    """Вернуть 'full' / 'clean' / 'unknown' по маркерам в начале текста."""
    head = text[:_HEAD_BYTES].lower()
    if "полная версия" in head:
        return "full"
    if "чистая версия" in head:
        return "clean"
    return "unknown"


def _normalize_pair_key(name: str) -> str:
    """Нормализовать имя для поиска пары (чистая/полная одного урока)."""
    s = Path(name).stem
    s = re.sub(r"\s*\(\d+\)\s*$", "", s)
    s = re.sub(r"_webm.*$", "", s)
    # Уберём хвостовой "_1" / "_2" — это маркер версии, не часть названия
    s = re.sub(r"_\d+$", "", s)
    # Whisper иногда оставляет хвостовой "_" (между словом и расширением).
    # Без strip пара "Урок_3_…система_.docx" + "Урок_3_…система_1.docx" не сматчится.
    return s.rstrip("_ ").lower().strip()


def pair_files(filenames: list[str]) -> dict[str, dict[str, str]]:
    """
    Сгруппировать файлы по урокам.
    Возвращает: {key: {'full': filename | None, 'clean': filename | None,
                       'unknown': [filenames]}}
    """
    groups: dict[str, dict[str, str | list[str]]] = {}
    for fn in filenames:
        key = _normalize_pair_key(fn)
        groups.setdefault(key, {"full": None, "clean": None, "unknown": []})
    return groups


def classify_files(file_paths: list[Path]) -> dict[str, dict]:
    """
    Прочитать файлы, определить версии, сгруппировать.
    Возвращает: {key: {'full': Path|None, 'clean': Path|None, 'all': [Path]}}.
    """
    groups: dict[str, dict] = {}
    for p in file_paths:
        try:
            text = extract_text(p)
            ver = detect_version(text)
        except Exception:
            ver = "unknown"

        key = _normalize_pair_key(p.name)
        g = groups.setdefault(key, {"full": None, "clean": None, "all": []})
        g["all"].append(p)
        if ver == "full" and g["full"] is None:
            g["full"] = p
        elif ver == "clean" and g["clean"] is None:
            g["clean"] = p
    return groups


def pick_primary(group: dict) -> Path | None:
    """Выбрать основной файл урока: full > clean > первый из all."""
    if group.get("full"):
        return group["full"]
    if group.get("clean"):
        return group["clean"]
    if group.get("all"):
        return group["all"][0]
    return None
