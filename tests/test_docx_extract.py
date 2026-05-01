"""Тесты на реальных .docx файлах из ~/Desktop/лекции/, если они есть."""
from pathlib import Path

import pytest

from lib import docx_extract

LECTURES_DIR = Path.home() / "Desktop" / "лекции"


def _has_lectures() -> bool:
    return LECTURES_DIR.exists() and any(LECTURES_DIR.glob("*.docx"))


@pytest.mark.skipif(not _has_lectures(), reason="нет лекций для интеграционного теста")
def test_extract_text_real():
    files = list(LECTURES_DIR.glob("*.docx"))
    assert files, "должны быть .docx файлы"
    text = docx_extract.extract_text(files[0])
    assert isinstance(text, str)
    assert len(text) > 5000, "ожидаем длинную расшифровку"


@pytest.mark.skipif(not _has_lectures(), reason="нет лекций для интеграционного теста")
def test_detect_version_real():
    files = sorted(LECTURES_DIR.glob("*.docx"))
    saw_full = False
    saw_clean = False
    for f in files:
        text = docx_extract.extract_text(f)
        v = docx_extract.detect_version(text)
        if v == "full":
            saw_full = True
        elif v == "clean":
            saw_clean = True
    assert saw_full or saw_clean, "ни одной размеченной версии не нашли"


@pytest.mark.skipif(not _has_lectures(), reason="нет лекций для интеграционного теста")
def test_classify_pairs():
    files = sorted(LECTURES_DIR.glob("*.docx"))
    groups = docx_extract.classify_files(files)
    # 4 пары уроков (8 файлов) → 4 группы
    assert len(groups) <= len(files)
    for key, group in groups.items():
        primary = docx_extract.pick_primary(group)
        assert primary is not None, f"группа {key} без primary"
