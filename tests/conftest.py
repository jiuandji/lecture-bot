"""Конфигурация pytest: добавим корень проекта в sys.path."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
