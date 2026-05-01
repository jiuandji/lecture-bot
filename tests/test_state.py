import tempfile
from pathlib import Path

from lib import state


def _tmp_state_path() -> Path:
    return Path(tempfile.mkstemp(prefix="state-", suffix=".json")[1])


def test_load_empty_when_no_file():
    p = _tmp_state_path()
    p.unlink()  # удалим, чтобы load создал пустой
    s = state.load_state(p)
    assert s["version"] == state.VERSION
    assert s["files"] == {}


def test_save_and_load_roundtrip():
    p = _tmp_state_path()
    p.unlink()
    s = state.load_state(p)
    state.record(s, "test.docx", "abc123", "/tmp/out.md", "ok", size=100)
    state.save_state(s, p)

    s2 = state.load_state(p)
    assert "test.docx" in s2["files"]
    assert s2["files"]["test.docx"]["hash"] == "abc123"
    assert s2["files"]["test.docx"]["status"] == "ok"
    p.unlink()


def test_is_processed_match():
    s = {"version": 1, "files": {"a.docx": {"hash": "h1", "status": "ok"}}, "stats": {}}
    assert state.is_processed(s, "a.docx", "h1") is True
    assert state.is_processed(s, "a.docx", "wrong") is False
    assert state.is_processed(s, "b.docx", "h1") is False


def test_is_processed_failed_status():
    s = {"version": 1, "files": {"a.docx": {"hash": "h1", "status": "failed"}}, "stats": {}}
    assert state.is_processed(s, "a.docx", "h1") is False


def test_remove():
    s = {"version": 1, "files": {"a.docx": {"hash": "h1"}}, "stats": {}}
    assert state.remove(s, "a.docx") is True
    assert "a.docx" not in s["files"]
    assert state.remove(s, "nonexistent.docx") is False


def test_corrupt_json_recovers():
    p = _tmp_state_path()
    p.write_text("{not json")
    s = state.load_state(p)
    assert s["version"] == state.VERSION
    assert s["files"] == {}
    # битый файл переименован
    broken = list(p.parent.glob(p.stem + ".json.broken-*"))
    assert len(broken) == 1
    broken[0].unlink()
    if p.exists():
        p.unlink()
