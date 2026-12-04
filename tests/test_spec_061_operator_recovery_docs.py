"""SPEC061 planning and documentation integrity; does not certify runtime behavior."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FEATURE = ROOT / "specs/061-source-preparation-operator-recovery"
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


def test_spec061_package_is_complete_without_template_residue():
    for name in (
        "spec.md",
        "plan.md",
        "tasks.md",
        "contracts/operator.md",
        "checklists/requirements.md",
    ):
        path = FEATURE / name
        assert path.is_file(), name
        text = _read(path)
        for marker in ["[FEATURE NAME]", "[DATE]", "NEEDS CLARIFICATION", "ACTION REQUIRED", "TBD", "TODO"]:
            assert marker not in text, (name, marker)


def test_spec061_requirements_and_success_criteria_have_tasks():
    spec = _read(FEATURE / "spec.md")
    tasks = _read(FEATURE / "tasks.md")
    requirements = set(re.findall(r"FR-\d{3}", spec))
    criteria = set(re.findall(r"SC-\d{3}", spec))
    assert len(requirements) == 12 and len(criteria) == 5
    assert requirements <= set(re.findall(r"FR-\d{3}", tasks))
    assert criteria <= set(re.findall(r"SC-\d{3}", tasks))
    task_ids = re.findall(r"^- \[[ xX]\] (T\d{3}) ", tasks, re.MULTILINE)
    assert task_ids and len(task_ids) == len(set(task_ids))


def test_spec061_is_discoverable_from_agents_and_registry():
    for path in ("AGENTS.md", "specs/README.md"):
        assert "061-source-preparation-operator-recovery" in _read(ROOT / path), path


def test_spec061_procedure_documents_the_contract_interface():
    text = _read(PROCEDURE)
    contract = _read(FEATURE / "contracts/operator.md")
    for reason in REFUSAL_REASONS:
        assert f"`{reason}`" in contract, reason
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
    matrix = _read(ROOT / "docs/verification-matrix.md")
    assert "tests/test_source_preparation_recovery.py" in matrix
    assert "tests/test_spec_061_operator_recovery_docs.py" in matrix


def test_spec054_amendments_keep_original_wording_and_name_spec061():
    model = _read(ROOT / "specs/054-source-preparation-jobs/data-model.md")
    worker = _read(ROOT / "specs/054-source-preparation-jobs/contracts/worker.md")
    for phrase in (
        "no TTL purge",
        "without deleting history",
        "require operator handling outside this phase",
        "history is never purged",
    ):
        assert phrase in model, phrase
    for phrase in ("no automatic recovery executor", "history is never purged"):
        assert phrase in worker, phrase
    for text in (model, worker):
        assert "SPEC061" in text and "2026-12-04" in text


NEVER_DELETED_PHRASES = (
    "never purged",
    "retained without purge",
    "never deleted",
    "no TTL purge",
    "without deleting history",
)


def test_spec054_never_purged_statements_all_carry_the_spec061_note():
    unamended = []
    for path in sorted((ROOT / "specs/054-source-preparation-jobs").rglob("*.md")):
        for number, line in enumerate(_read(path).splitlines(), start=1):
            if any(phrase in line for phrase in NEVER_DELETED_PHRASES) and "SPEC061" not in line:
                unamended.append(f"{path.relative_to(ROOT).as_posix()}:{number}")
    assert not unamended, unamended
