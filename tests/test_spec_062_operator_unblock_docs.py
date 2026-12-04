"""SPEC062 documentation integrity; does not certify runtime behavior."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FEATURE = ROOT / "specs/062-source-preparation-operator-unblock"
CONTRACT = FEATURE / "contracts/operator.md"
PROCEDURE = ROOT / "docs/source-preparation-recovery.md"
SPEC061_CONTRACT = ROOT / "specs/061-source-preparation-operator-recovery/contracts/operator.md"
SPEC061_SPEC = ROOT / "specs/061-source-preparation-operator-recovery/spec.md"
COMMAND = "python scripts/recover_source_preparation.py unblock <job_id>"
FEATURE_DIR_NAME = "062-source-preparation-operator-unblock"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _contract_fields() -> list[str]:
    line = next(line for line in _read(CONTRACT).splitlines() if line.startswith("Output fields"))
    # Parenthetical remarks hold values and cross-references such as `release`, not fields.
    return re.findall(r"`([a-z_]+)`", re.sub(r"\([^)]*\)", "", line))


def _contract_refusals() -> list[str]:
    text = _read(CONTRACT)
    table = text.split("Fixed refusal reasons", 1)[1]
    return re.findall(r"^\| `([a-z_]+)` \|", table, re.MULTILINE)


def _section(text: str, heading: str) -> str:
    start = text.index(f"\n## {heading}\n")
    end = text.find("\n## ", start + 1)
    return text[start:] if end == -1 else text[start:end]


def _lines_containing(path: Path, marker: str) -> list[str]:
    return [line for line in _read(path).splitlines() if marker in line]


def test_contract_lists_are_parsed():
    assert len(_contract_fields()) == 12
    assert _contract_refusals() == [
        "invalid_request",
        "not_found",
        "store_unavailable",
        "slot_held",
        "not_newest",
        "not_blocking",
    ]


def test_recovery_doc_documents_the_unblock_contract():
    text = _read(PROCEDURE)
    assert "## Unblock a source" in text
    assert text.index("## Release a slot") < text.index("## Unblock a source") < text.index("## Archive finished jobs")
    section = _section(text, "Unblock a source")
    assert COMMAND in section
    assert "--confirm" in section
    for field in _contract_fields():
        assert f"`{field}`" in section, field
    positions = [section.index(f"`{reason}`") for reason in _contract_refusals()]
    assert positions == sorted(positions), "refusal reasons must follow the contract order"
    for term in ("operator_released", "previous_outcome_unconfirmed", "previous_reason", "no worker is started"):
        assert term in section, term
    assert "SPEC062" in text.split("\n## ", 1)[0]


def test_recovery_doc_no_longer_states_the_limit_as_unsolved():
    text = _read(PROCEDURE)
    assert "This is a known limit that SPEC061 does not change" not in text
    assert "no operator command clears it" not in text
    assert "(#unblock-a-source)" in _section(text, "When this applies")
    assert "unblock" in _section(text, "Archive finished jobs")


def test_spec061_lines_that_state_the_limit_carry_a_spec062_note():
    for path, marker in (
        (SPEC061_CONTRACT, "(known limit)"),
        (SPEC061_CONTRACT, "Archiving therefore never changes whether a source is blocked"),
        (SPEC061_SPEC, "Remaining limit:"),
    ):
        lines = _lines_containing(path, marker)
        assert lines, (path.name, marker)
        for line in lines:
            assert "Amended by SPEC062" in line, (path.name, marker)
            assert "unblock" in line, (path.name, marker)


def test_operator_only_statements_name_unblock():
    for path, marker in (
        ("docs/api.md", "The operator, not an agent or Skill"),
        ("docs/mcp-usage.md", "The operator, not an agent or Skill"),
        (".agents/skills/source-preparation/SKILL.md", "only the operator can"),
        (".agents/skills/source-preparation/references/response-contract.md", "only the operator can"),
    ):
        lines = _lines_containing(ROOT / path, marker)
        assert lines, (path, marker)
        for line in lines:
            assert "unblock" in line, (path, marker)


def test_spec062_is_discoverable_and_verification_is_listed():
    for path in ("AGENTS.md", "specs/README.md"):
        assert FEATURE_DIR_NAME in _read(ROOT / path), path
    matrix = _read(ROOT / "docs/verification-matrix.md")
    assert "SPEC062" in matrix
    assert "tests/test_source_preparation_recovery.py" in matrix
    assert "tests/test_spec_062_operator_unblock_docs.py" in matrix


def test_added_links_to_the_spec062_package_resolve():
    checked = 0
    for name in (
        "docs/source-preparation-recovery.md",
        "docs/verification-matrix.md",
        "specs/README.md",
        "AGENTS.md",
        "specs/061-source-preparation-operator-recovery/spec.md",
        "specs/061-source-preparation-operator-recovery/contracts/operator.md",
    ):
        path = ROOT / name
        # Markdown links and the plain-text paths in the "Amended by SPEC062" notes.
        for target in re.findall(rf"[^\s()\[\]]*{FEATURE_DIR_NAME}/[^\s()\[\]#]*?\.md", _read(path)):
            checked += 1
            assert (path.parent / target).resolve().is_file(), (name, target)
    assert checked >= 8


def test_spec061_fr005_carries_a_spec062_note_that_unblock_also_stores_operator_released():
    [line] = _lines_containing(SPEC061_SPEC, "**FR-005**")
    assert "Amended by SPEC062" in line and "operator_released" in line and "unblock" in line
    assert FEATURE_DIR_NAME in line


def test_skill_response_contract_lists_operator_released_among_the_status_reasons():
    path = ROOT / ".agents/skills/source-preparation/references/response-contract.md"
    [line] = _lines_containing(path, "Reasons accepted/processing/")
    assert "operator_released" in line.split("Reasons", 1)[1].split("Stage", 1)[0]


def test_recovery_doc_says_a_hand_edited_attention_required_row_with_a_released_slot_has_no_command():
    section = _section(_read(PROCEDURE), "Unblock a source")
    [line] = [line for line in section.splitlines() if "hand-edited" in line]
    for term in ("attention_required", "released slot", "`not_blocking`", "`slot_not_held`", "no operator command"):
        assert term in line, term
