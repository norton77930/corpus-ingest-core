"""SPEC061 documentation integrity; does not certify runtime behavior."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROCEDURE = ROOT / "docs/source-preparation-recovery.md"

REFUSAL_REASONS = (
    "invalid_request",
    "not_found",
    "store_unavailable",
    "slot_not_held",
    "clock_ambiguous",
    "heartbeat_fresh",
    "worker_running",
    "acknowledgement_required",
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_spec061_procedure_documents_the_contract_interface():
    text = _read(PROCEDURE)
    for reason in REFUSAL_REASONS:
        assert reason in text, reason
    for term in (
        "scripts/recover_source_preparation.py",
        "release",
        "archive",
        "--confirm",
        "--worker-stopped-ack",
        "--pid-reused-ack",
        "operator_released",
        "scripts/run_source_preparation_worker.py",
        "leftover_partial_files",
        "no MCP tool",
    ):
        assert term in text, term


def test_spec061_existing_statements_point_to_the_procedure():
    for path in (
        "docs/api.md",
        "docs/mcp-usage.md",
        ".agents/skills/source-preparation/SKILL.md",
        ".agents/skills/source-preparation/references/response-contract.md",
    ):
        text = _read(ROOT / path)
        assert "source-preparation-recovery.md" in text, path
