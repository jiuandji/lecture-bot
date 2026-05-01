import tempfile
from pathlib import Path

from lib.hashing import sha256_file


def test_hash_deterministic():
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(b"hello world")
        path = f.name
    try:
        h1 = sha256_file(path)
        h2 = sha256_file(path)
        assert h1 == h2
        assert len(h1) == 64
    finally:
        Path(path).unlink()


def test_hash_different():
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(b"a")
        a_path = f.name
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(b"b")
        b_path = f.name
    try:
        assert sha256_file(a_path) != sha256_file(b_path)
    finally:
        Path(a_path).unlink()
        Path(b_path).unlink()
