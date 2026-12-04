"""Bounded retry for a rename or replace that Windows refuses transiently.

On Windows an external process (search indexer, antivirus, backup agent) can
briefly open a file that was just written or replaced. A rename onto it then
fails with ERROR_ACCESS_DENIED (5) or ERROR_SHARING_VIOLATION (32), and the
refusal clears by itself: measured at 180-340 ms on the development workstation,
up to about 1 s in a synthetic probe. These helpers retry only those two
refusals, until ``MAX_WAIT_SECONDS`` of monotonic time have passed since the
first refusal, and then raise the last original error unchanged, so callers'
``except OSError`` handling and rollback paths see exactly what a direct call
would have raised. Time spent inside the attempts counts toward the bound, and
the last attempt can start right at the deadline. A test that injects winerror 5
or 32 at a call site should patch ``MAX_WAIT_SECONDS`` (read at call time) to a
small value to avoid a real wait.

Every other error is raised at once with no sleep: ERROR_ALREADY_EXISTS (183) /
``FileExistsError``, errors without ``winerror`` (all POSIX errors), and any
other code. A first-try success costs one call, no clock read and no sleep.

Each helper calls the same ``Path`` method the call site used before, through
normal attribute lookup, so tests that monkeypatch ``Path.replace`` or
``Path.rename`` still intercept the call. The semantics of the underlying call
are untouched: ``replace`` overwrites, ``rename`` refuses an existing
destination on Windows, and both work on files and directories.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

# 2 s is about twice the slowest refusal ever observed (~1 s) and six times the
# typical one, while keeping a genuinely stuck file from stalling a run for long.
MAX_WAIT_SECONDS = 2.0
_FIRST_DELAY_SECONDS = 0.025
_MAX_DELAY_SECONDS = 0.4

_TRANSIENT_WINERRORS = frozenset(
    {
        5,  # ERROR_ACCESS_DENIED
        32,  # ERROR_SHARING_VIOLATION
    }
)

StrPath = str | Path


def replace_with_retry(
    source: Path,
    target: StrPath,
    *,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> Path:
    """``source.replace(target)``, retried while Windows transiently refuses it."""

    return _with_retry(lambda: source.replace(target), sleep=sleep, clock=clock)


def rename_with_retry(
    source: Path,
    target: StrPath,
    *,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> Path:
    """``source.rename(target)``, retried while Windows transiently refuses it."""

    return _with_retry(lambda: source.rename(target), sleep=sleep, clock=clock)


def _is_transient_refusal(exc: OSError) -> bool:
    return getattr(exc, "winerror", None) in _TRANSIENT_WINERRORS


def _with_retry(
    operation: Callable[[], Path],
    *,
    sleep: Callable[[float], None],
    clock: Callable[[], float],
) -> Path:
    try:
        return operation()
    except OSError as exc:
        if not _is_transient_refusal(exc):
            raise
        last_error = exc

    deadline = clock() + MAX_WAIT_SECONDS
    delay = _FIRST_DELAY_SECONDS
    while True:
        remaining = deadline - clock()
        if remaining <= 0:
            raise last_error
        sleep(min(delay, remaining))
        delay = min(delay * 2, _MAX_DELAY_SECONDS)
        try:
            return operation()
        except OSError as exc:
            if not _is_transient_refusal(exc):
                raise
            last_error = exc
