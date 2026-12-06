"""AGENTS.md verification commands cannot drift from CI.

Invariant protected: every ``python -m <module> ...`` line in the fenced code
block under ``## Verification`` in ``AGENTS.md`` is a command
``.github/workflows/tests.yml`` actually runs. Two commands match when the
module and the positional targets are equal; option tokens (``-x``,
``--flag``, ``--key=value``) are ignored, so CI may add coverage or similar
flags.

Limit: an option given as two tokens (``--platform linux``) leaves its value
among the positionals. No documented command needs that today.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]

_SECTION = re.compile(r"^## Verification\s*$(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL)
_FENCE = re.compile(r"^```[^\n]*\n(.*?)^```", re.MULTILINE | re.DOTALL)


def module_command(line: str) -> tuple[str, tuple[str, ...]] | None:
    """Parse ``python -m module args`` into (module, positional targets)."""
    tokens = shlex.split(line.strip(), posix=True)
    if len(tokens) < 3 or tokens[0] not in {"python", "python3", "py"} or tokens[1] != "-m":
        return None
    return tokens[2], tuple(token for token in tokens[3:] if not token.startswith("-"))


def documented_commands(agents_text: str) -> list[tuple[str, tuple[str, ...]]]:
    section = _SECTION.search(agents_text)
    assert section, "AGENTS.md has no '## Verification' section"
    fence = _FENCE.search(section.group(1))
    assert fence, "the Verification section has no fenced code block"
    return [command for line in fence.group(1).splitlines() if (command := module_command(line))]


def ci_commands(workflow_text: str) -> set[tuple[str, tuple[str, ...]]]:
    workflow = yaml.safe_load(workflow_text)
    commands = set()
    for job in workflow["jobs"].values():
        for step in job.get("steps", []):
            for line in str(step.get("run", "")).splitlines():
                if command := module_command(line):
                    commands.add(command)
    return commands


def drift(agents_text: str, workflow_text: str) -> list[tuple[str, tuple[str, ...]]]:
    ci = ci_commands(workflow_text)
    return [command for command in documented_commands(agents_text) if command not in ci]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_documented_verification_commands_are_run_by_ci():
    agents_text = _read("AGENTS.md")
    assert len(documented_commands(agents_text)) >= 2
    assert drift(agents_text, _read(".github/workflows/tests.yml")) == []


_WORKFLOW = """
jobs:
  test:
    steps:
      - run: pip install -e .[dev]
      - run: python -m pytest --cov=corpus_ingest_core --cov-report=term-missing
      - run: |
          python -m compileall src scripts
"""
_AGENTS = "# x\n\n## Verification\n\n```powershell\n{commands}\n```\n\n## Next\n\n```\npython -m nothing\n```\n"


@pytest.mark.parametrize(
    "commands",
    ["python -m pytest tests/unit", "python -m compileall src", "python -m mypy", "python -m pytest\npython -m ruff"],
)
def test_checker_detects_a_documented_command_ci_does_not_run(commands):
    assert drift(_AGENTS.format(commands=commands), _WORKFLOW) != []


def test_checker_accepts_commands_ci_runs_with_extra_flags():
    agents = _AGENTS.format(commands="python -m pytest -q\npython -m compileall src scripts")
    assert drift(agents, _WORKFLOW) == []
