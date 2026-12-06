"""The lint CI runs is also a test, so ``python -m pytest`` alone catches it.

Invariant protected: ``ruff check src tests scripts examples`` reports nothing.

Why a test: in the instruction ablation (``evals/instruction-ablation``) every
one of nine agent runs on one task left the same unsorted import, whatever
instruction text it was given, because agents ran pytest and not ruff.

Limit: skipped when ruff is not installed; CI installs it.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ["src", "tests", "scripts", "examples"]


def test_ruff_check_is_clean() -> None:
    ruff = shutil.which("ruff")
    if ruff is None:
        pytest.skip("ruff is not installed")
    result = subprocess.run(
        [ruff, "check", "--no-cache", "--output-format", "concise", *TARGETS],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout[-4000:]
