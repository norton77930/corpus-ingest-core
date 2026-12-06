"""LLM cost acknowledgement literal guard (constitution IV, ADR on LLM cost).

Invariants protected:
- The exact ``api_cost_ack`` string has one definition:
  ``src/corpus_ingest_core/llm_provider.py``. Every other module re-exports
  that constant instead of restating the text.
- No other file under ``src/`` or ``scripts/`` contains the literal, so the
  gate cannot silently fork into two strings.
- The value is pinned here, so editing it is a visible test change.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DEFINING_FILE = "src/corpus_ingest_core/llm_provider.py"
SCANNED_DIRS = ("src", "scripts")

PINNED_ACK = (
    "I understand this may call an external LLM API, send transcript text outside this machine, and incur costs."
)


def literal_occurrences(source: str, literal: str) -> int:
    """Count string constants (implicit concatenation included) and raw-text hits of ``literal``."""
    constants = sum(
        1
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and literal in node.value
    )
    return max(constants, source.count(literal))


def _python_files() -> list[Path]:
    return sorted(path for directory in SCANNED_DIRS for path in (ROOT / directory).rglob("*.py"))


def test_pinned_value_matches_the_runtime_constant():
    from corpus_ingest_core.llm_provider import SEMANTIC_API_COST_ACK

    assert SEMANTIC_API_COST_ACK == PINNED_ACK


def test_literal_is_defined_once_in_llm_provider_only():
    hits = {
        path.relative_to(ROOT).as_posix(): count
        for path in _python_files()
        if (count := literal_occurrences(path.read_text(encoding="utf-8"), PINNED_ACK))
    }
    assert hits == {DEFINING_FILE: 1}


@pytest.mark.parametrize(
    "source",
    [
        f"ACK = {PINNED_ACK!r}\n",
        'ACK = ("I understand this may call an external LLM API, send transcript text "\n'
        '       "outside this machine, and incur costs.")\n',
        f"# {PINNED_ACK}\n",
    ],
)
def test_checker_detects_a_restated_literal(source):
    assert literal_occurrences(source, PINNED_ACK) == 1


def test_checker_accepts_a_reexport():
    assert literal_occurrences("from corpus_ingest_core.llm_provider import SEMANTIC_API_COST_ACK\n", PINNED_ACK) == 0
