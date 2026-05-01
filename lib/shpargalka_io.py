"""Работа с .md файлами шпаргалок: чтение, парсинг секций, форматирование для TG."""
from __future__ import annotations

import re
import shutil
from datetime import datetime
from pathlib import Path

DATE_PREFIX = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)\.md$")


def list_shpargalki(dir_path: Path) -> list[Path]:
    """Все .md, отсортированные по дате (старые → новые)."""
    if not dir_path.exists():
        return []
    files = [
        p for p in dir_path.iterdir()
        if p.is_file() and p.suffix == ".md" and DATE_PREFIX.match(p.name)
    ]
    files.sort(key=lambda p: p.name)
    return files


def parse_filename(p: Path) -> tuple[str, str]:
    """('YYYY-MM-DD', 'slug') из имени."""
    m = DATE_PREFIX.match(p.name)
    if not m:
        return "", p.stem
    return m.group(1), m.group(2)


def parse_sections(md: str) -> dict:
    """
    Разрезать markdown шпаргалки на секции.
    Возвращает: {'title', 'kratko', 'shpargalka', 'k_vnedreniyu', 'terminy', 'header'}
    """
    sections = {
        "title": "",
        "header": "",
        "kratko": "",
        "shpargalka": "",
        "k_vnedreniyu": "",
        "terminy": "",
    }

    lines = md.splitlines()
    i = 0
    # Заголовок (# ...)
    while i < len(lines) and not lines[i].startswith("# "):
        i += 1
    if i < len(lines):
        sections["title"] = lines[i][2:].strip()
        i += 1

    # Метаданные (> ...) — header
    header_lines = []
    while i < len(lines) and (lines[i].startswith(">") or not lines[i].strip()):
        if lines[i].startswith(">"):
            header_lines.append(lines[i])
        i += 1
    sections["header"] = "\n".join(header_lines)

    # Секции ## ...
    current_key = None
    buf: list[str] = []
    section_map = {
        "кратко": "kratko",
        "шпаргалка": "shpargalka",
        "к внедрению": "k_vnedreniyu",
        "термины": "terminy",
    }

    def flush():
        if current_key:
            sections[current_key] = "\n".join(buf).strip()

    while i < len(lines):
        line = lines[i]
        if line.startswith("## "):
            flush()
            heading = line[3:].strip().lower()
            current_key = section_map.get(heading)
            buf = []
        else:
            buf.append(line)
        i += 1
    flush()

    return sections


def find_by_query(dir_path: Path, query: str, max_hits: int = 20) -> list[dict]:
    """Поиск шпаргалок по подстроке. Возвращает [{path, date, title, snippet}]."""
    q = query.strip().lower()
    if not q:
        return []
    hits = []
    for p in list_shpargalki(dir_path):
        try:
            md = p.read_text(encoding="utf-8")
        except OSError:
            continue
        idx = md.lower().find(q)
        if idx < 0:
            continue
        sections = parse_sections(md)
        # snippet — окно ±60 символов от первого совпадения
        start = max(0, idx - 60)
        end = min(len(md), idx + len(query) + 60)
        snippet = md[start:end].replace("\n", " ").strip()
        date_str, _ = parse_filename(p)
        hits.append({
            "path": p,
            "date": date_str,
            "title": sections.get("title") or p.stem,
            "snippet": snippet,
        })
        if len(hits) >= max_hits:
            break
    return hits


def backup_existing(p: Path, logs_dir: Path) -> Path | None:
    """Перед перезаписью: скопировать существующий .md в .logs/<имя>.bak-<ts>."""
    if not p.exists():
        return None
    logs_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = logs_dir / f"{p.name}.bak-{ts}"
    shutil.copy2(p, dest)
    return dest


def format_for_telegram(md: str) -> list[str]:
    """
    Превратить шпаргалку в набор TG-сообщений:
    - карточка (заголовок + кратко)
    - шпаргалка (нумерованный список)
    - к внедрению
    """
    s = parse_sections(md)
    title = s.get("title") or "Урок"
    kratko = s.get("kratko") or ""
    shpargalka = s.get("shpargalka") or ""
    k_vned = s.get("k_vnedreniyu") or ""
    header = s.get("header") or ""

    # Извлечём дату из header, если есть
    date_str = ""
    m = re.search(r"Дата:\s*(\S+)", header)
    if m:
        date_str = m.group(1).strip("⁨⁩")

    msgs = []
    card = f"📚 {title}"
    if date_str:
        card += f"\n📅 {date_str}"
    if kratko:
        card += f"\n🎯 {kratko}"
    msgs.append(card)

    if shpargalka:
        msgs.append(f"✏️ {title} — шпаргалка\n\n{shpargalka}")

    if k_vned:
        msgs.append(f"🛠 К внедрению из этого урока:\n\n{k_vned}")

    return msgs
