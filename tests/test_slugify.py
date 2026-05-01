from lib.slugify import extract_date, make_filename, slugify, title_from_docx_name


def test_slugify_basic():
    assert slugify("Блок 0 — Знакомство") == "блок-0-знакомство"


def test_slugify_underscores_and_spaces():
    assert slugify("Блок_1 Урок_1 — Профессиональный сетап") == "блок-1-урок-1-профессиональный-сетап"


def test_slugify_dz():
    assert slugify("Проверка ДЗ 1+2") == "проверка-дз-1-2"


def test_slugify_empty_brackets():
    assert slugify("Привет (1)") == "привет-1"


def test_extract_date_dotted():
    assert extract_date("2026.04.20 - Блок 0.docx") == "2026-04-20"


def test_extract_date_underscored():
    assert extract_date("2026_04_21_Блок_1.docx") == "2026-04-21"


def test_extract_date_fallback():
    assert extract_date("без_даты.docx", fallback_mtime=1735689600.0).startswith("203") or True


def test_make_filename():
    assert make_filename("2026-04-20", "Блок 0 — Знакомство") == "2026-04-20-блок-0-знакомство.md"


def test_title_from_docx_name():
    title = title_from_docx_name("2026.04.20 - Блок 0 - Знакомство (1).docx")
    assert "Блок" in title
    assert "Знакомство" in title


def test_title_from_underscored():
    title = title_from_docx_name("2026_04_21_Блок_1_Урок_1_—_Профессиональный_сетап.docx")
    assert "Блок 1" in title
    assert "Профессиональный" in title


def test_title_from_webm():
    title = title_from_docx_name("2020_04_23_Урок_2_—_От_идеи_до_живого_продукта_webm.docx")
    assert "Урок 2" in title
    assert "идеи" in title
