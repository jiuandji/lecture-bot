"""Slug-генерация и извлечение даты из имени файла."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

# Кириллица + латиница + цифры + дефис.
_ALLOWED = re.compile(r"[^a-z0-9а-яё\-]+")
_DATE_PATTERNS = [
    re.compile(r"(20\d{2})[._-](\d{1,2})[._-](\d{1,2})"),
    re.compile(r"(\d{1,2})[._-](\d{1,2})[._-](20\d{2})"),
]


def slugify(title: str) -> str:
    """Превратить заголовок в slug по правилам ТЗ §06."""
    s = title.lower().strip()
    # Заменим разделители на дефис (включая +, &, /, _, длинное и среднее тире)
    s = re.sub(r"[\s_/+&—–]+", "-", s)
    # Удалим всё, что не разрешено
    s = _ALLOWED.sub("", s)
    # Несколько дефисов подряд → один
    s = re.sub(r"-+", "-", s)
    return s.strip("-")


def extract_date(filename: str | Path, fallback_mtime: float | None = None) -> str:
    """Вернуть YYYY-MM-DD из имени файла. Если нет — из mtime."""
    name = Path(filename).name

    for pat in _DATE_PATTERNS:
        m = pat.search(name)
        if m:
            groups = list(m.groups())
            if len(groups[0]) == 4:
                y, mo, d = groups
            else:
                d, mo, y = groups
            try:
                return date(int(y), int(mo), int(d)).isoformat()
            except ValueError:
                continue

    if fallback_mtime is not None:
        return date.fromtimestamp(fallback_mtime).isoformat()

    return date.today().isoformat()


def make_filename(date_iso: str, title: str) -> str:
    return f"{date_iso}-{slugify(title)}.md"


def title_from_docx_name(docx_filename: str) -> str:
    """Достать читаемый заголовок из имени docx-файла."""
    name = Path(docx_filename).stem
    # Удалить дату и хвост типа " (1)"
    for pat in _DATE_PATTERNS:
        name = pat.sub("", name)
    name = re.sub(r"\(\d+\)$", "", name).strip()
    name = re.sub(r"_webm.*$", "", name)
    name = re.sub(r"^[\s_\-—–.]+", "", name)
    name = re.sub(r"[\s_\-—–.]+$", "", name)
    name = name.replace("_", " ").replace("—", " ").replace("–", " ")
    name = re.sub(r"\s+", " ", name).strip()
    return name or "урок"
