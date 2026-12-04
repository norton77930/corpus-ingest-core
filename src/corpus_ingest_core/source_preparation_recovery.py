"""Operator-only, dry-run-first recovery of preparation jobs (SPEC061).

No MCP tool, Skill or worker calls this module. It never ends a process,
deletes or rewrites a file, or starts a worker.
"""

from __future__ import annotations

import os
import re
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
