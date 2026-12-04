"""SPEC061 operator release of a stuck preparation slot, with owned stores and a liveness seam."""

import importlib.util
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tests.test_source_preparation import URL
from tests.test_source_preparation_jobs import plan

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "recover_source_preparation.py"
LATER = timedelta(seconds=121)


def ledger():
    from corpus_ingest_core import source_preparation_jobs

    return source_preparation_jobs


def recovery():
    from corpus_ingest_core import source_preparation_recovery

    return source_preparation_recovery


def store(data_dir):
    return data_dir / "preparation-jobs" / "jobs.sqlite3"


def snapshot(data_dir):
    directory = data_dir / "preparation-jobs"
    return sorted((p.name, p.read_bytes()) for p in directory.iterdir()) if directory.exists() else None


def stale(monkeypatch, delta=LATER):
    jobs = ledger()
    now = datetime.now(UTC) + delta
    monkeypatch.setattr(jobs, "utc_now", lambda: now)
    return now


def observe(monkeypatch, state):
    seen = []
    monkeypatch.setattr(recovery(), "observe_process", lambda pid: seen.append(pid) or state)
    return seen


def stuck(state):
    """Admit one job and leave it in one of the three stuck states."""
    jobs = ledger()
    job, _ = jobs.admit(plan())
    if state == "claimed":
        jobs.claim(job["job_id"])
    elif state == "uncertain":
        jobs.uncertain_launch(job["job_id"])
    return jobs.load(job["job_id"])


def confirm(job_id, **kwargs):
    return recovery().release(job_id, confirm=True, worker_stopped_ack=job_id, **kwargs)


@pytest.mark.parametrize("state", ["claimed", "uncertain", "queued"])
def test_each_stuck_state_is_released_by_one_confirmed_call(tmp_data_dirs, monkeypatch, state):
    jobs = ledger()
    job = stuck(state)
    with pytest.raises(jobs.PreparationError, match="busy"):
        jobs.admit(plan("987654321"))
    stale(monkeypatch)
    observe(monkeypatch, "not_running")
    result = confirm(job["job_id"])
    assert result["refusal"] is None and result["released"] is True
    stored = jobs.load(job["job_id"])
    assert (stored["status"], stored["reason"], stored["slot_state"]) == ("failed", "operator_released", "released")
    for key in ("heartbeat_at", "worker_pid", "stage", "plan", "owner_token", "created_at", "readiness_verified_at"):
        assert stored[key] == job[key]
    assert stored["updated_at"] != job["updated_at"]
    with sqlite3.connect(store(tmp_data_dirs)) as connection:
        assert connection.execute("SELECT slot FROM jobs WHERE job_id=?", (job["job_id"],)).fetchone() == (None,)
    other, created = jobs.admit(plan("987654321"))
    assert created and other["job_id"] != job["job_id"]


def test_preview_reports_state_and_writes_nothing(tmp_data_dirs, monkeypatch):
    job = stuck("claimed")
    stale(monkeypatch)
    seen = observe(monkeypatch, "not_running")
    before = snapshot(tmp_data_dirs)
    result = recovery().release(job["job_id"])
    assert snapshot(tmp_data_dirs) == before
    assert seen == [job["worker_pid"]]
    assert set(result) == {
        "job_id",
        "status",
        "stage",
        "reason",
        "slot_state",
        "heartbeat_age_seconds",
        "worker_pid",
        "worker_process",
        "leftover_partial_files",
        "releasable",
        "refusal",
        "would_change",
    }
    assert result["job_id"] == job["job_id"] and result["status"] == "queued" and result["slot_state"] == "active"
    assert result["worker_pid"] == job["worker_pid"] and result["worker_process"] == "not_running"
    assert result["heartbeat_age_seconds"] > 120 and result["leftover_partial_files"] == []
    assert result["releasable"] is True and result["refusal"] is None
    assert result["would_change"] == {"status": "failed", "reason": "operator_released", "slot_state": "released"}


def test_real_observation_distinguishes_running_and_exited_processes():
    import os
    import subprocess
    import sys

    assert recovery().observe_process(os.getpid()) == "running"
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait(timeout=20)
    assert recovery().observe_process(child.pid) == "not_running"


def test_preview_of_missing_store_creates_nothing(tmp_data_dirs):
    result = recovery().release("a" * 32)
    assert result["refusal"] == "not_found" and result["releasable"] is False
    assert not (tmp_data_dirs / "preparation-jobs").exists()


def test_queued_job_without_pid_is_not_observed(tmp_data_dirs, monkeypatch):
    job = stuck("queued")
    stale(monkeypatch)
    seen = observe(monkeypatch, "running")
    result = recovery().release(job["job_id"])
    assert seen == [] and result["worker_process"] == "not_recorded" and result["releasable"] is True


def _corrupt(data_dir, job):
    with sqlite3.connect(store(data_dir)) as connection:
        connection.execute("UPDATE jobs SET payload = ?", (json.dumps({"job_id": job["job_id"]}),))


@pytest.mark.parametrize(
    "case,expected",
    [
        ("bad_job_id", "invalid_request"),
        ("wrong_stopped_ack", "invalid_request"),
        ("malformed_pid_ack", "invalid_request"),
        ("missing_job", "not_found"),
        ("corrupt_row", "store_unavailable"),
        ("slot_released", "slot_not_held"),
        ("future_timestamp", "clock_ambiguous"),
        ("fresh_heartbeat", "heartbeat_fresh"),
        ("process_running", "worker_running"),
        ("process_unknown", "worker_running"),
        ("pid_ack_other_pid", "worker_running"),
        ("no_stopped_ack", "acknowledgement_required"),
    ],
)
def test_every_refusal_leaves_store_byte_identical(tmp_data_dirs, monkeypatch, case, expected):
    jobs = ledger()
    job = stuck("claimed")
    job_id = job["job_id"]
    kwargs = dict(confirm=True, worker_stopped_ack=job_id)
    state = "not_running"
    if case != "fresh_heartbeat":
        stale(monkeypatch)
    if case == "bad_job_id":
        job_id = "A" * 32
        kwargs["worker_stopped_ack"] = job_id
    elif case == "wrong_stopped_ack":
        kwargs["worker_stopped_ack"] = "f" * 32
    elif case == "malformed_pid_ack":
        kwargs["pid_reused_ack"] = "12x"
    elif case == "missing_job":
        job_id = "f" * 32
        kwargs["worker_stopped_ack"] = job_id
    elif case == "corrupt_row":
        _corrupt(tmp_data_dirs, job)
    elif case == "slot_released":
        jobs.update(job_id, job["owner_token"], status="failed", reason="execution_failed", release=True)
    elif case == "future_timestamp":
        monkeypatch.setattr(jobs, "utc_now", lambda: datetime.fromisoformat(job["created_at"]) - timedelta(seconds=1))
    elif case == "process_running":
        state = "running"
    elif case == "process_unknown":
        state = "unknown"
    elif case == "pid_ack_other_pid":
        state = "running"
        kwargs["pid_reused_ack"] = job["worker_pid"] + 1
    elif case == "no_stopped_ack":
        kwargs.pop("worker_stopped_ack")
    observe(monkeypatch, state)
    before = snapshot(tmp_data_dirs)
    result = recovery().release(job_id, **kwargs)
    assert result["refusal"] == expected and result["releasable"] is False
    assert "released" not in result
    assert snapshot(tmp_data_dirs) == before


def test_pid_reused_ack_naming_the_recorded_pid_overrides_running(tmp_data_dirs, monkeypatch):
    jobs = ledger()
    job = stuck("claimed")
    stale(monkeypatch)
    observe(monkeypatch, "running")
    assert recovery().release(job["job_id"], pid_reused_ack=job["worker_pid"])["releasable"] is True
    result = confirm(job["job_id"], pid_reused_ack=str(job["worker_pid"]))
    assert result["released"] is True and jobs.load(job["job_id"])["reason"] == "operator_released"


def test_unknown_observation_is_overridden_only_by_matching_pid(tmp_data_dirs, monkeypatch):
    job = stuck("claimed")
    stale(monkeypatch)
    observe(monkeypatch, "unknown")
    assert recovery().release(job["job_id"])["refusal"] == "worker_running"
    assert confirm(job["job_id"], pid_reused_ack=job["worker_pid"])["released"] is True


def test_confirm_repeats_checks_inside_the_write_transaction(tmp_data_dirs, monkeypatch):
    """A worker heartbeat that lands after the observation still refuses the release."""
    jobs = ledger()
    job = stuck("claimed")
    stale(monkeypatch)
    before_update = []

    def late_heartbeat(pid):
        before_update.append(pid)
        jobs.update(job["job_id"], job["owner_token"], status="downloading")
        return "not_running"

    monkeypatch.setattr(recovery(), "observe_process", late_heartbeat)
    result = confirm(job["job_id"])
    assert before_update and result["refusal"] == "heartbeat_fresh"
    assert jobs.load(job["job_id"])["slot_state"] == "active"


def test_late_worker_update_and_claim_are_refused_after_release(tmp_data_dirs, monkeypatch):
    jobs = ledger()
    claimed = stuck("claimed")
    stale(monkeypatch)
    observe(monkeypatch, "not_running")
    confirm(claimed["job_id"])
    before = snapshot(tmp_data_dirs)
    with pytest.raises(jobs.PreparationError, match="owner_unavailable"):
        jobs.update(claimed["job_id"], claimed["owner_token"], status="transcribing")
    with pytest.raises(jobs.PreparationError, match="owner_unavailable"):
        jobs.claim(claimed["job_id"])
    assert snapshot(tmp_data_dirs) == before


def test_queued_job_released_before_claim_cannot_be_claimed_late(tmp_data_dirs, monkeypatch):
    jobs = ledger()
    job = stuck("queued")
    stale(monkeypatch)
    confirm(job["job_id"])
    with pytest.raises(jobs.PreparationError, match="owner_unavailable"):
        jobs.claim(job["job_id"])


def test_released_job_is_inspected_with_its_stored_reason(tmp_data_dirs, monkeypatch):
    jobs = ledger()
    job = stuck("uncertain")
    stale(monkeypatch)
    confirm(job["job_id"])
    status = jobs.inspect(job["job_id"])
    assert (status["status"], status["reason"], status["transcript_ready"]) == ("failed", "operator_released", False)


def _submitted(monkeypatch):
    from corpus_ingest_core import source_preparation as core

    monkeypatch.setattr(core, "launch_worker", lambda _: None)
    preview = core.prepare_learning_source(URL)
    return core.prepare_learning_source(URL, confirm=True, expected_plan_id=preview["plan_id"])


def test_same_source_after_release_is_not_blocked_by_previous_outcome(configured_source, monkeypatch):
    from corpus_ingest_core import source_preparation as core

    submitted = _submitted(monkeypatch)
    stale(monkeypatch)
    assert confirm(submitted["job_id"])["released"] is True
    result = core.prepare_learning_source(URL)
    assert result["status"] == "action_available" and result["reason"] == "preparation_needed"


def test_same_source_after_release_still_blocked_by_leftover_partial(configured_source, monkeypatch):
    from corpus_ingest_core import source_preparation as core
    from corpus_ingest_core import storage

    submitted = _submitted(monkeypatch)
    paths = storage.transcript_asset_paths("x-demo", "123456789", "Demo")
    paths.json_path.parent.mkdir(parents=True, exist_ok=True)
    leftover = paths.text_path.with_suffix(".txt.part")
    leftover.write_bytes(b"preserve")
    stale(monkeypatch)
    preview = recovery().release(submitted["job_id"])
    assert preview["leftover_partial_files"] == [leftover.name]
    assert confirm(submitted["job_id"])["leftover_partial_files"] == [leftover.name]
    result = core.prepare_learning_source(URL)
    assert result["status"] == "blocked" and result["reason"] == "partial_artifacts"
    assert leftover.read_bytes() == b"preserve"


def _cli():
    spec = importlib.util.spec_from_file_location("recover_source_preparation_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(capsys, argv):
    code = _cli().main(argv)
    out = capsys.readouterr().out
    return code, out, json.loads(out)


def test_cli_preview_refusal_and_success(tmp_data_dirs, monkeypatch, capsys):
    job = stuck("claimed")
    job_id = job["job_id"]
    stale(monkeypatch)
    observe(monkeypatch, "not_running")
    before = snapshot(tmp_data_dirs)
    code, out, preview = _run(capsys, ["release", job_id])
    assert code == 0 and preview["releasable"] is True and snapshot(tmp_data_dirs) == before
    code, out, refused = _run(capsys, ["release", job_id, "--confirm"])
    assert code == 1 and refused["refusal"] == "acknowledgement_required" and snapshot(tmp_data_dirs) == before
    code, out, refused = _run(capsys, ["release", job_id, "--confirm", "--worker-stopped-ack", "f" * 32])
    assert code == 1 and refused["refusal"] == "invalid_request"
    code, out, released = _run(capsys, ["release", job_id, "--confirm", "--worker-stopped-ack", job_id])
    assert code == 0 and released["released"] is True and released["reason"] == "operator_released"
    for secret in (job["owner_token"], job["plan"]["plan_id"], job["canonical_url"], str(tmp_data_dirs)):
        assert secret not in out
    assert "plan" not in released


def test_cli_pid_reused_ack_and_missing_store(tmp_data_dirs, monkeypatch, capsys):
    code, _, missing = _run(capsys, ["release", "a" * 32])
    assert code == 1 and missing["refusal"] == "not_found"
    assert not (tmp_data_dirs / "preparation-jobs").exists()
    job = stuck("claimed")
    stale(monkeypatch)
    observe(monkeypatch, "running")
    pid = str(job["worker_pid"])
    argv = ["release", job["job_id"], "--confirm", "--worker-stopped-ack", job["job_id"]]
    code, _, refused = _run(capsys, argv)
    assert code == 1 and refused["refusal"] == "worker_running"
    code, _, released = _run(capsys, [*argv, "--pid-reused-ack", pid])
    assert code == 0 and released["released"] is True
