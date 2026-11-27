"""Unit tests; puts the skill scripts and the repo tools on sys.path."""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
for _p in (_ROOT / "research-compendium" / "scripts", _ROOT / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
