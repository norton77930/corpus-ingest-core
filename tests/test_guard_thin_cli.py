"""Thin CLI / thick core guard (AGENTS.md Engineering Rules, constitution II).

Invariants protected:
- A ``scripts/*.py`` file imports only the standard library and
  ``corpus_ingest_core``.
- A script does not itself touch files, SQLite or the network: it parses
  arguments, calls core and prints. Concretely it imports none of
  ``FORBIDDEN_MODULES`` and calls none of ``FORBIDDEN_CALLS`` (builtin
  ``open`` or a method of that name).

Existing violations are frozen in ``FROZEN_EXCEPTIONS`` with their exact
violation set. The list only shrinks: a new violation fails, and so does an
entry whose violations no longer match (fixed or changed).
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"

CORE_PACKAGE = "corpus_ingest_core"
STDLIB = frozenset(sys.stdlib_module_names)

# Standard-library modules a script must not import: file system mutation,
# SQLite and network access belong in core.
FORBIDDEN_MODULES = frozenset(
    {
        "sqlite3",
        "shutil",
        "tempfile",
        "socket",
        "ssl",
        "urllib.request",
        "http.client",
        "http.server",
        "ftplib",
        "smtplib",
        "xmlrpc.client",
    }
)
# Calls that open, read, write or remove files, or open a SQLite/network
# connection. Matched as the builtin name or as any attribute call.
FORBIDDEN_CALLS = frozenset(
    {
        "open",
        "read_text",
        "read_bytes",
        "write_text",
        "write_bytes",
        "mkdir",
        "makedirs",
        "unlink",
        "remove",
        "rmdir",
        "rmtree",
        "rename",
        "touch",
        "connect",
        "urlopen",
    }
)

# script file name -> (exact violation set, reason). Shrink-only.
FROZEN_EXCEPTIONS: dict[str, tuple[frozenset[str], str]] = {
    "new_mcp_eval_report.py": (
        frozenset({"call:mkdir", "call:read_text", "call:write_text"}),
        "copies the eval report template into evals/; no core function owns this yet",
    ),
    "validate_mcp_setup.py": (
        frozenset({"call:read_text"}),
        "reads skill metadata files directly to check the MCP setup",
    ),
}


def script_violations(source: str) -> set[str]:
    """Return the thin-CLI violations in one script's source text."""
    violations: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                violations |= _import_violations(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                violations.add(f"import:relative:{node.module or ''}")
                continue
            module = node.module or ""
            violations |= _import_violations(module)
            for alias in node.names:
                if f"{module}.{alias.name}" in FORBIDDEN_MODULES:
                    violations.add(f"import:{module}.{alias.name}")
        elif isinstance(node, ast.Call):
            name = _call_name(node.func)
            if name in FORBIDDEN_CALLS:
                violations.add(f"call:{name}")
    return violations


def _import_violations(module: str) -> set[str]:
    top = module.split(".")[0]
    if top != CORE_PACKAGE and top not in STDLIB:
        return {f"import:third-party:{module}"}
    if any(module == forbidden or module.startswith(forbidden + ".") for forbidden in FORBIDDEN_MODULES):
        return {f"import:{module}"}
    return set()


def _call_name(func: ast.expr) -> str | None:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _actual_violations() -> dict[str, set[str]]:
    return {path.name: script_violations(path.read_text(encoding="utf-8")) for path in sorted(SCRIPTS_DIR.glob("*.py"))}


def test_scan_covers_the_scripts_directory():
    assert len(list(SCRIPTS_DIR.glob("*.py"))) >= 40


def test_scripts_import_only_stdlib_and_core_and_do_no_io():
    unexpected = {
        name: sorted(found) for name, found in _actual_violations().items() if found and name not in FROZEN_EXCEPTIONS
    }
    assert unexpected == {}, "move file/SQLite/network work into corpus_ingest_core"


def test_frozen_exceptions_are_exact_and_not_stale():
    actual = _actual_violations()
    for name, (expected, reason) in FROZEN_EXCEPTIONS.items():
        assert reason
        assert name in actual, f"{name} no longer exists; delete its exception"
        assert actual[name] == set(expected), f"{name} violations changed; shrink or review its exception"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import requests\n", "import:third-party:requests"),
        ("from .helpers import x\n", "import:relative:helpers"),
        ("import sqlite3\n", "import:sqlite3"),
        ("from urllib import request\n", "import:urllib.request"),
        ("from urllib.request import urlopen\n", "import:urllib.request"),
        ("with open('x') as f:\n    pass\n", "call:open"),
        ("from pathlib import Path\nPath('x').write_text('y')\n", "call:write_text"),
    ],
)
def test_checker_detects_a_violation(source, expected):
    assert expected in script_violations(source)


def test_checker_accepts_a_thin_script():
    source = (
        "import argparse\nimport json\nfrom urllib.parse import urlsplit\n"
        "from corpus_ingest_core import run\n"
        "print(json.dumps(run(argparse.ArgumentParser().parse_args())))\n"
    )
    assert script_violations(source) == set()
