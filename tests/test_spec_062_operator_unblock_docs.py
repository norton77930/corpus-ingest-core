"""SPEC062 documentation integrity; does not certify runtime behavior."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROCEDURE = ROOT / "docs/source-preparation-recovery.md"
COMMAND = "python scripts/recover_source_preparation.py unblock <job_id>"
CONTRACT_FIELDS = (
    "job_id",
    "status",
    "reason",
    "slot_state",
    "updated_at",
    "newest_of_source",
    "leftover_partial_files",
    "unblockable",
    "refusal",
    "would_change",
    "changed",
    "previous_reason",
)
CONTRACT_REFUSALS = (
    "invalid_request",
    "not_found",
    "store_unavailable",
    "slot_held",
    "not_newest",
    "not_blocking",
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    start = text.index(f"\n## {heading}\n")
    end = text.find("\n## ", start + 1)
    return text[start:] if end == -1 else text[start:end]


def _lines_containing(path: Path, marker: str) -> list[str]:
    return [line for line in _read(path).splitlines() if marker in line]


def test_recovery_doc_documents_the_unblock_contract():
    text = _read(PROCEDURE)
    assert "## Unblock a source" in text
    assert text.index("## Release a slot") < text.index("## Unblock a source") < text.index("## Archive finished jobs")
    section = _section(text, "Unblock a source")
    assert COMMAND in section
    assert "--confirm" in section
    for field in CONTRACT_FIELDS:
        assert f"`{field}`" in section, field
    positions = [section.index(f"`{reason}`") for reason in CONTRACT_REFUSALS]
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


def test_skill_response_contract_lists_operator_released_among_the_status_reasons():
    path = ROOT / ".agents/skills/source-preparation/references/response-contract.md"
    [line] = _lines_containing(path, "Reasons accepted/processing/")
    assert "operator_released" in line.split("Reasons", 1)[1].split("Stage", 1)[0]


def test_recovery_doc_says_a_hand_edited_attention_required_row_with_a_released_slot_has_no_command():
    section = _section(_read(PROCEDURE), "Unblock a source")
    [line] = [line for line in section.splitlines() if "hand-edited" in line]
    for term in ("attention_required", "released slot", "`not_blocking`", "`slot_not_held`", "no operator command"):
        assert term in line, term
