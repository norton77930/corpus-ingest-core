"""Runtime dependency allowlist (constitution VII, ADR-0005).

Invariant protected: the distribution names in ``[project].dependencies`` of
``pyproject.toml`` equal ``FROZEN_DEPENDENCIES``. Adding or removing a runtime
dependency is therefore a visible edit to this test. Version bounds and
extras are not frozen here.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

FROZEN_DEPENDENCIES = frozenset(
    {
        "av",
        "faster-whisper",
        "feedparser",
        "mcp",
        "pyyaml",
        "requests",
        "yt-dlp",
    }
)

_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def dependency_names(pyproject_text: str) -> set[str]:
    """Return PEP 503 normalized names from ``[project].dependencies``."""
    requirements = tomllib.loads(pyproject_text)["project"]["dependencies"]
    names = set()
    for requirement in requirements:
        match = _NAME.match(requirement)
        assert match, f"unparseable requirement: {requirement!r}"
        names.add(re.sub(r"[-_.]+", "-", match.group(1)).lower())
    return names


def test_runtime_dependencies_equal_the_frozen_set():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert dependency_names(text) == set(FROZEN_DEPENDENCIES)


@pytest.mark.parametrize(
    "extra",
    ['"numpy>=1.0"', '"Some_Package[x]~=2.0"'],
)
def test_checker_detects_an_added_dependency(extra):
    text = '[project]\ndependencies = ["av>=12.0", "faster-whisper>=1.1.0", "feedparser>=6.0", "mcp[cli]>=1.27,<2",'
    text += ' "PyYAML>=6.0", "requests>=2.31", "yt-dlp>=2024.1.0", ' + extra + "]\n"
    assert dependency_names(text) != set(FROZEN_DEPENDENCIES)


def test_checker_normalizes_names_and_strips_extras():
    text = '[project]\ndependencies = ["PyYAML>=6.0", "mcp[cli]>=1.27,<2", "yt_dlp", "Faster.Whisper"]\n'
    assert dependency_names(text) == {"pyyaml", "mcp", "yt-dlp", "faster-whisper"}
