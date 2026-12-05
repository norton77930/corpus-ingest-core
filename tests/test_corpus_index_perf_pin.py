"""Characterization pins for the corpus index build (audit step 3, fix 2).

The expected values were recorded from origin/main 7050537 before the
scanner and directory-listing work, so a faster build must return exactly
what the streaming build returned.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import use_tmp_data_dirs
from tests.test_corpus_index import (
    _write_audio,
    _write_episode_intelligence,
    _write_episode_seed,
    _write_external_boundary,
    _write_industry_mapping,
    _write_json,
    _write_mentions,
    _write_semantic_review,
    _write_summary,
    _write_transcript,
)

_EXPECTED_SNAPSHOT = Path(__file__).parent / "fixtures" / "corpus_index_snapshot_pin.json"


def _build_pin_corpus(monkeypatch, tmp_path: Path) -> None:
    from corpus_ingest_core import storage
    from corpus_ingest_core.semantic_summary_identity import canonical_semantic_summary_path

    review_dir = use_tmp_data_dirs(monkeypatch, tmp_path)
    # EP672: every family, a reviewed semantic summary, a full study guide and
    # half a workflow derivation.
    _write_episode_seed(monkeypatch, tmp_path, episode_ref="EP672", title="EP672 Alpha")
    _write_audio(monkeypatch, tmp_path)
    _write_transcript(monkeypatch, tmp_path)
    _write_summary(monkeypatch, tmp_path)
    _write_summary(monkeypatch, tmp_path, semantic=True)
    _write_mentions(monkeypatch, tmp_path)
    _write_episode_intelligence(monkeypatch, tmp_path)
    _write_industry_mapping(monkeypatch, tmp_path)
    _write_external_boundary(monkeypatch, tmp_path)
    _write_semantic_review(review_dir, timestamp="20260701-000000")
    canonical = canonical_semantic_summary_path("gooaye", "EP672")
    assert canonical is not None
    stem = canonical.name.removesuffix(".semantic.md")
    guide = storage.study_guide_bundle_paths_from_stem("gooaye", stem)
    guide.bundle_dir.mkdir(parents=True, exist_ok=True)
    for path in (guide.cover_path, guide.summary_path, guide.notes_path, guide.guide_path):
        path.write_text("guide body must not leak", encoding="utf-8")
    storage.workflow_derivation_paths_from_stem("gooaye", stem).prompt_examples_path.write_text(
        "prompt body", encoding="utf-8"
    )

    # EP673: two transcript title variants and a stale semantic summary variant.
    _write_transcript(monkeypatch, tmp_path, episode_ref="EP673", title="Beta")
    _write_transcript(
        monkeypatch,
        tmp_path,
        episode_ref="EP673",
        title="Zeta",
        segments=[{"id": 1, "start": 0.0, "end": 3.0, "text": "only"}],
    )
    _write_summary(monkeypatch, tmp_path, episode_ref="EP673", title="Zeta", semantic=True)
    _write_mentions(monkeypatch, tmp_path, episode_ref="EP673", title="Beta")

    # EP674: a seed and nothing else.
    _write_episode_seed(monkeypatch, tmp_path, episode_ref="EP674", title="EP674 Gamma")

    # EP675: unreadable transcript and mentions JSON; the TXT output is missing.
    transcript = _write_transcript(monkeypatch, tmp_path, episode_ref="EP675", title="Delta", json_text="{not-json")
    transcript.with_suffix(".txt").unlink()
    _write_mentions(
        monkeypatch, tmp_path, episode_ref="EP675", title="Delta", json_text='{"title": "Delta", "mentions": [1,'
    )

    # EP676: an unreadable seed plus an incomplete transcript and extractive summary.
    seed = storage.corpus_episode_seed_asset_path("gooaye", "EP676")
    seed.write_text('{"title": "EP676", "warning_count": }', encoding="utf-8")
    _write_transcript(
        monkeypatch,
        tmp_path,
        episode_ref="EP676",
        title="Epsilon",
        json_text=json.dumps(
            {
                "title": 'Epsilon "quoted" 中',
                "segment_count": 3,
                "completed": False,
                "segments": [{"id": 1, "words": [[0, 1], [1, 2]]}, {"id": 2, "text": "]}\\"}],
            }
        ),
    )
    _write_summary(monkeypatch, tmp_path, episode_ref="EP676", title="Epsilon")

    # A review report for another podcast and an ignored non-timestamped one.
    _write_json(
        review_dir / "zzzz__gooaye__EP673.semantic-review.json",
        {"podcast_id": "gooaye", "episode_ref": "EP673", "review_status": "passed"},
    )


def _normalize(value: Any, tmp_path: Path) -> Any:
    if isinstance(value, dict):
        return {key: _normalize(item, tmp_path) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_normalize(item, tmp_path) for item in value]
    if isinstance(value, Path):
        value = str(value)
    if isinstance(value, str):
        return value.replace(str(tmp_path), "<TMP>").replace(os.sep, "/")
    return value


def _normalized_snapshot(snapshot, tmp_path: Path) -> dict[str, Any]:
    return {
        "result": _normalize(asdict(snapshot.result), tmp_path),
        "payload": _normalize(snapshot.payload, tmp_path),
        "markdown": _normalize(snapshot.markdown, tmp_path),
    }


def test_corpus_index_snapshot_matches_recorded_pin(monkeypatch, tmp_path: Path):
    import corpus_ingest_core.corpus_index as corpus_index

    _build_pin_corpus(monkeypatch, tmp_path)

    actual = _normalized_snapshot(corpus_index._build_corpus_index_snapshot("gooaye"), tmp_path)

    expected = json.loads(_EXPECTED_SNAPSHOT.read_text(encoding="utf-8"))
    assert actual["result"] == expected["result"]
    assert actual["payload"] == expected["payload"]
    assert actual["markdown"] == expected["markdown"]


def test_generate_corpus_index_writes_the_pinned_snapshot(monkeypatch, tmp_path: Path):
    import corpus_ingest_core.corpus_index as corpus_index

    _build_pin_corpus(monkeypatch, tmp_path)

    result = corpus_index.generate_corpus_index("gooaye")

    expected = json.loads(_EXPECTED_SNAPSHOT.read_text(encoding="utf-8"))
    written = json.loads(result.index_json_path.read_text(encoding="utf-8"))
    assert _normalize(written, tmp_path) == expected["payload"]
    assert _normalize(result.index_markdown_path.read_text(encoding="utf-8"), tmp_path) == expected["markdown"]


_TRANSCRIPT_FIELDS = ("title", "segment_count", "last_segment_end_seconds", "completed")

# (case id, file bytes, fields, array_count_fields, expected payload, expected error)
# Errors are recorded with the file path replaced by <PATH>.
_JSON_METADATA_CASES: list[tuple[str, bytes, tuple[str, ...], tuple[str, ...], Any, str | None]] = [
    (
        "valid-transcript",
        b'{"podcast_id": "gooaye", "title": "T", "segment_count": 2, "last_segment_end_seconds": 9.0,'
        b' "completed": true, "segments": [{"id": 1, "text": "a"}, {"id": 2, "text": "b"}]}',
        _TRANSCRIPT_FIELDS,
        ("segments",),
        {
            "title": "T",
            "segment_count": 2,
            "last_segment_end_seconds": 9.0,
            "completed": True,
            "__array_counts__": {"segments": 2},
        },
        None,
    ),
    (
        "truncated",
        b'{"title": "T", "segments": [{"id": 1',
        _TRANSCRIPT_FIELDS,
        ("segments",),
        None,
        "unreadable JSON metadata: <PATH>: unexpected end of JSON",
    ),
    (
        "non-object",
        b"[1, 2]",
        ("title",),
        (),
        None,
        "unreadable JSON metadata: <PATH>: root is not an object",
    ),
    (
        "duplicate-keys",
        b'{"title": "A", "segments": [1], "title": "B", "segments": [1, 2, 3]}',
        ("title",),
        ("segments",),
        {"title": "B", "__array_counts__": {"segments": 3}},
        None,
    ),
    (
        "nested-arrays",
        b'{"segments": [[1, [2, 3]], {"a": [4, {"b": [5]}]}, "]", []], "title": "N"}',
        ("title",),
        ("segments",),
        {"title": "N", "__array_counts__": {"segments": 4}},
        None,
    ),
    (
        "escapes",
        b'{"title": "q\\"uote \\\\ back \\u4e2d\\ud83d\\ude00 \\n", "skip": "x\\"]}y"}',
        ("title",),
        (),
        {"title": 'q"uote \\ back 中\U0001f600 \n', "__array_counts__": {}},
        None,
    ),
    (
        "long-string",
        b'{"body": "' + b"x" * 200_000 + b'", "title": "' + b"a" * 100_000 + b'"}',
        ("title",),
        (),
        {"title": "a" * 100_000, "__array_counts__": {}},
        None,
    ),
    (
        "non-utf8",
        b'{"title": "\xff"}',
        ("title",),
        (),
        None,
        "unreadable JSON metadata: <PATH>: 'utf-8' codec can't decode byte 0xff in position 11: invalid start byte",
    ),
    (
        "non-utf8-after-syntax-error",
        b'{"title" "x", "body": "\xfe"}',
        ("title",),
        (),
        None,
        "unreadable JSON metadata: <PATH>: 'utf-8' codec can't decode byte 0xfe in position 23: invalid start byte",
    ),
    (
        "empty",
        b"",
        ("title",),
        (),
        None,
        "unreadable JSON metadata: <PATH>: unexpected end of JSON",
    ),
    (
        "trailing-garbage",
        b'{"title": "T"} x',
        ("title",),
        (),
        None,
        "unreadable JSON metadata: <PATH>: unexpected trailing JSON content",
    ),
    (
        "utf8-bom",
        b'\xef\xbb\xbf{"title": "T"}',
        ("title",),
        (),
        None,
        "unreadable JSON metadata: <PATH>: root is not an object",
    ),
    (
        "control-char-in-skipped-string",
        b'{"title": "T", "body": "a\x01b"}',
        ("title",),
        (),
        {"title": "T", "__array_counts__": {}},
        None,
    ),
    (
        "control-char-in-captured-string",
        b'{"title": "a\x01"}',
        ("title",),
        (),
        None,
        "unreadable JSON metadata: <PATH>: Invalid control character at: line 1 column 3 (char 2)",
    ),
    (
        "crlf-whitespace",
        b'{\r\n  "title": "T",\r\n  "segments": [\r\n 1\r\n]\r\n}\r\n',
        ("title",),
        ("segments",),
        {"title": "T", "__array_counts__": {"segments": 1}},
        None,
    ),
    (
        "segments-not-array",
        b'{"segments": {"a": [1, 2]}, "title": 7}',
        ("title",),
        ("segments",),
        {"title": 7, "__array_counts__": {"segments": 0}},
        None,
    ),
    (
        "mismatched-brackets-in-captured-value",
        b'{"title": [1, 2}',
        ("title",),
        (),
        None,
        "unreadable JSON metadata: <PATH>: unexpected end of JSON",
    ),
    (
        "missing-colon",
        b'{"title" "T"}',
        ("title",),
        (),
        None,
        "unreadable JSON metadata: <PATH>: object key must be followed by ':'",
    ),
    (
        "unquoted-key",
        b"{title: 1}",
        ("title",),
        (),
        None,
        "unreadable JSON metadata: <PATH>: object key must be a string",
    ),
    (
        "bad-array-separator",
        b'{"segments": [1 2]}',
        (),
        ("segments",),
        None,
        "unreadable JSON metadata: <PATH>: Extra data: line 1 column 3 (char 2)",
    ),
    (
        "empty-object-with-whitespace",
        b"  {}  \n",
        ("title",),
        ("segments",),
        {"__array_counts__": {}},
        None,
    ),
    (
        "nested-title-object-and-infinity",
        b'{"title": {"a": [1, "}"]}, "segment_count": -Infinity, "completed": null}',
        _TRANSCRIPT_FIELDS,
        ("segments",),
        {"title": {"a": [1, "}"]}, "segment_count": float("-inf"), "completed": None, "__array_counts__": {}},
        None,
    ),
]


@pytest.mark.parametrize(
    ("data", "fields", "array_count_fields", "expected_payload", "expected_error"),
    [case[1:] for case in _JSON_METADATA_CASES],
    ids=[case[0] for case in _JSON_METADATA_CASES],
)
def test_load_json_metadata_results_match_recorded_pin(
    tmp_path: Path, data, fields, array_count_fields, expected_payload, expected_error
):
    import corpus_ingest_core.corpus_index as corpus_index

    path = tmp_path / "artifact.json"
    path.write_bytes(data)

    payload, error = corpus_index._load_json_metadata(path, fields=fields, array_count_fields=array_count_fields)

    assert payload == expected_payload
    assert (None if error is None else error.replace(str(path), "<PATH>")) == expected_error
    if payload is not None:
        assert list(payload) == list(expected_payload)


def test_build_cache_glob_matches_path_glob_on_this_platform(tmp_path: Path):
    import corpus_ingest_core.corpus_index as corpus_index

    names = [
        "EP672__a.md",
        "ep672__b.md",
        "EP672__c.Semantic.md",
        "EP672__d.semantic.md",
        "EP672x__e.md",
        "EP[1]__f.md",
        "EP1__g.md",
        ".EP672__h.md",
        "EP672__.md",
    ]
    for name in names:
        (tmp_path / name).write_text("x", encoding="utf-8")
    (tmp_path / "EP672__dir.md").mkdir()
    cache = corpus_index._BuildCache(frozenset())

    for episode_ref in ("EP672", "ep672", "EP[1]", "EP1", "EP*"):
        for pattern in (f"{episode_ref}__*.semantic.md", f"{episode_ref}__*.md"):
            assert cache.glob(tmp_path, pattern) == sorted(tmp_path.glob(pattern)), pattern
    assert cache.glob(tmp_path / "missing", "EP672__*.md") == sorted((tmp_path / "missing").glob("EP672__*.md"))


def test_json_metadata_over_the_size_bound_streams_with_the_same_result(monkeypatch, tmp_path: Path):
    import corpus_ingest_core.corpus_index as corpus_index

    path = tmp_path / "transcript.json"
    path.write_text(
        json.dumps({"title": "T", "segment_count": 3, "segments": [{"id": 1}, {"id": 2}, {"id": 3}]}),
        encoding="utf-8",
    )
    fields = ("title", "segment_count")
    small = corpus_index._load_json_metadata(path, fields=fields, array_count_fields=("segments",))

    scans: list[Path] = []
    original_scan = corpus_index._JsonMetadataScanner.scan

    def counting_scan(self):
        scans.append(self._path)
        return original_scan(self)

    monkeypatch.setattr(corpus_index._JsonMetadataScanner, "scan", counting_scan)
    monkeypatch.setattr(corpus_index, "_JSON_METADATA_FAST_PATH_MAX_BYTES", 16)
    streamed = corpus_index._load_json_metadata(path, fields=fields, array_count_fields=("segments",))

    assert scans == [path]
    assert streamed == small == ({"title": "T", "segment_count": 3, "__array_counts__": {"segments": 3}}, None)


def _count_build_work(monkeypatch, tmp_path: Path, episode_count: int) -> dict[str, int]:
    import corpus_ingest_core.corpus_index as corpus_index

    use_tmp_data_dirs(monkeypatch, tmp_path)
    for number in range(episode_count):
        episode_ref = f"EP{800 + number}"
        _write_episode_seed(monkeypatch, tmp_path, episode_ref=episode_ref, title=f"{episode_ref} Title")
        _write_transcript(monkeypatch, tmp_path, episode_ref=episode_ref, title="Title")
        _write_summary(monkeypatch, tmp_path, episode_ref=episode_ref, title="Title")
        _write_summary(monkeypatch, tmp_path, episode_ref=episode_ref, title="Title", semantic=True)
        _write_mentions(monkeypatch, tmp_path, episode_ref=episode_ref, title="Title")

    counts = {"iterdir": 0, "glob": 0, "canonical": 0, "scanner": 0}
    original_iterdir = Path.iterdir
    original_glob = Path.glob
    original_canonical = corpus_index.canonical_semantic_summary_path
    original_scan = corpus_index._JsonMetadataScanner.scan

    def counting_iterdir(self):
        counts["iterdir"] += 1
        return original_iterdir(self)

    def counting_glob(self, *args, **kwargs):
        counts["glob"] += 1
        return original_glob(self, *args, **kwargs)

    def counting_canonical(*args, **kwargs):
        counts["canonical"] += 1
        return original_canonical(*args, **kwargs)

    def counting_scan(self):
        counts["scanner"] += 1
        return original_scan(self)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "iterdir", counting_iterdir)
        patch.setattr(Path, "glob", counting_glob)
        patch.setattr(corpus_index, "canonical_semantic_summary_path", counting_canonical)
        patch.setattr(corpus_index._JsonMetadataScanner, "scan", counting_scan)
        snapshot = corpus_index._build_corpus_index_snapshot("gooaye")
    assert snapshot.result.episode_count == episode_count
    return counts


def test_corpus_index_build_lists_each_directory_once_and_parses_valid_json_without_the_scanner(
    monkeypatch, tmp_path: Path
):
    small = _count_build_work(monkeypatch, tmp_path / "small", 2)
    large = _count_build_work(monkeypatch, tmp_path / "large", 6)

    # Directory listings do not grow with the episode count.
    assert large["iterdir"] == small["iterdir"]
    assert large["glob"] == small["glob"]
    # The canonical summary identity is resolved once per episode.
    assert small["canonical"] == 2
    assert large["canonical"] == 6
    # Small valid JSON artifacts never reach the character-by-character scanner.
    assert large["scanner"] == 0
