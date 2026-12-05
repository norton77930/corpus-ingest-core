"""mypy baseline cannot grow (constitution VII, pyproject ``[[tool.mypy.overrides]]``).

Invariants protected:
- Every module that ``pyproject.toml`` exempts with ``ignore_errors = true``
  is in ``FROZEN_BASELINE``: a new module cannot join the baseline without a
  visible edit here.
- The frozen list is shrink-only: when a module leaves the pyproject baseline
  (its errors were fixed), its entry here must be deleted too, so the list
  never keeps room for a module to slip back in.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

FROZEN_BASELINE = frozenset(
    {
        "corpus_ingest_core.artifact_lock",
        "corpus_ingest_core.corpus_episode_completion_workflow_runner",
        "corpus_ingest_core.corpus_index",
        "corpus_ingest_core.latest_episode_verified_research_report_workflow_runner",
        "corpus_ingest_core.mcp_tools_side_effect",
        "corpus_ingest_core.mcp_tools_stock_lens",
        "corpus_ingest_core.mcp_verified_research_report_catalog",
        "corpus_ingest_core.verified_research_lineage",
        "corpus_ingest_core.verified_research_report_catalog",
        "corpus_ingest_core.verified_research_report_source_revalidation",
    }
)


def ignored_modules(pyproject_text: str) -> set[str]:
    """Return every module covered by an ``ignore_errors = true`` mypy override."""
    overrides = tomllib.loads(pyproject_text).get("tool", {}).get("mypy", {}).get("overrides", [])
    modules: set[str] = set()
    for override in overrides:
        if override.get("ignore_errors") is True:
            module = override.get("module", [])
            modules |= {module} if isinstance(module, str) else set(module)
    return modules


def baseline_violations(actual: set[str], frozen: frozenset[str]) -> list[str]:
    grown = [f"added to baseline: {name}" for name in sorted(actual - frozen)]
    stale = [f"left the baseline, delete from FROZEN_BASELINE: {name}" for name in sorted(frozen - actual)]
    return grown + stale


def test_mypy_ignore_errors_baseline_is_frozen():
    actual = ignored_modules((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert baseline_violations(actual, FROZEN_BASELINE) == []


def test_frozen_baseline_names_real_modules():
    for name in FROZEN_BASELINE:
        assert (ROOT / "src" / Path(*name.split("."))).with_suffix(".py").is_file(), name


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            '[[tool.mypy.overrides]]\nmodule = ["corpus_ingest_core.artifact_lock", "corpus_ingest_core.new"]\n'
            "ignore_errors = true\n",
            "added to baseline: corpus_ingest_core.new",
        ),
        (
            '[[tool.mypy.overrides]]\nmodule = "corpus_ingest_core.new"\nignore_errors = true\n',
            "added to baseline: corpus_ingest_core.new",
        ),
        (
            '[[tool.mypy.overrides]]\nmodule = ["corpus_ingest_core.new"]\nignore_errors = true\n',
            "left the baseline, delete from FROZEN_BASELINE: corpus_ingest_core.artifact_lock",
        ),
    ],
)
def test_checker_detects_a_changed_baseline(text, expected):
    assert expected in baseline_violations(ignored_modules(text), FROZEN_BASELINE)


def test_checker_ignores_overrides_without_ignore_errors():
    text = '[[tool.mypy.overrides]]\nmodule = ["x"]\nignore_missing_imports = true\n'
    assert ignored_modules(text) == set()
