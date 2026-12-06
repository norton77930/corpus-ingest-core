"""CLI ``--confirm`` parity guard (AGENTS.md dry-run first, constitution III).

Invariants protected:
- A script that defines ``--confirm`` defines it as ``action="store_true"``
  with no default other than ``False``, so a bare run is a dry run.
- A script that passes ``confirm=`` to a call exposes ``--confirm``, so the
  operator, not the script, decides when a side effect happens.

Existing exceptions are frozen in ``FROZEN_EXCEPTIONS``; the list only
shrinks (a listed script that no longer violates fails as stale).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"

# script file name -> reason. Shrink-only.
FROZEN_EXCEPTIONS: dict[str, str] = {
    "validate_mcp_setup.py": "self-check that calls MCP tools with fixed confirm values to prove the guards hold",
}


def confirm_parity_violations(source: str) -> list[str]:
    """Return ``--confirm`` parity violations in one script's source text."""
    defines_confirm_flag = False
    passes_confirm = False
    violations = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        keywords = {keyword.arg: keyword.value for keyword in node.keywords if keyword.arg}
        if "confirm" in keywords:
            passes_confirm = True
        if not (isinstance(node.func, ast.Attribute) and node.func.attr == "add_argument"):
            continue
        flags = [arg.value for arg in node.args if isinstance(arg, ast.Constant)]
        if "--confirm" not in flags:
            continue
        defines_confirm_flag = True
        action = keywords.get("action")
        if not (isinstance(action, ast.Constant) and action.value == "store_true"):
            violations.append(f'--confirm must use action="store_true" (line {node.lineno})')
        default = keywords.get("default")
        if default is not None and not (isinstance(default, ast.Constant) and default.value is False):
            violations.append(f"--confirm default must be False (line {node.lineno})")
    if passes_confirm and not defines_confirm_flag:
        violations.append("passes confirm= to a call but defines no --confirm flag")
    return violations


def _actual_violations() -> dict[str, list[str]]:
    return {
        path.name: confirm_parity_violations(path.read_text(encoding="utf-8"))
        for path in sorted(SCRIPTS_DIR.glob("*.py"))
    }


def test_scripts_with_confirm_default_to_dry_run():
    actual = _actual_violations()
    flagged = [
        name
        for name, found in actual.items()
        if not found and "--confirm" in (SCRIPTS_DIR / name).read_text(encoding="utf-8")
    ]
    assert len(flagged) >= 15, "the scan must actually see --confirm flags"
    unexpected = {name: found for name, found in actual.items() if found and name not in FROZEN_EXCEPTIONS}
    assert unexpected == {}


def test_frozen_exceptions_are_not_stale():
    actual = _actual_violations()
    for name, reason in FROZEN_EXCEPTIONS.items():
        assert reason
        assert actual.get(name), f"{name} no longer violates; delete its exception"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("p.add_argument('--confirm', action='store_true', default=True)\nrun(confirm=a.confirm)\n", "default"),
        ("p.add_argument('--confirm', action='store_false')\nrun(confirm=a.confirm)\n", "store_true"),
        ("p.add_argument('--confirm', type=bool)\nrun(confirm=a.confirm)\n", "store_true"),
        ("run(confirm=True)\n", "defines no --confirm"),
    ],
)
def test_checker_detects_a_violation(source, expected):
    assert any(expected in violation for violation in confirm_parity_violations(source))


def test_checker_accepts_a_dry_run_first_script():
    source = "p.add_argument('--confirm', action='store_true', help='x')\nrun(confirm=a.confirm)\n"
    assert confirm_parity_violations(source) == []
