"""SPEC061 operator release of a stuck slot and archive of finished jobs, with owned stores and seams."""

import hashlib
import importlib.util
import io
import json
import re
import sqlite3
import sys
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


# Archive (US3, FR-008, FR-009)

COLUMNS = ("job_id", "source_key", "plan_id", "context_digest", "payload")


def rows(data_dir):
    query = "SELECT job_id, source_key, plan_id, context_digest, payload FROM jobs ORDER BY rowid"
    with sqlite3.connect(store(data_dir)) as connection:
        return [dict(zip(COLUMNS, row, strict=True)) for row in connection.execute(query)]


def terminal(source):
    jobs = ledger()
    job, _ = jobs.admit(plan(source))
    jobs.refuse_launch(job["job_id"])
    return job["job_id"]


def populate(monkeypatch, *, slot_holder):
    """A: three terminal rows; B: its only row terminal; D: operator-released, then terminal; C: terminal, then holder."""
    jobs = ledger()
    ids = {name: terminal("111111111") for name in ("A1", "A2", "A3")}
    ids["B"] = terminal("222222222")
    released, _ = jobs.admit(plan("444444444"))
    stale(monkeypatch)
    assert confirm(released["job_id"])["released"] is True
    ids["D1"] = released["job_id"]
    ids["D2"] = terminal("444444444")
    ids["C1"] = terminal("333333333")
    if slot_holder:
        ids["C2"] = jobs.admit(plan("333333333"))[0]["job_id"]
    return ids


def archive_files(data_dir):
    directory = data_dir / "preparation-jobs" / "archive"
    return sorted(directory.iterdir()) if directory.exists() else []


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="ascii").splitlines()]


def test_archive_restores_admission_at_the_job_limit(tmp_data_dirs, monkeypatch):
    jobs = ledger()
    ids = populate(monkeypatch, slot_holder=False)
    monkeypatch.setattr(jobs, "MAX_JOBS", len(ids))
    with pytest.raises(jobs.PreparationError, match="capacity_exceeded"):
        jobs.admit(plan("555555555"))
    original = rows(tmp_data_dirs)
    result = recovery().archive(confirm=True)
    assert result["refusal"] is None and result["archived"] == 7 and result["retained"] == 0
    [archive] = archive_files(tmp_data_dirs)
    assert result["archive_file"] == "preparation-jobs/archive/" + archive.name
    assert re.fullmatch(r"jobs-archive-\d{8}T\d{6}Z-[0-9a-f]{8}\.jsonl", archive.name)
    assert result["archive_sha256"] == hashlib.sha256(archive.read_bytes()).hexdigest()
    archived = lines(archive)
    assert [line["job_id"] for line in archived] == [ids[name] for name in ("A1", "A2", "A3", "B", "D1", "D2", "C1")]
    assert all(list(line) == list(COLUMNS) for line in archived)
    remaining = rows(tmp_data_dirs)
    assert remaining == []
    assert sorted(archived + remaining, key=lambda r: r["job_id"]) == sorted(original, key=lambda r: r["job_id"])
    assert len(archived) + len(remaining) == len(original)
    assert jobs.admit(plan("555555555"))[1] is True


def test_archive_keeps_slot_holder_and_moves_non_blocking_newest_rows(tmp_data_dirs, monkeypatch):
    jobs = ledger()
    ids = populate(monkeypatch, slot_holder=True)
    assert jobs.load(ids["D1"])["reason"] == "operator_released"
    result = recovery().archive(confirm=True)
    assert result["archived"] == 7 and result["retained"] == 1
    assert {row["job_id"] for row in rows(tmp_data_dirs)} == {ids["C2"]}
    assert jobs.active_job()["job_id"] == ids["C2"]
    assert jobs.load(ids["D1"]) is None and jobs.inspect(ids["A1"])["reason"] == "not_found"
    assert jobs.source_history("x-video:https://x.com/demo/status/111111111") is None
    assert jobs.source_history("x-video:https://x.com/demo/status/333333333")["job_id"] == ids["C2"]


def test_archive_preview_writes_nothing(tmp_data_dirs, monkeypatch):
    jobs = ledger()
    populate(monkeypatch, slot_holder=True)
    before = snapshot(tmp_data_dirs)
    result = recovery().archive()
    assert result == dict(
        candidates=7,
        retained=1,
        job_limit=jobs.MAX_JOBS,
        archive_directory="preparation-jobs/archive",
        would_change=True,
        refusal=None,
    )
    assert snapshot(tmp_data_dirs) == before
    assert not (tmp_data_dirs / "preparation-jobs" / "archive").exists()


def test_archive_without_store_or_candidates_writes_nothing(tmp_data_dirs):
    assert recovery().archive()["candidates"] == 0
    result = recovery().archive(confirm=True)
    assert result == dict(archived=0, retained=0, archive_file=None, archive_sha256=None, refusal=None)
    assert not (tmp_data_dirs / "preparation-jobs").exists()
    finished("111111111")  # its only row still blocks the source, so it is no candidate
    before = snapshot(tmp_data_dirs)
    assert recovery().archive()["would_change"] is False
    result = recovery().archive(confirm=True)
    assert result == dict(archived=0, retained=1, archive_file=None, archive_sha256=None, refusal=None)
    assert snapshot(tmp_data_dirs) == before


def _fail_write(*_args):
    raise OSError("injected write failure")


@pytest.mark.parametrize("stage", ["write", "read_back"])
def test_archive_file_failure_removes_nothing_and_its_file(tmp_data_dirs, monkeypatch, stage):
    populate(monkeypatch, slot_holder=True)
    original = rows(tmp_data_dirs)
    if stage == "write":
        monkeypatch.setattr(recovery(), "_write_bytes", _fail_write)
    else:
        monkeypatch.setattr(recovery(), "_read_archive", lambda path: path.read_bytes().replace(b"x-video", b"y", 1))
    result = recovery().archive(confirm=True)
    assert result == dict(
        archived=0, retained=None, archive_file=None, archive_sha256=None, refusal="archive_write_failed"
    )
    assert rows(tmp_data_dirs) == original
    assert archive_files(tmp_data_dirs) == []


class _FakeOs:
    """The recovery module's `os` with a chosen `name`; directory opens, fsyncs and closes are faked and logged.

    Patching this one module attribute (not the global `os.name`) keeps pathlib intact on every platform.
    """

    _DIRECTORY_FD = 987654

    def __init__(self, real, name, events, *, fail_directory_sync=False):
        self._real = real
        self.name = name
        self.events = events
        self.fail_directory_sync = fail_directory_sync

    def __getattr__(self, attribute):
        return getattr(self._real, attribute)

    def open(self, path, flags, *args, **kwargs):
        if Path(path).is_dir():
            self.events.append(("open_directory", Path(path), flags))
            return self._DIRECTORY_FD
        return self._real.open(path, flags, *args, **kwargs)

    def fsync(self, descriptor):
        if descriptor != self._DIRECTORY_FD:
            self.events.append(("fsync_file",))
            return self._real.fsync(descriptor)
        self.events.append(("fsync_directory",))
        if self.fail_directory_sync:
            raise OSError("injected directory sync failure")
        return None

    def close(self, descriptor):
        if descriptor != self._DIRECTORY_FD:
            return self._real.close(descriptor)
        self.events.append(("close_directory",))
        return None


def fake_os(monkeypatch, name, **options):
    module = recovery()
    events = []
    monkeypatch.setattr(module, "os", _FakeOs(module.os, name, events, **options))
    return events


def test_archive_syncs_the_archive_directory_after_the_file_on_posix(tmp_data_dirs, monkeypatch):
    populate(monkeypatch, slot_holder=True)
    events = fake_os(monkeypatch, "posix")
    result = recovery().archive(confirm=True)
    assert result["refusal"] is None and result["archived"] == 7
    assert [event[0] for event in events] == ["fsync_file", "open_directory", "fsync_directory", "close_directory"]
    assert events[1][1] == tmp_data_dirs / "preparation-jobs" / "archive"
    assert events[1][2] & recovery().os.O_RDONLY == recovery().os.O_RDONLY
    [archive] = archive_files(tmp_data_dirs)
    assert result["archive_file"] == "preparation-jobs/archive/" + archive.name


def test_archive_directory_sync_failure_removes_nothing_and_its_file(tmp_data_dirs, monkeypatch):
    populate(monkeypatch, slot_holder=True)
    original = rows(tmp_data_dirs)
    events = fake_os(monkeypatch, "posix", fail_directory_sync=True)
    result = recovery().archive(confirm=True)
    assert result == dict(
        archived=0, retained=None, archive_file=None, archive_sha256=None, refusal="archive_write_failed"
    )
    assert rows(tmp_data_dirs) == original
    assert archive_files(tmp_data_dirs) == []
    assert [event[0] for event in events][-2:] == ["fsync_directory", "close_directory"]


def test_archive_does_not_open_the_directory_on_windows(tmp_data_dirs, monkeypatch):
    populate(monkeypatch, slot_holder=True)
    events = fake_os(monkeypatch, "nt")
    result = recovery().archive(confirm=True)
    assert result["refusal"] is None and result["archived"] == 7
    assert [event[0] for event in events] == ["fsync_file"]


def test_archive_delete_failure_rolls_back_and_keeps_the_file(tmp_data_dirs, monkeypatch):
    jobs = ledger()
    populate(monkeypatch, slot_holder=True)
    original = rows(tmp_data_dirs)
    delete = jobs._delete_archived

    def delete_then_fail(connection, selected):
        delete(connection, selected)
        raise sqlite3.OperationalError("injected")

    monkeypatch.setattr(jobs, "_delete_archived", delete_then_fail)
    result = recovery().archive(confirm=True)
    assert result["refusal"] == "store_unavailable" and result["archived"] == 0
    assert rows(tmp_data_dirs) == original
    [archive] = archive_files(tmp_data_dirs)
    assert result["archive_file"] == "preparation-jobs/archive/" + archive.name
    assert result["archive_sha256"] == hashlib.sha256(archive.read_bytes()).hexdigest()
    assert len(lines(archive)) == 7


@pytest.mark.parametrize("invalid", ["B", "A1", "A2"])  # A1, A2: older rows of a source, archive candidates
def test_invalid_row_anywhere_refuses_and_changes_nothing(tmp_data_dirs, monkeypatch, invalid):
    ids = populate(monkeypatch, slot_holder=True)
    with sqlite3.connect(store(tmp_data_dirs)) as connection:
        connection.execute("UPDATE jobs SET payload=? WHERE job_id=?", ("{}", ids[invalid]))
    before = snapshot(tmp_data_dirs)
    assert recovery().archive()["refusal"] == "store_unavailable"
    result = recovery().archive(confirm=True)
    assert result["refusal"] == "store_unavailable" and result["archived"] == 0
    assert snapshot(tmp_data_dirs) == before
    assert not (tmp_data_dirs / "preparation-jobs" / "archive").exists()


@pytest.mark.parametrize("kind", ["file", "link"])
def test_unsafe_archive_destination_refuses(tmp_data_dirs, monkeypatch, kind):
    populate(monkeypatch, slot_holder=True)
    destination = tmp_data_dirs / "preparation-jobs" / "archive"
    target = tmp_data_dirs / "elsewhere"
    target.mkdir()
    if kind == "file":
        destination.write_bytes(b"not a directory")
    else:
        try:
            destination.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError):
            pytest.skip("this platform does not let the test create a directory link")
    original = rows(tmp_data_dirs)
    assert recovery().archive()["refusal"] == "unsafe_path"
    result = recovery().archive(confirm=True)
    assert result["refusal"] == "unsafe_path" and result["archived"] == 0
    assert rows(tmp_data_dirs) == original
    assert list(target.iterdir()) == []


def test_kill_between_sync_and_commit_leaves_ledger_and_rerun_archives_again(tmp_data_dirs):
    import os
    import subprocess
    import sys

    for source in ("111111111", "111111111", "222222222"):
        terminal(source)
    original = rows(tmp_data_dirs)
    script = tmp_data_dirs / "killed_archive.py"
    script.write_text(
        "import os\n"
        "from corpus_ingest_core import source_preparation_jobs as j, source_preparation_recovery as r\n"
        "delete = j._delete_archived\n"
        "def killed(connection, selected):\n"
        "    delete(connection, selected)\n"
        "    os._exit(3)\n"
        "j._delete_archived = killed\n"
        "r.archive(confirm=True)\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["CORPUS_INGEST_DATA_DIR"] = str(tmp_data_dirs)
    environment["PYTHONPATH"] = str(ROOT / "src")
    process = subprocess.run([sys.executable, str(script)], env=environment, capture_output=True, timeout=60)
    assert process.returncode == 3, process.stderr
    [first] = archive_files(tmp_data_dirs)
    assert [line["job_id"] for line in lines(first)] == [row["job_id"] for row in original]
    assert rows(tmp_data_dirs) == original
    result = recovery().archive(confirm=True)
    assert result["archived"] == len(original) and result["retained"] == 0
    [second] = [path for path in archive_files(tmp_data_dirs) if path != first]
    assert lines(second) == lines(first)
    assert rows(tmp_data_dirs) == []


# Narrowed retention (owner ruling 2026-12-04, review finding I1): a finished row
# stays only while admission would still consult it to block its source.


def finished(source, reason="execution_failed"):
    """One released row: ``transcript_ready`` when reason is ``validated``, otherwise failed with that reason."""
    jobs = ledger()
    job, _ = jobs.admit(plan(source))
    owned = jobs.claim(job["job_id"])
    if reason == "validated":
        jobs.update(job["job_id"], owned["owner_token"], status="validating")
        jobs.update(job["job_id"], owned["owner_token"], status="transcript_ready", release=True)
    else:
        jobs.update(job["job_id"], owned["owner_token"], status="failed", reason=reason, release=True)
    return job["job_id"]


def key(source):
    return f"x-video:https://x.com/demo/status/{source}"


def test_archive_frees_a_full_store_of_one_finished_job_per_source(tmp_data_dirs, monkeypatch):
    jobs = ledger()
    monkeypatch.setattr(jobs, "MAX_JOBS", 3)
    ids = [finished(source, "validated") for source in ("111111111", "222222222", "333333333")]
    with pytest.raises(jobs.PreparationError, match="capacity_exceeded"):
        jobs.admit(plan("555555555"))
    original = rows(tmp_data_dirs)
    assert recovery().archive()["candidates"] == 3
    result = recovery().archive(confirm=True)
    assert result["refusal"] is None and (result["archived"], result["retained"]) == (3, 0)
    [archive] = archive_files(tmp_data_dirs)
    archived, remaining = lines(archive), rows(tmp_data_dirs)
    assert [line["job_id"] for line in archived] == ids and remaining == []
    assert archived + remaining == original
    assert jobs.admit(plan("555555555"))[1] is True


def test_archive_keeps_a_blocking_newest_row_and_its_source_stays_blocked(configured_source, monkeypatch):
    from corpus_ingest_core import source_preparation as core

    jobs = ledger()
    older = _submitted(monkeypatch)["job_id"]
    jobs.refuse_launch(older)
    newest = _submitted(monkeypatch)["job_id"]
    owned = jobs.claim(newest)
    jobs.update(newest, owned["owner_token"], status="failed", reason="execution_failed", release=True)
    assert core.prepare_learning_source(URL)["reason"] == "previous_outcome_unconfirmed"
    result = recovery().archive(confirm=True)
    assert (result["archived"], result["retained"]) == (1, 1)
    assert jobs.load(older) is None and jobs.load(newest)["reason"] == "execution_failed"
    blocked = core.prepare_learning_source(URL)
    assert (blocked["status"], blocked["reason"]) == ("blocked", "previous_outcome_unconfirmed")


def test_archive_moves_newest_rows_with_exempt_reasons(tmp_data_dirs, monkeypatch):
    jobs = ledger()
    launch_failed = terminal("111111111")
    blocking = finished("333333333")
    released, _ = jobs.admit(plan("222222222"))
    stale(monkeypatch)
    assert confirm(released["job_id"])["released"] is True
    assert recovery().archive()["candidates"] == 2
    result = recovery().archive(confirm=True)
    assert (result["archived"], result["retained"]) == (2, 1)
    [archive] = archive_files(tmp_data_dirs)
    assert [line["job_id"] for line in lines(archive)] == [launch_failed, released["job_id"]]
    assert [row["job_id"] for row in rows(tmp_data_dirs)] == [blocking]


def test_archive_never_changes_whether_a_source_is_blocked(tmp_data_dirs, monkeypatch):
    jobs = ledger()
    finished("111111111")
    terminal("111111111")
    terminal("222222222")
    kept = [finished("222222222")]
    finished("333333333", "validated")
    finished("444444444", "validated")
    finished("444444444", "operator_released")
    finished("666666666", "validation_failed")
    kept.append(finished("666666666", "execution_failed"))
    kept.append(stuck("uncertain")["job_id"])
    sources = ("111111111", "222222222", "333333333", "444444444", "666666666", "123456789")
    before = {source: jobs.blocks_readmission(jobs.source_history(key(source))) for source in sources}
    assert before == {source: source in {"222222222", "666666666", "123456789"} for source in sources}
    assert recovery().archive(confirm=True)["retained"] == len(kept)
    assert {row["job_id"] for row in rows(tmp_data_dirs)} == set(kept)
    assert {source: jobs.blocks_readmission(jobs.source_history(key(source))) for source in sources} == before


def test_archive_of_the_newest_row_lets_a_later_admission_reuse_its_rowid(tmp_data_dirs, monkeypatch):
    jobs = ledger()
    blocking = finished("999999999")
    old_a = terminal("111111111")
    old_b = finished("222222222", "validated")
    before = snapshot(tmp_data_dirs)
    preview = recovery().archive()
    assert (preview["candidates"], preview["retained"]) == (2, 1) and snapshot(tmp_data_dirs) == before
    assert recovery().archive(confirm=True)["archived"] == 2
    new_a = finished("111111111", "validated")
    new_b = jobs.admit(plan("222222222"))[0]["job_id"]
    with sqlite3.connect(store(tmp_data_dirs)) as connection:
        rowids = dict(connection.execute("SELECT job_id, rowid FROM jobs").fetchall())
    assert (rowids[blocking], rowids[new_a], rowids[new_b]) == (1, 2, 3)  # 2 and 3 belonged to old_a and old_b
    assert jobs.source_history(key("111111111"))["job_id"] == new_a
    assert jobs.source_history(key("222222222"))["job_id"] == new_b and jobs.active_job()["job_id"] == new_b
    assert jobs.inspect(new_a)["status"] == "transcript_ready" and jobs.inspect(new_b)["status"] == "queued"
    assert jobs.inspect(old_a)["reason"] == "not_found" and jobs.inspect(old_b)["reason"] == "not_found"
    result = recovery().archive(confirm=True)
    assert (result["archived"], result["retained"]) == (1, 2)
    assert {row["job_id"] for row in rows(tmp_data_dirs)} == {blocking, new_b}
    assert jobs.active_job()["job_id"] == new_b


def test_cli_archive_preview_confirm_and_refusal(tmp_data_dirs, monkeypatch, capsys):
    ids = populate(monkeypatch, slot_holder=True)
    owner_tokens = [json.loads(row["payload"])["owner_token"] for row in rows(tmp_data_dirs)]
    before = snapshot(tmp_data_dirs)
    code, out, preview = _run(capsys, ["archive"])
    assert code == 0 and preview["candidates"] == 7 and snapshot(tmp_data_dirs) == before
    code, out, done = _run(capsys, ["archive", "--confirm"])
    assert code == 0 and done["archived"] == 7 and done["archive_file"].startswith("preparation-jobs/archive/")
    assert str(tmp_data_dirs) not in out and str(tmp_data_dirs).replace("\\", "\\\\") not in out
    assert not any(token in out for token in owner_tokens)
    with sqlite3.connect(store(tmp_data_dirs)) as connection:
        connection.execute("UPDATE jobs SET payload=? WHERE job_id=?", ("{}", ids["C2"]))
    code, out, refused = _run(capsys, ["archive", "--confirm"])
    assert code == 1 and refused["refusal"] == "store_unavailable"


# SPEC062 operator unblock of a source whose last job failed and freed its slot

BLOCKING_REASONS = ("execution_failed", "plan_changed", "transcription_runtime_unavailable", "validation_failed")
UNBLOCK_FIELDS = {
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
}


def stored_row(data_dir, job_id):
    """Every stored column of one row, with the payload decoded."""
    query = "SELECT rowid, job_id, source_key, plan_id, context_digest, payload, slot FROM jobs WHERE job_id=?"
    with sqlite3.connect(store(data_dir)) as connection:
        row = connection.execute(query, (job_id,)).fetchone()
    return None if row is None else (*row[:5], json.loads(row[5]), row[6])


def insert_newer_copy(data_dir, job_id):
    """A released, failed row of the same source inserted after ``job_id``; bypasses admission on purpose."""
    import uuid

    with sqlite3.connect(store(data_dir)) as connection:
        source_key, plan_id, context, payload = connection.execute(
            "SELECT source_key, plan_id, context_digest, payload FROM jobs WHERE job_id=?", (job_id,)
        ).fetchone()
        copy = json.loads(payload)
        copy.update(job_id=uuid.uuid4().hex, status="failed", reason="execution_failed", slot_state="released")
        connection.execute(
            "INSERT INTO jobs VALUES (?,?,?,?,?,NULL)", (copy["job_id"], source_key, plan_id, context, json.dumps(copy))
        )
    return copy["job_id"]


def unblock_case(data_dir, case):
    """Build the ledger for one refusal (or precedence) case; returns the job id to unblock."""
    if case == "slot_held":
        return stuck("claimed")["job_id"]
    if case == "slot_held_attention_required":
        return stuck("uncertain")["job_id"]
    if case == "slot_held_and_not_newest":
        job_id = stuck("claimed")["job_id"]
        insert_newer_copy(data_dir, job_id)
        return job_id
    if case == "not_newest":
        older = finished("111111111")
        finished("111111111")
        return older
    if case == "not_newest_and_not_blocking":
        older = terminal("111111111")
        finished("111111111")
        return older
    if case == "not_blocking_launch_failed":
        return terminal("111111111")
    if case == "not_blocking_operator_released":
        return finished("111111111", "operator_released")
    if case == "not_blocking_transcript_ready":
        return finished("111111111", "validated")
    raise AssertionError(case)


LEDGER_REFUSALS = [
    ("slot_held", "slot_held"),
    ("slot_held_attention_required", "slot_held"),
    ("slot_held_and_not_newest", "slot_held"),
    ("not_newest", "not_newest"),
    ("not_newest_and_not_blocking", "not_newest"),
    ("not_blocking_launch_failed", "not_blocking"),
    ("not_blocking_operator_released", "not_blocking"),
    ("not_blocking_transcript_ready", "not_blocking"),
]


@pytest.mark.parametrize("case,expected", LEDGER_REFUSALS)
def test_ledger_unblock_repeats_every_check_inside_the_write_transaction(tmp_data_dirs, case, expected):
    jobs = ledger()
    job_id = unblock_case(tmp_data_dirs, case)
    job = jobs.load(job_id)
    newest = jobs.source_history(job["source_type"] + ":" + job["canonical_url"])
    assert jobs.unblock_refusal(job, newest) == expected
    before = snapshot(tmp_data_dirs)
    with pytest.raises(jobs.PreparationError) as raised:
        jobs.operator_unblock(job_id)
    assert raised.value.reason == expected
    assert snapshot(tmp_data_dirs) == before


def test_ledger_unblock_of_missing_store_or_row_is_not_found(tmp_data_dirs):
    jobs = ledger()
    with pytest.raises(jobs.PreparationError, match="not_found"):
        jobs.operator_unblock("a" * 32)
    assert not (tmp_data_dirs / "preparation-jobs").exists()
    finished("111111111")
    before = snapshot(tmp_data_dirs)
    with pytest.raises(jobs.PreparationError, match="not_found"):
        jobs.operator_unblock("a" * 32)
    assert snapshot(tmp_data_dirs) == before


@pytest.mark.parametrize("reason", BLOCKING_REASONS)
def test_ledger_unblock_changes_only_reason_and_updated_at(tmp_data_dirs, monkeypatch, reason):
    jobs = ledger()
    job_id = finished("111111111", reason)
    before = stored_row(tmp_data_dirs, job_id)
    job = jobs.load(job_id)
    assert jobs.unblock_refusal(job, job) is None
    stale(monkeypatch)
    changed, previous = jobs.operator_unblock(job_id)
    after = stored_row(tmp_data_dirs, job_id)
    assert previous == reason and changed == after[5]
    assert after[5]["reason"] == "operator_released" and after[5]["updated_at"] != before[5]["updated_at"]
    assert {**after[5], "reason": reason, "updated_at": before[5]["updated_at"]} == before[5]
    assert after[:5] == before[:5] and after[6] == before[6] is None


def failed_submission(monkeypatch, reason="execution_failed"):
    """A job admitted through Core whose worker recorded ``failed`` with ``reason`` and freed the slot."""
    jobs = ledger()
    job_id = _submitted(monkeypatch)["job_id"]
    owned = jobs.claim(job_id)
    jobs.update(job_id, owned["owner_token"], status="failed", reason=reason, release=True)
    return job_id


@pytest.mark.parametrize("reason", BLOCKING_REASONS)
def test_each_blocking_reason_is_unblocked_by_one_confirmed_call(configured_source, monkeypatch, reason):
    from corpus_ingest_core import source_preparation as core

    job_id = failed_submission(monkeypatch, reason)
    blocked = core.prepare_learning_source(URL)
    assert (blocked["status"], blocked["reason"]) == ("blocked", "previous_outcome_unconfirmed")
    before = stored_row(configured_source, job_id)
    stale(monkeypatch)
    result = recovery().unblock(job_id, confirm=True)
    assert set(result) == UNBLOCK_FIELDS
    assert result["refusal"] is None and result["changed"] is True and result["would_change"] is False
    assert result["previous_reason"] == reason and result["reason"] == "operator_released"
    assert (result["status"], result["slot_state"], result["newest_of_source"]) == ("failed", "released", True)
    after = stored_row(configured_source, job_id)
    assert result["updated_at"] == after[5]["updated_at"] != before[5]["updated_at"]
    assert {**after[5], "reason": reason, "updated_at": before[5]["updated_at"]} == before[5]
    assert after[:5] == before[:5] and after[6] == before[6] is None
    admitted = core.prepare_learning_source(URL)
    assert (admitted["status"], admitted["reason"]) == ("action_available", "preparation_needed")


def test_unblocked_source_is_still_blocked_by_leftover_partial(configured_source, monkeypatch):
    from corpus_ingest_core import source_preparation as core
    from corpus_ingest_core import storage

    job_id = failed_submission(monkeypatch)
    paths = storage.transcript_asset_paths("x-demo", "123456789", "Demo")
    paths.json_path.parent.mkdir(parents=True, exist_ok=True)
    leftover = paths.text_path.with_suffix(".txt.part")
    leftover.write_bytes(b"preserve")
    assert recovery().unblock(job_id)["leftover_partial_files"] == [leftover.name]
    result = recovery().unblock(job_id, confirm=True)
    assert result["changed"] is True and result["leftover_partial_files"] == [leftover.name]
    blocked = core.prepare_learning_source(URL)
    assert (blocked["status"], blocked["reason"]) == ("blocked", "partial_artifacts")
    assert leftover.read_bytes() == b"preserve"


def test_unblock_preview_reports_state_and_writes_nothing(tmp_data_dirs):
    jobs = ledger()
    job_id = finished("111111111", "plan_changed")
    job = jobs.load(job_id)
    before = snapshot(tmp_data_dirs)
    result = recovery().unblock(job_id)
    assert snapshot(tmp_data_dirs) == before
    assert result == dict(
        job_id=job_id,
        status="failed",
        reason="plan_changed",
        slot_state="released",
        updated_at=job["updated_at"],
        newest_of_source=True,
        leftover_partial_files=[],
        unblockable=True,
        refusal=None,
        would_change=True,
        changed=False,
        previous_reason=None,
    )


def test_unblock_of_missing_store_creates_nothing(tmp_data_dirs):
    for confirm in (False, True):
        result = recovery().unblock("a" * 32, confirm=confirm)
        assert result["refusal"] == "not_found" and result["newest_of_source"] is None
        assert not (tmp_data_dirs / "preparation-jobs").exists()


def test_unblock_of_empty_store_reservation_writes_nothing(tmp_data_dirs):
    (tmp_data_dirs / "preparation-jobs").mkdir()
    store(tmp_data_dirs).write_bytes(b"")
    for confirm in (False, True):
        assert recovery().unblock("a" * 32, confirm=confirm)["refusal"] == "not_found"
        assert snapshot(tmp_data_dirs) == [("jobs.sqlite3", b"")]


def corrupt_one(data_dir, job_id):
    with sqlite3.connect(store(data_dir)) as connection:
        connection.execute("UPDATE jobs SET payload=? WHERE job_id=?", ("{}", job_id))


@pytest.mark.parametrize("confirm", [False, True])
@pytest.mark.parametrize(
    "case,expected",
    [
        ("bad_job_id", "invalid_request"),
        ("missing_job", "not_found"),
        ("corrupt_row", "store_unavailable"),
        ("corrupt_newest_of_source", "store_unavailable"),
        *LEDGER_REFUSALS,
    ],
)
def test_every_unblock_refusal_leaves_store_byte_identical(tmp_data_dirs, case, expected, confirm):
    job_id = finished("999999999")
    if case == "bad_job_id":
        job_id = "A" * 32
    elif case == "missing_job":
        job_id = "f" * 32
    elif case == "corrupt_row":
        corrupt_one(tmp_data_dirs, job_id)
    elif case == "corrupt_newest_of_source":
        job_id = finished("111111111")
        corrupt_one(tmp_data_dirs, finished("111111111"))
    else:
        job_id = unblock_case(tmp_data_dirs, case)
    before = snapshot(tmp_data_dirs)
    result = recovery().unblock(job_id, confirm=confirm)
    assert set(result) == UNBLOCK_FIELDS and result["refusal"] == expected
    flags = (result["unblockable"], result["would_change"], result["changed"], result["previous_reason"])
    assert flags == (False, False, False, None)
    assert snapshot(tmp_data_dirs) == before
    if expected in {"invalid_request", "not_found", "store_unavailable"}:
        unread = {key for key, value in result.items() if value is None}
        assert unread >= {"status", "reason", "slot_state", "updated_at", "newest_of_source", "leftover_partial_files"}
    else:
        assert result["job_id"] == job_id and result["status"] is not None
        assert result["newest_of_source"] is (expected != "not_newest" and case != "slot_held_and_not_newest")


def test_unblock_rejects_a_non_boolean_confirm(tmp_data_dirs):
    job_id = finished("111111111")
    before = snapshot(tmp_data_dirs)
    assert recovery().unblock(job_id, confirm="yes")["refusal"] == "invalid_request"
    assert snapshot(tmp_data_dirs) == before


def test_second_confirmed_unblock_is_refused_and_changes_nothing(tmp_data_dirs, monkeypatch):
    job_id = finished("111111111", "transcription_runtime_unavailable")
    assert recovery().unblock(job_id, confirm=True)["changed"] is True
    before = snapshot(tmp_data_dirs)
    stale(monkeypatch)
    again = recovery().unblock(job_id, confirm=True)
    assert again["refusal"] == "not_blocking" and again["changed"] is False
    assert again["reason"] == "operator_released" and again["previous_reason"] is None
    assert snapshot(tmp_data_dirs) == before


def test_confirmed_unblock_repeats_checks_after_a_newer_job_of_the_source(tmp_data_dirs, monkeypatch):
    """A job of the same source admitted after the preview read still refuses the change."""
    jobs = ledger()
    job_id = finished("111111111")
    module = recovery()
    listing = module.leftover_partial_files
    newer = []

    def admit_between_read_and_write(job):
        newer.append(jobs.admit(plan("111111111"))[0]["job_id"])
        return listing(job)

    monkeypatch.setattr(module, "leftover_partial_files", admit_between_read_and_write)
    before = stored_row(tmp_data_dirs, job_id)
    result = module.unblock(job_id, confirm=True)
    assert newer and result["refusal"] == "not_newest" and result["changed"] is False
    assert result["newest_of_source"] is False and result["unblockable"] is False
    assert stored_row(tmp_data_dirs, job_id) == before
    assert jobs.source_history(key("111111111"))["job_id"] == newer[0]


def test_confirmed_unblock_of_a_row_deleted_after_the_preview_read_reports_no_stale_fields(tmp_data_dirs, monkeypatch):
    job_id = finished("111111111")
    module = recovery()
    listing = module.leftover_partial_files

    def delete_between_read_and_write(job):
        with sqlite3.connect(store(tmp_data_dirs)) as connection:
            connection.execute("DELETE FROM jobs WHERE job_id=?", (job_id,))
        return listing(job)

    monkeypatch.setattr(module, "leftover_partial_files", delete_between_read_and_write)
    result = module.unblock(job_id, confirm=True)
    assert result == dict(
        job_id=job_id,
        status=None,
        reason=None,
        slot_state=None,
        updated_at=None,
        newest_of_source=None,
        leftover_partial_files=None,
        unblockable=False,
        refusal="not_found",
        would_change=False,
        changed=False,
        previous_reason=None,
    )
    assert stored_row(tmp_data_dirs, job_id) is None


def test_unknown_transaction_reason_maps_to_store_unavailable_and_describes_the_reread_row(tmp_data_dirs, monkeypatch):
    job_id = finished("111111111", "plan_changed")

    def refuse(_job_id):
        raise recovery().PreparationError("something_else")

    monkeypatch.setattr(ledger(), "operator_unblock", refuse)
    before = stored_row(tmp_data_dirs, job_id)
    result = recovery().unblock(job_id, confirm=True)
    assert result["refusal"] == "store_unavailable" and result["changed"] is False
    assert result["unblockable"] is False and result["would_change"] is False and result["previous_reason"] is None
    assert (result["status"], result["reason"], result["slot_state"]) == ("failed", "plan_changed", "released")
    assert result["updated_at"] == before[5]["updated_at"] and result["newest_of_source"] is True
    assert result["leftover_partial_files"] == []
    assert stored_row(tmp_data_dirs, job_id) == before


def test_unblock_then_archive_frees_a_full_store_of_blocking_rows(tmp_data_dirs, monkeypatch):
    jobs = ledger()
    sources = ("111111111", "222222222", "333333333", "444444444")
    ids = [finished(source, reason) for source, reason in zip(sources, BLOCKING_REASONS, strict=True)]
    monkeypatch.setattr(jobs, "MAX_JOBS", len(ids))
    with pytest.raises(jobs.PreparationError, match="capacity_exceeded"):
        jobs.admit(plan("555555555"))
    original = rows(tmp_data_dirs)
    assert recovery().archive()["candidates"] == 0
    assert recovery().archive(confirm=True)["archived"] == 0
    assert rows(tmp_data_dirs) == original
    stale(monkeypatch)
    for job_id in ids:
        assert recovery().unblock(job_id, confirm=True)["changed"] is True
    unblocked = rows(tmp_data_dirs)
    result = recovery().archive(confirm=True)
    assert result["refusal"] is None and (result["archived"], result["retained"]) == (4, 0)
    [archive] = archive_files(tmp_data_dirs)
    archived, remaining = lines(archive), rows(tmp_data_dirs)
    assert remaining == [] and archived + remaining == unblocked
    assert [line["job_id"] for line in archived] == [row["job_id"] for row in original] == ids
    for line, row in zip(archived, original, strict=True):
        assert {name: line[name] for name in COLUMNS[:4]} == {name: row[name] for name in COLUMNS[:4]}
        stored, recorded = json.loads(line["payload"]), json.loads(row["payload"])
        assert stored["reason"] == "operator_released"
        assert {**stored, "reason": recorded["reason"], "updated_at": recorded["updated_at"]} == recorded
    assert jobs.admit(plan("555555555"))[1] is True


def test_cli_unblock_preview_confirm_and_refusals(tmp_data_dirs, capsys):
    jobs = ledger()
    job_id = finished("111111111", "plan_changed")
    job = jobs.load(job_id)
    before = snapshot(tmp_data_dirs)
    code, out, preview = _run(capsys, ["unblock", job_id])
    assert code == 0 and set(preview) == UNBLOCK_FIELDS and snapshot(tmp_data_dirs) == before
    assert preview["unblockable"] is True and preview["would_change"] is True and preview["changed"] is False
    assert jobs.load(job_id)["reason"] == "plan_changed"
    code, out, done = _run(capsys, ["unblock", job_id, "--confirm"])
    assert code == 0 and done["changed"] is True and done["previous_reason"] == "plan_changed"
    assert done["reason"] == "operator_released" and jobs.load(job_id)["reason"] == "operator_released"
    data_dir = str(tmp_data_dirs)
    # JSON doubles backslashes, so a Windows path only shows up in its escaped form.
    for secret in (
        job["owner_token"],
        job["plan"]["plan_id"],
        job["canonical_url"],
        data_dir,
        data_dir.replace("\\", "\\\\"),
    ):
        assert secret not in out
    assert "plan" not in done
    after = snapshot(tmp_data_dirs)
    code, out, again = _run(capsys, ["unblock", job_id, "--confirm"])
    assert code == 1 and again["refusal"] == "not_blocking" and snapshot(tmp_data_dirs) == after
    assert jobs.load(job_id)["reason"] == "operator_released"
    code, _, invalid = _run(capsys, ["unblock", "A" * 32, "--confirm"])
    assert code == 1 and invalid["refusal"] == "invalid_request" and invalid["job_id"] is None
    held = stuck("claimed")["job_id"]
    code, _, refused = _run(capsys, ["unblock", held])
    assert code == 1 and refused["refusal"] == "slot_held"
    with pytest.raises(SystemExit):
        _cli().main(["unblock", job_id, "--confirm", "--worker-stopped-ack", job_id])


def test_cli_unblock_missing_store_creates_nothing(tmp_data_dirs, capsys):
    code, _, missing = _run(capsys, ["unblock", "a" * 32, "--confirm"])
    assert code == 1 and missing["refusal"] == "not_found"
    assert not (tmp_data_dirs / "preparation-jobs").exists()


def _failed_source_with_cjk_leftover(monkeypatch):
    from corpus_ingest_core import storage

    job_id = failed_submission(monkeypatch)
    paths = storage.transcript_asset_paths("x-demo", "123456789", "Demo")
    paths.json_path.parent.mkdir(parents=True, exist_ok=True)
    leftover = paths.text_path.with_name(paths.text_path.stem + "\u5b57\u5e55.txt.part")
    leftover.write_bytes(b"preserve")
    return job_id, leftover.name


def _run_unblock_on_stream(monkeypatch, encoding, job_id):
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding=encoding)
    monkeypatch.setattr(sys, "stdout", stream)
    code = _cli().main(["unblock", job_id, "--confirm"])
    stream.flush()
    return code, raw.getvalue()


def test_cli_unblock_prints_one_json_object_on_a_stream_that_cannot_encode_a_file_name(configured_source, monkeypatch):
    job_id, name = _failed_source_with_cjk_leftover(monkeypatch)
    assert recovery().leftover_partial_files(ledger().load(job_id)) == [name]
    code, written = _run_unblock_on_stream(monkeypatch, "cp1252", job_id)
    assert code == 0
    printed = written.decode("cp1252")
    assert name not in printed and r"\u5b57" in printed
    result = json.loads(printed)
    assert result["changed"] is True and result["previous_reason"] == "execution_failed"
    assert result["leftover_partial_files"] == [name]
    assert stored_row(configured_source, job_id)[5]["reason"] == "operator_released"


def test_cli_unblock_keeps_non_ascii_unescaped_on_a_stream_that_can_encode_it(configured_source, monkeypatch):
    job_id, name = _failed_source_with_cjk_leftover(monkeypatch)
    code, written = _run_unblock_on_stream(monkeypatch, "utf-8", job_id)
    assert code == 0
    printed = written.decode("utf-8")
    assert name in printed and r"\u" not in printed
    assert json.loads(printed)["leftover_partial_files"] == [name]


def _print_result_on_stream(monkeypatch, encoding, result):
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding=encoding)
    monkeypatch.setattr(sys, "stdout", stream)
    _cli()._print_result(result)
    stream.flush()
    return raw.getvalue().decode(encoding)


def test_print_result_escapes_non_ascii_on_a_cp1252_stream(monkeypatch):
    printed = _print_result_on_stream(monkeypatch, "cp1252", {"name": "\u5b57"})
    assert r"\u5b57" in printed and "\u5b57" not in printed
    assert json.loads(printed) == {"name": "\u5b57"}


def test_print_result_keeps_non_ascii_on_a_utf8_stream(monkeypatch):
    printed = _print_result_on_stream(monkeypatch, "utf-8", {"name": "\u5b57"})
    assert "\u5b57" in printed and r"\u" not in printed
    assert json.loads(printed) == {"name": "\u5b57"}
