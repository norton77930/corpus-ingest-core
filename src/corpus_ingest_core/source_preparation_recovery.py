"""Operator-only, dry-run-first recovery of preparation jobs (SPEC061; unblock added by SPEC062).

No MCP tool, Skill or worker calls this module. It never ends a process,
deletes or rewrites a file, or starts a worker.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sys
from datetime import datetime
from pathlib import Path

from . import source_preparation, storage
from . import source_preparation_jobs as jobs

PreparationError = jobs.PreparationError
RELEASE_REFUSALS = (
    "invalid_request",
    "not_found",
    "store_unavailable",
    "slot_not_held",
    "clock_ambiguous",
    "heartbeat_fresh",
    "worker_running",
    "acknowledgement_required",
)
_PARTIAL_MARKERS = (".part", ".old", ".wfderive.")
_RELEASED = {"status": "failed", "reason": "operator_released", "slot_state": "released"}


def _observe_windows(pid: int) -> str:
    # sys.platform (not os.name) so mypy prunes this body on other platforms.
    if sys.platform != "win32":  # pragma: no cover - Windows-only path
        return "unknown"
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.GetExitCodeProcess.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        error = ctypes.get_last_error()
        if error == 5:  # ERROR_ACCESS_DENIED: a process exists that we may not query
            return "running"
        if error == 87:  # ERROR_INVALID_PARAMETER: no process has this id
            return "not_running"
        return "unknown"
    try:
        code = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)):
            return "unknown"
        return "running" if code.value == 259 else "not_running"  # STILL_ACTIVE
    finally:
        kernel.CloseHandle(handle)


def _observe_posix(pid: int) -> str:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return "not_running"
    except PermissionError:
        return "running"
    return "running"


def observe_process(pid: int) -> str:
    """Observe one recorded process id: ``running``, ``not_running`` or ``unknown``.

    An observation, not proof: the id may have been reused. Tests substitute
    this seam. On Windows ``os.kill`` would terminate the process, so it is
    never used there.
    """
    try:
        if sys.platform == "win32":
            return _observe_windows(pid)
        return _observe_posix(pid)
    except Exception:
        return "unknown"


def _episode_directories(job: dict) -> set[Path]:
    """The directories the admission partial-artifact check inspects for this episode."""
    podcast_id, ref, title = job["podcast_id"], job["episode_ref"], job["plan"]["title"]
    reports = (
        storage.youtube_video_ingest_run_asset_paths
        if job["source_type"] == "yt-video"
        else storage.x_video_ingest_run_asset_paths
    )(podcast_id, ref)
    roles = [
        storage.audio_asset_path(podcast_id, ref, title, ".wav"),
        storage.corpus_episode_seed_asset_path(podcast_id, ref),
        storage.transcript_asset_paths(podcast_id, ref, title).json_path,
        reports.json_path,
    ]
    return {Path(os.path.abspath(path)).parent for path in roles}


def leftover_partial_files(job: dict) -> list[str] | None:
    """Names (never paths) of this episode's partial files; None when they cannot be inspected safely."""
    ref = job["episode_ref"]
    try:
        names: set[str] = set()
        for directory in _episode_directories(job):
            for name in source_preparation._names(directory):
                if (name.startswith(ref + "__") or name.startswith(ref + ".")) and any(
                    marker in name for marker in _PARTIAL_MARKERS
                ):
                    names.add(name)
        return sorted(names)
    except (PreparationError, OSError, ValueError, TypeError, KeyError):
        return None


def _pid_ack(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,9}", value):
        value = int(value)
    if type(value) is not int or value < 1:
        raise PreparationError("invalid_request")
    return value


def _release_result(job_id: str | None, refusal: str | None) -> dict:
    return dict(
        job_id=job_id,
        status=None,
        stage=None,
        reason=None,
        slot_state=None,
        heartbeat_age_seconds=None,
        worker_pid=None,
        worker_process=None,
        leftover_partial_files=None,
        releasable=False,
        refusal=refusal,
        would_change=None,
    )


def _describe(result: dict, job: dict, now: datetime) -> None:
    result.update({key: job[key] for key in ("status", "stage", "reason", "slot_state", "worker_pid")})
    result["heartbeat_age_seconds"] = int((now - datetime.fromisoformat(job["heartbeat_at"])).total_seconds())


def release(
    job_id: object,
    *,
    confirm: bool = False,
    worker_stopped_ack: object = None,
    pid_reused_ack: object = None,
) -> dict:
    """Preview (default) or perform the release of one stuck job's slot.

    Returns the fields of contracts/operator.md "Release". ``refusal`` is None
    or one reason from ``RELEASE_REFUSALS``; a completed release adds
    ``released: True``. Preview writes nothing, not even the store.
    """
    try:
        job_id = jobs.validate_job_id(job_id)
    except PreparationError:
        return _release_result(None, "invalid_request")
    try:
        if type(confirm) is not bool or (worker_stopped_ack is not None and worker_stopped_ack != job_id):
            raise PreparationError("invalid_request")
        pid_ack = _pid_ack(pid_reused_ack)
    except PreparationError:
        return _release_result(job_id, "invalid_request")
    try:
        job = jobs.load(job_id)
    except PreparationError:
        return _release_result(job_id, "store_unavailable")
    if job is None:
        return _release_result(job_id, "not_found")
    result = _release_result(job_id, None)
    now = jobs.utc_now()
    _describe(result, job, now)
    pid = job["worker_pid"]
    result["worker_process"] = "not_recorded" if pid is None else observe_process(pid)
    result["leftover_partial_files"] = leftover_partial_files(job)
    refusal = jobs.release_refusal(job, now)
    if refusal is None and result["worker_process"] in {"running", "unknown"} and pid_ack != pid:
        refusal = "worker_running"
    if refusal is None and confirm and worker_stopped_ack != job_id:
        refusal = "acknowledgement_required"
    if refusal is not None:
        result["refusal"] = refusal
        return result
    if not confirm:
        result.update(releasable=True, would_change=dict(_RELEASED))
        return result
    try:
        released = jobs.operator_release(job_id, observed_pid=pid)
    except PreparationError as error:
        result["refusal"] = error.reason if error.reason in RELEASE_REFUSALS else "store_unavailable"
        return result
    _describe(result, released, jobs.utc_now())
    result["released"] = True
    return result


UNBLOCK_REFUSALS = ("invalid_request", "not_found", "store_unavailable", "slot_held", "not_newest", "not_blocking")


def _unblock_result(job_id: str | None, refusal: str | None) -> dict:
    return dict(
        job_id=job_id,
        status=None,
        reason=None,
        slot_state=None,
        updated_at=None,
        newest_of_source=None,
        leftover_partial_files=None,
        unblockable=False,
        refusal=refusal,
        would_change=False,
        changed=False,
        previous_reason=None,
    )


def _describe_unblock(result: dict, job: dict, newest: dict | None) -> None:
    result.update({key: job[key] for key in ("status", "reason", "slot_state", "updated_at")})
    result["newest_of_source"] = newest is not None and newest["job_id"] == job["job_id"]


def unblock(job_id: object, *, confirm: bool = False) -> dict:
    """Preview (default) or perform the unblock of one failed job's source (SPEC062).

    Returns the fields of the SPEC062 contract "Unblock". ``refusal`` is None or
    one reason from ``UNBLOCK_REFUSALS``. Preview writes nothing, not even the
    store. A confirmed unblock changes only the job's ``reason`` (to
    ``operator_released``) and ``updated_at``; it never touches the slot, a
    process or a file.
    """
    try:
        job_id = jobs.validate_job_id(job_id)
    except PreparationError:
        return _unblock_result(None, "invalid_request")
    if type(confirm) is not bool:
        return _unblock_result(job_id, "invalid_request")
    try:
        job, newest = jobs.unblock_state(job_id)
    except PreparationError:
        return _unblock_result(job_id, "store_unavailable")
    if job is None:
        return _unblock_result(job_id, "not_found")
    result = _unblock_result(job_id, None)
    _describe_unblock(result, job, newest)
    result["leftover_partial_files"] = leftover_partial_files(job)
    refusal = jobs.unblock_refusal(job, newest)
    if refusal is not None:
        result["refusal"] = refusal
        return result
    if not confirm:
        result.update(unblockable=True, would_change=True)
        return result
    try:
        changed, previous = jobs.operator_unblock(job_id)
    except PreparationError as error:
        refusal = error.reason if error.reason in UNBLOCK_REFUSALS else "store_unavailable"
        try:
            job, newest = jobs.unblock_state(job_id)
        except PreparationError:
            job = None
        if job is None:
            # Nothing can be read now, so none of the earlier preview read may remain.
            return _unblock_result(job_id, refusal)
        result["refusal"] = refusal
        # Describe the state the transaction refused, not the earlier preview read.
        _describe_unblock(result, job, newest)
        return result
    _describe_unblock(result, changed, changed)
    result.update(changed=True, previous_reason=previous)
    return result


ARCHIVE_REFUSALS = ("invalid_request", "store_unavailable", "unsafe_path", "archive_write_failed")


def _relative(path: Path) -> str:
    """A managed path relative to the data directory; never an absolute path in output."""
    try:
        return Path(os.path.abspath(path)).relative_to(Path(os.path.abspath(storage.DATA_DIR))).as_posix()
    except ValueError:
        raise PreparationError("unsafe_path") from None


def _archive_directory(*, create: bool) -> Path:
    directory = storage.PREPARATION_JOBS_DIR / "archive"
    _relative(directory)
    try:
        if jobs.safe_path(directory, directory=True) is None and create:
            try:
                os.mkdir(directory, 0o700)
            except FileExistsError:
                pass
            if jobs.safe_path(directory, directory=True) is None:
                raise PreparationError("unsafe_path")
    except PreparationError as error:
        raise PreparationError("unsafe_path" if error.reason == "unsafe_path" else "archive_write_failed") from None
    except OSError:
        raise PreparationError("archive_write_failed") from None
    return directory


def _write_bytes(descriptor: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(descriptor, view) :]


def _read_archive(path: Path) -> bytes:
    if jobs.safe_path(path) is None:
        raise OSError("archive file missing")
    with open(path, "rb") as handle:
        return handle.read()


def _sync_directory(directory: Path) -> None:
    """Make the new archive file's directory entry durable; Windows cannot open a directory, so it is skipped."""
    if os.name == "nt":
        return
    descriptor = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


class _ArchiveWriter:
    """Step 1 and 2 of a confirmed archive; called by the ledger inside its write transaction."""

    def __init__(self) -> None:
        self.file: str | None = None
        self.sha256: str | None = None

    def __call__(self, records: list[dict]) -> None:
        directory = _archive_directory(create=True)
        name = f"jobs-archive-{jobs.utc_now().strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(4)}.jsonl"
        path = directory / name
        data = b"".join(
            json.dumps(record, ensure_ascii=True, separators=(",", ":")).encode("ascii") + b"\n" for record in records
        )
        created = False
        try:
            if jobs.safe_path(path) is not None:
                raise FileExistsError
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
            descriptor = os.open(path, flags, 0o600)
            created = True
            try:
                _write_bytes(descriptor, data)
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            written = _read_archive(path)
            if written != data or [json.loads(line) for line in written.decode("ascii").splitlines()] != records:
                raise ValueError("archive read-back differs")
            _sync_directory(directory)
        except Exception:
            if created:
                try:
                    os.unlink(path)
                except OSError:
                    self.file = _relative(path)
            raise PreparationError("archive_write_failed") from None
        self.file = _relative(path)
        self.sha256 = hashlib.sha256(written).hexdigest()


def archive(*, confirm: bool = False) -> dict:
    """Preview (default) or perform the archive of released jobs that no longer block their source.

    Preview returns the contract's preview fields, confirm its confirmed
    fields; both add ``refusal`` (None or one of ``ARCHIVE_REFUSALS``).
    Nothing is written when there is nothing to archive.
    """
    if type(confirm) is not bool:
        return dict(archived=0, retained=None, archive_file=None, archive_sha256=None, refusal="invalid_request")
    if not confirm:
        result: dict = dict(
            candidates=0,
            retained=0,
            job_limit=jobs.MAX_JOBS,
            archive_directory=None,
            would_change=False,
            refusal=None,
        )
        try:
            result["archive_directory"] = _relative(storage.PREPARATION_JOBS_DIR / "archive")
            try:
                candidates, total = jobs.archive_preview()
            except PreparationError:
                raise PreparationError("store_unavailable") from None
            result.update(candidates=candidates, retained=total - candidates, would_change=candidates > 0)
            if candidates:
                _archive_directory(create=False)
        except PreparationError as error:
            reason = error.reason if error.reason in ARCHIVE_REFUSALS else "store_unavailable"
            result.update(would_change=False, refusal=reason)
        return result
    writer = _ArchiveWriter()
    result = dict(archived=0, retained=None, archive_file=None, archive_sha256=None, refusal=None)
    try:
        archived, retained = jobs.archive_rows(writer)
    except PreparationError as error:
        # A file left here was verified before the ledger rolled back: keep it, name it.
        result.update(
            refusal=error.reason if error.reason in ARCHIVE_REFUSALS else "store_unavailable",
            archive_file=writer.file,
            archive_sha256=writer.sha256,
        )
        return result
    result.update(archived=archived, retained=retained, archive_file=writer.file, archive_sha256=writer.sha256)
    return result
