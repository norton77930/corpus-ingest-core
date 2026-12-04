"""Bounded retry for a rename or replace that Windows refuses transiently.

An external process (indexer, antivirus) can briefly hold a file that was just
written, so the next rename onto it fails with WinError 5 or 32 and clears a few
hundred milliseconds later. Only those two refusals are retried, within a fixed
bound; every other error surfaces at once and unchanged. Each test injects the
clock and the sleep, so none waits in real time.
"""

from __future__ import annotations

import errno
import os
from pathlib import Path

import pytest

from corpus_ingest_core import path_rename_retry
from corpus_ingest_core.path_rename_retry import MAX_WAIT_SECONDS, rename_with_retry, replace_with_retry


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def _refusal(winerror: int) -> PermissionError:
    # Set the attribute directly so the same error exists on Windows and POSIX.
    error = PermissionError(errno.EACCES, "Access is denied")
    error.winerror = winerror  # type: ignore[misc]
    return error


def _refuse_then_delegate(monkeypatch, method: str, errors: list[OSError]) -> list[tuple[Path, Path]]:
    """Patch ``Path.<method>`` the way existing tests do: fail first, then delegate."""

    original = getattr(Path, method)
    calls: list[tuple[Path, Path]] = []

    def patched(self, target):
        calls.append((self, Path(target)))
        if errors:
            raise errors.pop(0)
        return original(self, target)

    monkeypatch.setattr(Path, method, patched)
    return calls


def _never(*args, **kwargs):
    pytest.fail("a first-try success or a non-transient error must not wait")


@pytest.mark.parametrize(
    ("helper", "method", "winerror"),
    [
        (replace_with_retry, "replace", 5),
        (replace_with_retry, "replace", 32),
        (rename_with_retry, "rename", 5),
        (rename_with_retry, "rename", 32),
    ],
)
def test_transient_refusal_is_retried_until_it_clears(monkeypatch, tmp_path, helper, method, winerror):
    source = tmp_path / "report.json.part"
    source.write_text("new", encoding="utf-8")
    target = tmp_path / "report.json"
    calls = _refuse_then_delegate(monkeypatch, method, [_refusal(winerror), _refusal(winerror)])
    fake = FakeClock()

    result = helper(source, target, sleep=fake.sleep, clock=fake.clock)

    assert result == target
    assert target.read_text(encoding="utf-8") == "new"
    assert not source.exists()
    assert len(calls) == 3
    assert len(fake.sleeps) == 2
    assert fake.sleeps[0] < fake.sleeps[1]  # backoff


@pytest.mark.parametrize(("helper", "method"), [(replace_with_retry, "replace"), (rename_with_retry, "rename")])
def test_refusal_outlasting_the_bound_raises_the_last_original_error(monkeypatch, tmp_path, helper, method):
    source = tmp_path / "a.part"
    source.write_text("new", encoding="utf-8")
    refusals: list[OSError] = [_refusal(5) for _ in range(1000)]
    calls = _refuse_then_delegate(monkeypatch, method, list(refusals))
    fake = FakeClock()

    with pytest.raises(PermissionError) as raised:
        helper(source, tmp_path / "a", sleep=fake.sleep, clock=fake.clock)

    attempts = len(calls)
    assert raised.value is refusals[attempts - 1]
    assert raised.value.__context__ is None
    assert sum(fake.sleeps) == pytest.approx(MAX_WAIT_SECONDS)
    assert sum(fake.sleeps) <= MAX_WAIT_SECONDS + 1e-9
    assert 2 < attempts < 50
    assert source.read_text(encoding="utf-8") == "new"


def _file_exists_183() -> FileExistsError:
    error = FileExistsError(errno.EEXIST, "Cannot create a file when that file already exists")
    error.winerror = 183  # type: ignore[misc]
    return error


def _sharing_errno_only() -> PermissionError:
    # A POSIX-style refusal: errno EACCES and no winerror at all.
    return PermissionError(errno.EACCES, "Permission denied")


def _other_winerror() -> OSError:
    error = OSError(errno.ENOENT, "The system cannot find the file specified")
    error.winerror = 2  # type: ignore[misc]
    return error


@pytest.mark.parametrize(("helper", "method"), [(replace_with_retry, "replace"), (rename_with_retry, "rename")])
@pytest.mark.parametrize(
    "make_error",
    [
        _file_exists_183,
        _sharing_errno_only,
        _other_winerror,
        lambda: OSError("injected failure"),
        lambda: PermissionError("injected refusal"),
        lambda: FileExistsError("destination raced"),
    ],
)
def test_other_errors_raise_at_once_unchanged_without_waiting(monkeypatch, tmp_path, helper, method, make_error):
    error = make_error()
    calls = _refuse_then_delegate(monkeypatch, method, [error])

    with pytest.raises(OSError) as raised:
        helper(tmp_path / "a.part", tmp_path / "a", sleep=_never, clock=_never)

    assert raised.value is error
    assert type(raised.value) is type(error)
    assert len(calls) == 1


@pytest.mark.parametrize(("helper", "method"), [(replace_with_retry, "replace"), (rename_with_retry, "rename")])
def test_non_transient_error_after_a_refusal_raises_at_once(monkeypatch, tmp_path, helper, method):
    final = FileExistsError("destination raced")
    calls = _refuse_then_delegate(monkeypatch, method, [_refusal(32), final])
    fake = FakeClock()

    with pytest.raises(FileExistsError) as raised:
        helper(tmp_path / "a.part", tmp_path / "a", sleep=fake.sleep, clock=fake.clock)

    assert raised.value is final
    assert len(calls) == 2
    assert len(fake.sleeps) == 1


def test_first_try_replace_overwrites_without_waiting(tmp_path):
    source = tmp_path / "a.part"
    source.write_text("new", encoding="utf-8")
    target = tmp_path / "a"
    target.write_text("old", encoding="utf-8")

    assert replace_with_retry(source, target, sleep=_never, clock=_never) == target
    assert target.read_text(encoding="utf-8") == "new"
    assert not source.exists()


def test_first_try_rename_moves_a_directory_without_waiting(tmp_path):
    source = tmp_path / "bundle.part"
    source.mkdir()
    (source / "inner.md").write_text("x", encoding="utf-8")
    target = tmp_path / "bundle"

    assert rename_with_retry(source, target, sleep=_never, clock=_never) == target
    assert (target / "inner.md").read_text(encoding="utf-8") == "x"
    assert not source.exists()


@pytest.mark.skipif(os.name != "nt", reason="rename refuses an existing destination only on Windows")
def test_rename_still_refuses_an_existing_destination_on_windows(tmp_path):
    source = tmp_path / "a.part"
    source.write_text("new", encoding="utf-8")
    target = tmp_path / "a"
    target.write_text("old", encoding="utf-8")

    with pytest.raises(FileExistsError):
        rename_with_retry(source, target, sleep=_never, clock=_never)
    assert target.read_text(encoding="utf-8") == "old"


def test_defaults_use_the_real_monotonic_clock_and_sleep():
    """The defaults are real time; every test above injects its own."""

    import time

    for helper in (path_rename_retry.replace_with_retry, path_rename_retry.rename_with_retry):
        assert helper.__kwdefaults__ == {"sleep": time.sleep, "clock": time.monotonic}
