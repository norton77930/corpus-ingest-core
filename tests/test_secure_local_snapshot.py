"""Focused safety contracts for Core-owned local immutable snapshots."""

from __future__ import annotations

import stat
from pathlib import Path
from types import SimpleNamespace

import pytest


def test_secure_reader_rejects_out_of_root_symlink_before_body_read(tmp_path: Path) -> None:
    from corpus_ingest_core.secure_local_snapshot import secure_read_bytes

    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("OUTSIDE-BODY-SENTINEL", encoding="utf-8")
    linked = root / "linked.txt"
    try:
        linked.symlink_to(outside)
    except OSError as exc:
        pytest.skip(f"symlink creation is unavailable: {exc.__class__.__name__}")

    assert secure_read_bytes(root, linked, max_bytes=1024) is None


def test_secure_reader_returns_core_derived_regular_file_bytes(tmp_path: Path) -> None:
    from corpus_ingest_core.secure_local_snapshot import secure_read_bytes

    root = tmp_path / "root"
    root.mkdir()
    expected = root / "source.json"
    expected.write_bytes(b'{"stable": true}')

    assert secure_read_bytes(root, expected, max_bytes=1024) == b'{"stable": true}'


def test_secure_reader_rejects_mocked_windows_reparse_before_open(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import corpus_ingest_core.secure_local_snapshot as snapshots

    root = tmp_path / "root"
    root.mkdir()
    expected = root / "source.json"
    expected.write_text("REPARSE-BODY-SENTINEL", encoding="utf-8")
    target_inode = expected.lstat().st_ino
    original = snapshots._is_reparse
    monkeypatch.setattr(
        snapshots,
        "_is_reparse",
        lambda value: value.st_ino == target_inode or original(value),
    )

    assert snapshots.secure_read_bytes(root, expected, max_bytes=1024) is None


def test_secure_reader_rejects_opened_handle_identity_race(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import os

    import corpus_ingest_core.secure_local_snapshot as snapshots

    root = tmp_path / "root"
    root.mkdir()
    expected = root / "source.json"
    expected.write_text("RACE-BODY-SENTINEL", encoding="utf-8")
    original_fstat = os.fstat
    calls = 0

    def raced_fstat(descriptor: int):
        nonlocal calls
        calls += 1
        value = original_fstat(descriptor)
        if calls == 2:
            return SimpleNamespace(
                st_dev=value.st_dev,
                st_ino=value.st_ino + 1,
                st_mode=value.st_mode,
                st_size=value.st_size,
            )
        return value

    monkeypatch.setattr(snapshots.os, "fstat", raced_fstat)

    assert snapshots.secure_read_bytes(root, expected, max_bytes=1024) is None


def test_secure_directory_listing_rejects_out_of_root_directory_symlink(
    tmp_path: Path,
) -> None:
    from corpus_ingest_core.secure_local_snapshot import secure_directory_names

    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "EXTERNAL-ENUMERATION-SENTINEL.json").write_text("sentinel", encoding="utf-8")
    linked = root / "podcast"
    try:
        linked.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"directory symlink creation is unavailable: {exc.__class__.__name__}")

    assert secure_directory_names(root, linked, max_entries=10) is None


def test_secure_reader_rejects_mocked_reparse_in_root_ancestor_chain(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import corpus_ingest_core.secure_local_snapshot as snapshots

    root = tmp_path / "root"
    root.mkdir()
    expected = root / "source.json"
    expected.write_text("ANCESTOR-SENTINEL", encoding="utf-8")
    parent_inode = root.parent.lstat().st_ino
    original = snapshots._is_reparse
    monkeypatch.setattr(
        snapshots,
        "_is_reparse",
        lambda value: value.st_ino == parent_inode or original(value),
    )

    assert snapshots.secure_read_bytes(root, expected, max_bytes=1024) is None


def test_canonical_and_review_discovery_reject_directory_symlinks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from corpus_ingest_core import storage
    from corpus_ingest_core.canonical_transcript import resolve_canonical_transcript_asset_paths
    from corpus_ingest_core.semantic_review_artifact import semantic_review_candidates

    transcript_root = tmp_path / "transcripts"
    transcript_root.mkdir()
    review_root = tmp_path / "reviews"
    review_root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "EP1__Outside.json").write_text("EXTERNAL-TRANSCRIPT-SENTINEL", encoding="utf-8")
    (outside / "20260101-000000__show__EP1.semantic-review.json").write_text(
        "EXTERNAL-REVIEW-SENTINEL", encoding="utf-8"
    )
    transcript_link = transcript_root / "show"
    review_link = review_root / "linked"
    try:
        transcript_link.symlink_to(outside, target_is_directory=True)
        review_link.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"directory symlink creation is unavailable: {exc.__class__.__name__}")
    monkeypatch.setattr(storage, "TRANSCRIPTS_DIR", transcript_root)

    assert resolve_canonical_transcript_asset_paths("show", "EP1") is None
    assert semantic_review_candidates(review_link, "show", "EP1") == ([], [])


def test_secure_directory_listing_rejects_mocked_reparse_and_identity_race(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import os

    import corpus_ingest_core.secure_local_snapshot as snapshots

    root = tmp_path / "root"
    directory = root / "podcast"
    directory.mkdir(parents=True)
    (directory / "entry.json").write_text("DIRECTORY-SENTINEL", encoding="utf-8")
    target_inode = directory.lstat().st_ino
    original_is_reparse = snapshots._is_reparse
    monkeypatch.setattr(
        snapshots,
        "_is_reparse",
        lambda value: value.st_ino == target_inode or original_is_reparse(value),
    )
    assert snapshots.secure_directory_names(root, directory, max_entries=10) is None

    monkeypatch.undo()
    original_fstat = os.fstat
    calls = 0

    def raced_fstat(descriptor: int):
        nonlocal calls
        calls += 1
        value = original_fstat(descriptor)
        if calls == 2:
            return SimpleNamespace(
                st_dev=value.st_dev,
                st_ino=value.st_ino + 1,
                st_mode=value.st_mode,
                st_size=value.st_size,
            )
        return value

    monkeypatch.setattr(snapshots.os, "fstat", raced_fstat)
    assert snapshots.secure_directory_names(root, directory, max_entries=10) is None


def test_directory_listing_rejects_names_absent_after_enumeration(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Post-validation rejects an enumerator result absent from the checked directory."""
    import corpus_ingest_core.secure_local_snapshot as snapshots

    root = tmp_path / "root"
    directory = root / "podcast"
    directory.mkdir(parents=True)
    (directory / "safe.json").write_text("safe", encoding="utf-8")

    # Stub either platform's iterator without globally changing os.name.
    from contextlib import contextmanager

    @contextmanager
    def swapped_names(path: object):
        yield iter([SimpleNamespace(name="HOSTILE-SWAP-RESTORE-SENTINEL.json")])

    monkeypatch.setattr(snapshots, "_open_directory_descriptor", lambda path: 0)
    monkeypatch.setattr(snapshots.os, "fstat", lambda descriptor: directory.lstat())
    monkeypatch.setattr(snapshots, "_opened_handle_is_contained", lambda root, descriptor: True)
    monkeypatch.setattr(snapshots.os, "scandir", swapped_names)
    monkeypatch.setattr(snapshots.os, "close", lambda descriptor: None)

    assert snapshots.secure_directory_names(root, directory, max_entries=10) is None


def test_lineage_sidecar_source_and_config_reads_only_use_secure_snapshot_boundary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import corpus_ingest_core.verified_research_lineage as lineage
    from corpus_ingest_core import storage

    corpus = tmp_path / "corpus"
    source = tmp_path / "transcripts" / "show" / "EP1.json"
    source.parent.mkdir(parents=True)
    source.write_text("SOURCE-BODY-SENTINEL", encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text("CONFIG-BODY-SENTINEL", encoding="utf-8")
    monkeypatch.setattr(storage, "CORPUS_DIR", corpus)
    monkeypatch.setattr(storage, "TRANSCRIPTS_DIR", tmp_path / "transcripts")
    calls: list[tuple[Path, Path]] = []

    def deny_snapshot(root: Path, path: Path, *, max_bytes: int) -> None:
        calls.append((root, path))
        return None

    monkeypatch.setattr(lineage, "secure_read_bytes", deny_snapshot)

    sidecar = lineage.lineage_path("show", "EP1")
    assert lineage._load_existing_sidecar(sidecar, "show", "EP1") is None
    with pytest.raises(lineage.VerifiedResearchReportInputError):
        lineage._read_bytes(source, "transcript")
    assert lineage._config_identity(config)["sha256"] is None
    assert (corpus, sidecar) in calls
    assert (tmp_path / "transcripts", source) in calls
    assert (config.parent, config) in calls


def test_secure_listing_stops_after_cap_plus_one_without_listdir(tmp_path, monkeypatch):
    """An overflow witness bounds iteration even for arbitrarily large directories."""
    from contextlib import contextmanager

    import corpus_ingest_core.secure_local_snapshot as snapshots

    directory = tmp_path / "root"
    directory.mkdir()
    visited = []

    @contextmanager
    def scan(path):
        def entries():
            for index in range(10000):
                visited.append(index)
                yield SimpleNamespace(name=f"extra-{index}")

        yield entries()

    def unbounded(*args):
        raise AssertionError("unbounded listdir")

    monkeypatch.setattr(snapshots.os, "scandir", scan)
    monkeypatch.setattr(snapshots.os, "listdir", unbounded)
    assert snapshots.secure_directory_names(directory, directory, max_entries=256) is None
    assert len(visited) == 257


def _stat_row(value, **changes) -> SimpleNamespace:
    fields = {
        "st_dev": value.st_dev,
        "st_ino": value.st_ino,
        "st_mode": value.st_mode,
        "st_size": value.st_size,
        "st_nlink": value.st_nlink,
        "st_mtime_ns": value.st_mtime_ns,
        "st_ctime_ns": value.st_ctime_ns,
        "st_file_attributes": getattr(value, "st_file_attributes", 0),
    }
    fields.update(changes)
    return SimpleNamespace(**fields)


def _script_candidate_stats(monkeypatch: pytest.MonkeyPatch, candidate: Path, adjust) -> dict[str, int]:
    """Route the candidate's own stat rows through ``adjust(kind, call, row)``.

    ``kind`` is ``"path"`` (``Path.lstat``) or ``"handle"`` (``os.fstat`` on a
    descriptor opened for the candidate); ``call`` counts that kind from 1.
    Parent, ancestor and root rows stay real.  The returned counters also
    record how many times the candidate was opened, i.e. the attempts made.
    """
    import os

    import corpus_ingest_core.secure_local_snapshot as snapshots

    original_lstat = Path.lstat
    original_fstat = os.fstat
    original_open = os.open
    counters = {"path": 0, "handle": 0, "opens": 0}
    descriptors: set[int] = set()

    def scripted_lstat(self: Path):
        value = original_lstat(self)
        if self != candidate:
            return value
        counters["path"] += 1
        return adjust("path", counters["path"], value)

    def scripted_open(path, flags, *args, **kwargs):
        descriptor = original_open(path, flags, *args, **kwargs)
        if Path(path) == candidate:
            counters["opens"] += 1
            descriptors.add(descriptor)
        return descriptor

    def scripted_fstat(descriptor: int):
        value = original_fstat(descriptor)
        if descriptor not in descriptors:
            return value
        counters["handle"] += 1
        return adjust("handle", counters["handle"], value)

    monkeypatch.setattr(Path, "lstat", scripted_lstat)
    monkeypatch.setattr(snapshots.os, "open", scripted_open)
    monkeypatch.setattr(snapshots.os, "fstat", scripted_fstat)
    return counters


def _snapshot_fixture(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "root"
    root.mkdir()
    expected = root / "source.json"
    expected.write_bytes(b'{"drift": "only the clock moved"}')
    return root, expected


_DRIFT_NS = 150_000_000


def test_secure_snapshot_accepts_path_modification_time_that_moves_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A scanner touching mtime between two path rows of one attempt is retried."""
    import corpus_ingest_core.secure_local_snapshot as snapshots

    root, expected = _snapshot_fixture(tmp_path)

    # The file's mtime moves just before the second path row and then stays;
    # both APIs report the moved value from then on, like a real touch.
    def adjust(kind: str, call: int, value):
        moved = counters["path"] >= 2
        return _stat_row(value, st_mtime_ns=value.st_mtime_ns + (_DRIFT_NS if moved else 0))

    counters = _script_candidate_stats(monkeypatch, expected, adjust)

    snapshot = snapshots.secure_snapshot(root, expected, max_bytes=1024, require_single_link=True)

    assert snapshot is not None
    assert counters["opens"] == 2
    assert snapshot.raw == expected.read_bytes()
    assert snapshot.size_bytes == len(snapshot.raw)


def test_secure_snapshot_accepts_handle_modification_and_change_time_that_move_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """mtime and ctime moving between opened and after-read handle rows is retried."""
    import corpus_ingest_core.secure_local_snapshot as snapshots

    root, expected = _snapshot_fixture(tmp_path)

    # The touch lands right after the read: the second handle row of the first
    # attempt and every row after it carry the moved mtime and ctime.
    def adjust(kind: str, call: int, value):
        shift = _DRIFT_NS if counters["handle"] >= 2 else 0
        return _stat_row(value, st_mtime_ns=value.st_mtime_ns + shift, st_ctime_ns=value.st_ctime_ns + shift)

    counters = _script_candidate_stats(monkeypatch, expected, adjust)

    snapshot = snapshots.secure_snapshot(root, expected, max_bytes=1024, require_single_link=True)

    assert snapshot is not None
    assert counters["opens"] == 2
    assert snapshot.raw == expected.read_bytes()
    assert snapshot.size_bytes == len(snapshot.raw)


def test_secure_snapshot_refuses_a_file_whose_timestamp_keeps_moving(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The re-snapshot is bounded: a file that keeps changing is still refused."""
    import corpus_ingest_core.secure_local_snapshot as snapshots

    root, expected = _snapshot_fixture(tmp_path)

    def adjust(kind: str, call: int, value):
        return _stat_row(value, st_mtime_ns=value.st_mtime_ns + counters["path"] * _DRIFT_NS)

    counters = _script_candidate_stats(monkeypatch, expected, adjust)

    assert snapshots.secure_snapshot(root, expected, max_bytes=1024, require_single_link=True) is None
    assert 2 <= snapshots._SNAPSHOT_ATTEMPTS <= 3
    assert counters["opens"] == snapshots._SNAPSHOT_ATTEMPTS


_NON_TIMESTAMP_CHANGES = {
    "inode": lambda value: {"st_ino": value.st_ino + 1},
    "device": lambda value: {"st_dev": value.st_dev + 1},
    "file-type": lambda value: {"st_mode": stat.S_IMODE(value.st_mode) | stat.S_IFDIR},
    "size": lambda value: {"st_size": value.st_size + 1},
    "link-count": lambda value: {"st_nlink": 2},
    "reparse": lambda value: {
        "st_file_attributes": getattr(value, "st_file_attributes", 0) | stat.FILE_ATTRIBUTE_REPARSE_POINT,
    },
}


_ONE_ATTEMPT_CASES = [
    pytest.param(change, row_kind, mtime_moves, id=f"{change}-{row_kind}-{'with-mtime' if mtime_moves else 'alone'}")
    for change in sorted(_NON_TIMESTAMP_CHANGES)
    for row_kind in ("path", "handle")
    for mtime_moves in (False, True)
]


@pytest.mark.parametrize(("change", "row_kind", "mtime_moves"), _ONE_ATTEMPT_CASES)
def test_secure_snapshot_makes_one_attempt_when_more_than_a_timestamp_differs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, change: str, row_kind: str, mtime_moves: bool
) -> None:
    """Identity, type, size, link count or reparse differences are never retried."""
    import corpus_ingest_core.secure_local_snapshot as snapshots

    root, expected = _snapshot_fixture(tmp_path)

    # The second row of ``row_kind`` in the first attempt (before_read for the
    # path, after_handle for the handle) differs from the row before it.
    def adjust(kind: str, call: int, value):
        if kind != row_kind or call != 2:
            return value
        changes = _NON_TIMESTAMP_CHANGES[change](value)
        if mtime_moves:
            changes["st_mtime_ns"] = value.st_mtime_ns + _DRIFT_NS
        return _stat_row(value, **changes)

    counters = _script_candidate_stats(monkeypatch, expected, adjust)

    assert snapshots.secure_snapshot(root, expected, max_bytes=1024, require_single_link=True) is None
    assert counters["opens"] == 1


def test_secure_snapshot_without_single_link_makes_one_attempt_despite_moving_timestamps(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Without require_single_link no timestamp is compared, so nothing is retried."""
    import corpus_ingest_core.secure_local_snapshot as snapshots

    root, expected = _snapshot_fixture(tmp_path)

    def adjust(kind: str, call: int, value):
        shift = (counters["path"] + counters["handle"]) * _DRIFT_NS
        return _stat_row(value, st_mtime_ns=value.st_mtime_ns + shift, st_ctime_ns=value.st_ctime_ns + shift)

    counters = _script_candidate_stats(monkeypatch, expected, adjust)

    snapshot = snapshots.secure_snapshot(root, expected, max_bytes=1024, require_single_link=False)

    assert snapshot is not None
    assert snapshot.raw == expected.read_bytes()
    assert counters["opens"] == 1


def test_secure_snapshot_without_single_link_makes_one_attempt_on_identity_race(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A refused attempt without require_single_link is final, whatever moved."""
    import corpus_ingest_core.secure_local_snapshot as snapshots

    root, expected = _snapshot_fixture(tmp_path)

    def adjust(kind: str, call: int, value):
        if kind == "handle" and call == 2:
            return _stat_row(value, st_ino=value.st_ino + 1, st_mtime_ns=value.st_mtime_ns + _DRIFT_NS)
        return value

    counters = _script_candidate_stats(monkeypatch, expected, adjust)

    assert snapshots.secure_snapshot(root, expected, max_bytes=1024, require_single_link=False) is None
    assert counters["opens"] == 1


_PINNED_NS = 1_700_000_000_000_000_000
_REWRITTEN = b'{"drift": "only the bytes moved"}'


def _pinned_row(value, shift: int) -> SimpleNamespace:
    """Replace both timestamps so the real clock never decides an outcome."""
    return _stat_row(value, st_mtime_ns=_PINNED_NS + shift, st_ctime_ns=_PINNED_NS + shift)


def _rewrite_after_first_read(monkeypatch: pytest.MonkeyPatch, candidate: Path) -> list[bytes]:
    """Rewrite the candidate in place, same size, right after its first read.

    Returns the list of byte strings each read produced, in order.
    """
    import corpus_ingest_core.secure_local_snapshot as snapshots

    original = snapshots._read_descriptor_once
    reads: list[bytes] = []

    def rewriting(descriptor: int, expected_size: int) -> bytes:
        raw = original(descriptor, expected_size)
        reads.append(raw)
        if len(reads) == 1:
            candidate.write_bytes(_REWRITTEN)
        return raw

    monkeypatch.setattr(snapshots, "_read_descriptor_once", rewriting)
    return reads


def test_secure_snapshot_refuses_bytes_that_change_after_handle_drift(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Bytes read before a post-read handle drift anchor every later attempt."""
    import corpus_ingest_core.secure_local_snapshot as snapshots

    root, expected = _snapshot_fixture(tmp_path)
    assert len(_REWRITTEN) == len(expected.read_bytes())

    # The rewrite lands during the first read: the after-read handle row of the
    # first attempt and every row after it carry the moved timestamps, so the
    # second attempt's own rows are all equal to each other.
    def adjust(kind: str, call: int, value):
        return _pinned_row(value, _DRIFT_NS if counters["handle"] >= 2 else 0)

    counters = _script_candidate_stats(monkeypatch, expected, adjust)
    reads = _rewrite_after_first_read(monkeypatch, expected)

    assert snapshots.secure_snapshot(root, expected, max_bytes=1024, require_single_link=True) is None
    assert counters["opens"] == 2
    assert reads == [b'{"drift": "only the clock moved"}', _REWRITTEN]


def test_secure_snapshot_refuses_bytes_that_change_after_path_drift(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A drift first seen by the after-read path row also anchors the bytes."""
    import corpus_ingest_core.secure_local_snapshot as snapshots

    root, expected = _snapshot_fixture(tmp_path)

    # Only the third path row of the first attempt (after_path) and every row
    # after it carry the moved timestamps; both handle rows of attempt 1 agree.
    def adjust(kind: str, call: int, value):
        return _pinned_row(value, _DRIFT_NS if counters["path"] >= 3 else 0)

    counters = _script_candidate_stats(monkeypatch, expected, adjust)
    reads = _rewrite_after_first_read(monkeypatch, expected)

    assert snapshots.secure_snapshot(root, expected, max_bytes=1024, require_single_link=True) is None
    assert counters["opens"] == 2
    assert reads == [b'{"drift": "only the clock moved"}', _REWRITTEN]


def test_secure_snapshot_refuses_changed_bytes_at_once_while_drift_continues(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A byte mismatch ends the loop even when the attempt drifted again."""
    import corpus_ingest_core.secure_local_snapshot as snapshots

    root, expected = _snapshot_fixture(tmp_path)

    # Every after-read handle row moves the timestamps once more, so each
    # attempt ends in a post-read drift; the bound alone would allow a third.
    def adjust(kind: str, call: int, value):
        return _pinned_row(value, (counters["handle"] // 2) * _DRIFT_NS)

    counters = _script_candidate_stats(monkeypatch, expected, adjust)
    reads = _rewrite_after_first_read(monkeypatch, expected)

    assert snapshots.secure_snapshot(root, expected, max_bytes=1024, require_single_link=True) is None
    assert counters["opens"] == 2
    assert len(reads) == 2


def test_secure_snapshot_pre_read_drift_carries_no_byte_reference(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A drift seen before the read compares no bytes: the next attempt decides."""
    import corpus_ingest_core.secure_local_snapshot as snapshots

    root, expected = _snapshot_fixture(tmp_path)

    # The file is rewritten just before the first attempt's before_read row,
    # which (like every row after it) carries the moved timestamps.
    def adjust(kind: str, call: int, value):
        if kind == "path" and call == 2:
            expected.write_bytes(_REWRITTEN)
        return _pinned_row(value, _DRIFT_NS if counters["path"] >= 2 else 0)

    counters = _script_candidate_stats(monkeypatch, expected, adjust)

    snapshot = snapshots.secure_snapshot(root, expected, max_bytes=1024, require_single_link=True)

    assert snapshot is not None
    assert counters["opens"] == 2
    assert snapshot.raw == _REWRITTEN
    assert snapshot.size_bytes == len(_REWRITTEN)


class _ReparseRow:
    """A stat row identical to ``original`` except that the reparse bit is set."""

    def __init__(self, original: object) -> None:
        self._original = original
        self.st_file_attributes = getattr(original, "st_file_attributes", 0) | stat.FILE_ATTRIBUTE_REPARSE_POINT

    def __getattr__(self, name: str) -> object:
        return getattr(self._original, name)


def test_secure_directory_listing_rejects_reparse_seen_only_on_the_after_handle_row(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Every row but the handle re-stat after enumeration is clean; that row alone refuses."""
    import os

    import corpus_ingest_core.secure_local_snapshot as snapshots

    root = tmp_path / "root"
    directory = root / "podcast"
    directory.mkdir(parents=True)
    (directory / "entry.json").write_text("DIRECTORY-SENTINEL", encoding="utf-8")
    assert snapshots.secure_directory_names(root, directory, max_entries=10) == ("entry.json",)

    listed = False
    original_list = snapshots._list_directory_while_open
    original_fstat = os.fstat

    def list_then_mark(descriptor: int, path: Path, max_entries: int) -> list[str]:
        nonlocal listed
        names = original_list(descriptor, path, max_entries)
        listed = True
        return names

    def fstat_reparse_after_listing(descriptor: int):
        value = original_fstat(descriptor)
        return _ReparseRow(value) if listed else value

    monkeypatch.setattr(snapshots, "_list_directory_while_open", list_then_mark)
    monkeypatch.setattr(snapshots.os, "fstat", fstat_reparse_after_listing)

    assert snapshots.secure_directory_names(root, directory, max_entries=10) is None
    assert listed is True
