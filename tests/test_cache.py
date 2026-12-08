from __future__ import annotations

import json
import re
import sqlite3
import sys

import pytest


def _use_tmp_data_dirs(monkeypatch, tmp_path):
    from corpus_ingest_core import storage

    monkeypatch.setattr(storage, "TRANSCRIPTS_DIR", tmp_path / "transcripts")
    monkeypatch.setattr(storage, "SUMMARIES_DIR", tmp_path / "summaries")
    monkeypatch.setattr(storage, "MENTIONS_DIR", tmp_path / "mentions")
    monkeypatch.setattr(storage, "CACHE_DIR", tmp_path / "cache")


def _write_transcript(
    monkeypatch,
    tmp_path,
    *,
    podcast_id="gooaye",
    episode_ref="EP672",
    title="EP672 title",
    segments=None,
    json_text=None,
):
    from corpus_ingest_core.storage import transcript_asset_paths

    _use_tmp_data_dirs(monkeypatch, tmp_path)
    if segments is None:
        segments = [
            {"id": 1, "start": 1.0, "end": 5.0, "text": "台積電 第一段"},
            {"id": 2, "start": 8.0, "end": 12.0, "text": "第二段文字"},
        ]
    paths = transcript_asset_paths(podcast_id, episode_ref, title)
    paths.text_path.parent.mkdir(parents=True, exist_ok=True)
    paths.text_path.write_text("\n".join(s["text"] for s in segments), encoding="utf-8")
    paths.srt_path.write_text("1\n00:00:01,000 --> 00:00:05,000\n字幕\n", encoding="utf-8")
    if json_text is None:
        payload = {
            "podcast_id": podcast_id,
            "episode_ref": episode_ref,
            "title": title,
            "segment_count": len(segments),
            "last_segment_end_seconds": segments[-1]["end"] if segments else None,
            "segments": segments,
        }
        json_text = json.dumps(payload, ensure_ascii=False)
    paths.json_path.write_text(json_text, encoding="utf-8")
    return paths


def _write_mentions(monkeypatch, tmp_path, *, podcast_id="gooaye", episode_ref="EP672", title="EP672 title"):
    from corpus_ingest_core.storage import mention_asset_paths

    _use_tmp_data_dirs(monkeypatch, tmp_path)
    paths = mention_asset_paths(podcast_id, episode_ref, title)
    paths.json_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "podcast_id": podcast_id,
        "episode_ref": episode_ref,
        "title": title,
        "extraction_mode": "deterministic-rules",
        "segment_count": 2,
        "mention_count": 1,
        "mentions": [
            {
                "type": "company",
                "text": "台積電",
                "normalized_text": "台積電",
                "count": 2,
                "confidence": "rule",
                "evidence": [
                    {
                        "segment_id": 1,
                        "start": 1.0,
                        "end": 5.0,
                        "timestamp": "[00:00:01 - 00:00:05]",
                        "text": "台積電 第一段",
                    }
                ],
            }
        ],
    }
    paths.json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    paths.markdown_path.write_text("# mentions", encoding="utf-8")
    return paths


def test_initialize_cache_creates_schema(tmp_path):
    from corpus_ingest_core.cache import initialize_cache

    db_path = initialize_cache(tmp_path / "cache.sqlite3")

    with sqlite3.connect(db_path) as connection:
        tables = {row[0] for row in connection.execute("select name from sqlite_master where type = 'table'")}
    assert {"episodes", "transcript_segments", "mentions", "mention_evidence"} <= tables


def test_is_fts5_available_returns_boolean(tmp_path):
    from corpus_ingest_core.cache import initialize_cache, is_fts5_available

    db_path = initialize_cache(tmp_path / "cache.sqlite3")

    assert isinstance(is_fts5_available(db_path), bool)


def test_index_episode_indexes_valid_transcript_segments(monkeypatch, tmp_path):
    from corpus_ingest_core.cache import index_episode

    _write_transcript(monkeypatch, tmp_path)
    db_path = tmp_path / "cache.sqlite3"

    result = index_episode("gooaye", "EP672", db_path=db_path)

    with sqlite3.connect(db_path) as connection:
        segment_count = connection.execute("select count(*) from transcript_segments").fetchone()[0]
        title = connection.execute("select title from episodes").fetchone()[0]
    assert result.indexed is True
    assert result.transcript_segment_count == 2
    assert segment_count == 2
    assert title == "EP672 title"


def test_index_episode_indexes_mentions_json(monkeypatch, tmp_path):
    from corpus_ingest_core.cache import index_episode

    _write_transcript(monkeypatch, tmp_path)
    _write_mentions(monkeypatch, tmp_path)
    db_path = tmp_path / "cache.sqlite3"

    result = index_episode("gooaye", "EP672", db_path=db_path)

    with sqlite3.connect(db_path) as connection:
        mention_count = connection.execute("select count(*) from mentions").fetchone()[0]
        evidence_count = connection.execute("select count(*) from mention_evidence").fetchone()[0]
        markdown_path = connection.execute("select mentions_markdown_path from episodes").fetchone()[0]
    assert result.mention_count == 1
    assert mention_count == 1
    assert evidence_count == 1
    assert markdown_path.endswith("EP672__EP672_title.mentions.md")
    assert ".mentions.mentions.md" not in markdown_path


def test_index_episode_records_corrupt_transcript_problem(monkeypatch, tmp_path):
    from corpus_ingest_core.cache import index_episode

    _write_transcript(monkeypatch, tmp_path, json_text="{not-json")

    result = index_episode("gooaye", "EP672", db_path=tmp_path / "cache.sqlite3")

    assert result.indexed is False
    assert result.problems


def test_index_episode_force_replaces_old_segments(monkeypatch, tmp_path):
    from corpus_ingest_core.cache import index_episode

    db_path = tmp_path / "cache.sqlite3"
    _write_transcript(monkeypatch, tmp_path)
    index_episode("gooaye", "EP672", db_path=db_path)
    _write_transcript(
        monkeypatch,
        tmp_path,
        segments=[{"id": 1, "start": 2.0, "end": 3.0, "text": "台積電 updated"}],
    )

    result = index_episode("gooaye", "EP672", force=True, db_path=db_path)

    with sqlite3.connect(db_path) as connection:
        segment_count = connection.execute("select count(*) from transcript_segments").fetchone()[0]
    assert result.transcript_segment_count == 1
    assert segment_count == 1


def test_index_episode_records_warning_when_fts5_unavailable(monkeypatch, tmp_path):
    from corpus_ingest_core import cache

    db_path = tmp_path / "cache.sqlite3"
    _write_transcript(monkeypatch, tmp_path)
    monkeypatch.setattr(cache, "is_fts5_available", lambda db_path=None: False)

    result = cache.index_episode("gooaye", "EP672", db_path=db_path)

    assert result.indexed is True
    assert any("FTS5" in warning for warning in result.warnings)


def test_rebuild_cache_scans_fixture_artifacts(monkeypatch, tmp_path):
    from corpus_ingest_core.cache import rebuild_cache

    _write_transcript(monkeypatch, tmp_path)
    _write_mentions(monkeypatch, tmp_path)

    result = rebuild_cache(podcast_id="gooaye", force=True, db_path=tmp_path / "cache.sqlite3")

    assert result.indexed_episode_count == 1
    assert result.skipped_episode_count == 0


def test_red_rebuild_cache_ignores_transient_artifact_siblings(monkeypatch, tmp_path):
    from corpus_ingest_core import storage
    from corpus_ingest_core.cache import rebuild_cache

    transcript = _write_transcript(monkeypatch, tmp_path)
    _write_mentions(monkeypatch, tmp_path)
    # Crash leftovers from the compensating writers: same directory, same
    # "<ref>__<slug>" stem, but never an artifact the cache should index.
    for leftover in (
        transcript.json_path.with_name(f".{transcript.json_path.name}.deadbeef.superseded"),
        transcript.json_path.with_name(f".{transcript.json_path.name}.deadbeef.restore.part"),
        (storage.MENTIONS_DIR / "gooaye" / "EP672__EP672-title.mentions.json.deadbeef.part"),
    ):
        leftover.write_bytes(b"{}")

    result = rebuild_cache(podcast_id="gooaye", force=True, db_path=tmp_path / "cache.sqlite3")

    assert result.indexed_episode_count == 1
    assert result.skipped_episode_count == 0
    assert result.problems == []


def test_rebuild_cache_records_non_numeric_mention_count_and_indexes_remaining_episodes(monkeypatch, tmp_path):
    from corpus_ingest_core.cache import rebuild_cache

    _write_transcript(monkeypatch, tmp_path, episode_ref="EP100", title="EP100 title")
    bad_mentions = _write_mentions(monkeypatch, tmp_path, episode_ref="EP100", title="EP100 title")
    payload = json.loads(bad_mentions.json_path.read_text(encoding="utf-8"))
    payload["mentions"][0]["count"] = "many"
    bad_mentions.json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    _write_transcript(monkeypatch, tmp_path, episode_ref="EP200", title="EP200 title")
    _write_mentions(monkeypatch, tmp_path, episode_ref="EP200", title="EP200 title")
    db_path = tmp_path / "cache.sqlite3"

    result = rebuild_cache(podcast_id="gooaye", force=True, db_path=db_path)

    with sqlite3.connect(db_path) as connection:
        indexed_refs = {row[0] for row in connection.execute("select episode_ref from episodes")}
    assert "EP200" in indexed_refs
    assert result.skipped_episode_count == 1
    assert result.indexed_episode_count == 1
    assert any("mentions JSON" in problem for problem in result.problems)


def _write_seed(monkeypatch, tmp_path, *, podcast_id="gooaye", episode_ref, title):
    from corpus_ingest_core import storage

    monkeypatch.setattr(storage, "CORPUS_DIR", tmp_path / "corpus")
    path = storage.corpus_episode_seed_asset_path(podcast_id, episode_ref)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"podcast_id": podcast_id, "episode_ref": episode_ref, "title": title}),
        encoding="utf-8",
    )
    return path


def test_rebuild_cache_resolves_seeded_ref_ending_in_underscore(monkeypatch, tmp_path):
    from corpus_ingest_core.cache import rebuild_cache

    _write_seed(monkeypatch, tmp_path, episode_ref="dQw4w9WgXc_", title="My Title")
    transcript = _write_transcript(monkeypatch, tmp_path, episode_ref="dQw4w9WgXc_", title="My Title")
    assert transcript.json_path.name == "dQw4w9WgXc___My_Title.json"
    db_path = tmp_path / "cache.sqlite3"

    result = rebuild_cache(podcast_id="gooaye", force=True, db_path=db_path)

    with sqlite3.connect(db_path) as connection:
        indexed_refs = {row[0] for row in connection.execute("select episode_ref from episodes")}
    assert indexed_refs == {"dQw4w9WgXc_"}
    assert result.indexed_episode_count == 1
    assert result.skipped_episode_count == 0


def test_rebuild_cache_resolves_seeded_ref_with_internal_double_underscore(monkeypatch, tmp_path):
    from corpus_ingest_core.cache import rebuild_cache

    _write_seed(monkeypatch, tmp_path, episode_ref="ab__cdefghi", title="Title")
    transcript = _write_transcript(monkeypatch, tmp_path, episode_ref="ab__cdefghi", title="Title")
    assert transcript.json_path.name == "ab__cdefghi__Title.json"
    assert transcript.text_path.name == "ab__cdefghi__Title.txt"
    assert transcript.srt_path.name == "ab__cdefghi__Title.srt"
    db_path = tmp_path / "cache.sqlite3"

    result = rebuild_cache(podcast_id="gooaye", force=True, db_path=db_path)

    with sqlite3.connect(db_path) as connection:
        indexed_refs = {row[0] for row in connection.execute("select episode_ref from episodes")}
    assert indexed_refs == {"ab__cdefghi"}
    assert "ab" not in indexed_refs
    assert result.indexed_episode_count == 1
    assert result.skipped_episode_count == 0


def test_rebuild_cache_ignores_artifact_with_unsafe_episode_ref_and_warns(monkeypatch, tmp_path):
    from corpus_ingest_core import storage
    from corpus_ingest_core.cache import rebuild_cache

    _write_transcript(monkeypatch, tmp_path)
    stray = storage.SUMMARIES_DIR / "gooaye" / "my notes__x.md"
    stray.parent.mkdir(parents=True, exist_ok=True)
    stray.write_text("stray", encoding="utf-8")
    db_path = tmp_path / "cache.sqlite3"

    result = rebuild_cache(podcast_id="gooaye", force=True, db_path=db_path)

    with sqlite3.connect(db_path) as connection:
        indexed_refs = {row[0] for row in connection.execute("select episode_ref from episodes")}
    assert indexed_refs == {"EP672"}
    assert result.indexed_episode_count == 1
    assert result.skipped_episode_count == 0
    assert result.problems == []
    assert "ignored artifact with an unsafe episode ref: gooaye/my notes__x.md" in result.warnings


def test_rebuild_cache_skips_ambiguous_transcript_and_indexes_the_rest(monkeypatch, tmp_path):
    from corpus_ingest_core import storage
    from corpus_ingest_core.cache import rebuild_cache

    _write_transcript(monkeypatch, tmp_path, episode_ref="EPX", title="Alpha")
    _write_transcript(monkeypatch, tmp_path, episode_ref="EPX", title="Beta")
    _write_transcript(monkeypatch, tmp_path, episode_ref="EP200", title="EP200 title")
    monkeypatch.setattr(storage, "CORPUS_DIR", tmp_path / "corpus")
    db_path = tmp_path / "cache.sqlite3"

    result = rebuild_cache(podcast_id="gooaye", force=True, db_path=db_path)

    with sqlite3.connect(db_path) as connection:
        indexed_refs = {row[0] for row in connection.execute("select episode_ref from episodes")}
    assert "EP200" in indexed_refs
    assert result.indexed_episode_count == 1
    assert result.skipped_episode_count == 1
    assert any("gooaye/EPX" in problem and "ambiguous" in problem for problem in result.problems)


def test_rebuild_cache_skips_episode_with_infinite_timestamp_and_indexes_the_rest(monkeypatch, tmp_path):
    from corpus_ingest_core.cache import rebuild_cache

    _write_transcript(
        monkeypatch,
        tmp_path,
        episode_ref="EP1",
        title="Infinite",
        json_text=(
            '{"podcast_id": "gooaye", "episode_ref": "EP1", "title": "Infinite", "segment_count": 1,'
            ' "segments": [{"id": 1, "start": 1.0, "end": Infinity, "text": "never ends"}]}'
        ),
    )
    _write_transcript(monkeypatch, tmp_path, episode_ref="EP200", title="EP200 title")
    db_path = tmp_path / "cache.sqlite3"

    result = rebuild_cache(podcast_id="gooaye", force=True, db_path=db_path)

    with sqlite3.connect(db_path) as connection:
        indexed_refs = {row[0] for row in connection.execute("select episode_ref from episodes")}
        segment_refs = {row[0] for row in connection.execute("select distinct episode_ref from transcript_segments")}
    assert "EP200" in indexed_refs
    assert segment_refs == {"EP200"}
    assert result.indexed_episode_count == 1
    assert result.skipped_episode_count == 1
    assert any("無法索引" in problem for problem in result.problems)


def test_rebuild_cache_skips_non_slug_podcast_directory_and_indexes_the_rest(monkeypatch, tmp_path):
    from corpus_ingest_core import storage
    from corpus_ingest_core.cache import rebuild_cache

    _write_transcript(monkeypatch, tmp_path)
    bad_dir = storage.TRANSCRIPTS_DIR / "Bad Podcast!"
    bad_dir.mkdir(parents=True)
    # Identity matches the directory name, so resolution reaches storage._safe_slug.
    bad_payload = {"podcast_id": "Bad Podcast!", "episode_ref": "EP1", "title": "title", "segments": []}
    (bad_dir / "EP1__title.json").write_text(json.dumps(bad_payload), encoding="utf-8")
    db_path = tmp_path / "cache.sqlite3"

    result = rebuild_cache(force=True, db_path=db_path)

    with sqlite3.connect(db_path) as connection:
        indexed = {tuple(row) for row in connection.execute("select podcast_id, episode_ref from episodes")}
    assert ("gooaye", "EP672") in indexed
    assert result.indexed_episode_count == 1
    assert result.skipped_episode_count == 1
    assert result.problems


def _read_episode_row(db_path, episode_ref):
    with sqlite3.connect(db_path) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute("select * from episodes where episode_ref = ?", (episode_ref,)).fetchone()
        segment_texts = [
            segment["text"]
            for segment in connection.execute(
                "select text from transcript_segments where episode_ref = ? order by start", (episode_ref,)
            )
        ]
    return row, segment_texts


def test_index_episode_takes_every_column_from_the_seeded_variant(monkeypatch, tmp_path):
    from corpus_ingest_core.cache import index_episode

    alpha = _write_transcript(
        monkeypatch,
        tmp_path,
        episode_ref="EP1",
        title="Alpha",
        segments=[
            {"id": 1, "start": 1.0, "end": 2.0, "text": "alpha only one"},
            {"id": 2, "start": 3.0, "end": 4.0, "text": "alpha only two"},
            {"id": 3, "start": 5.0, "end": 6.0, "text": "alpha only three"},
        ],
    )
    zeta = _write_transcript(
        monkeypatch,
        tmp_path,
        episode_ref="EP1",
        title="Zeta",
        segments=[{"id": 1, "start": 7.0, "end": 9.0, "text": "zeta only"}],
    )
    _write_seed(monkeypatch, tmp_path, episode_ref="EP1", title="Zeta")
    assert alpha.json_path.name < zeta.json_path.name
    db_path = tmp_path / "cache.sqlite3"

    result = index_episode("gooaye", "EP1", db_path=db_path)

    row, segment_texts = _read_episode_row(db_path, "EP1")
    assert row["transcript_status"] == "valid"
    assert row["segment_count"] == 1
    assert row["title"] == "Zeta"
    assert segment_texts == ["zeta only"]
    assert row["transcript_json_path"] == str(zeta.json_path)
    assert row["transcript_text_path"] == str(zeta.text_path)
    assert row["transcript_srt_path"] == str(zeta.srt_path)
    assert result.transcript_segment_count == 1


def test_index_episode_uses_the_selection_validation_made_even_if_a_variant_appears_later(monkeypatch, tmp_path):
    from corpus_ingest_core import cache

    alpha = _write_transcript(
        monkeypatch,
        tmp_path,
        episode_ref="EP1",
        title="Alpha",
        segments=[
            {"id": 1, "start": 1.0, "end": 2.0, "text": "alpha only one"},
            {"id": 2, "start": 3.0, "end": 4.0, "text": "alpha only two"},
            {"id": 3, "start": 5.0, "end": 6.0, "text": "alpha only three"},
        ],
    )
    real_validate = cache.validate_transcript

    def validate_then_add_a_variant(podcast_id, episode_ref):
        result = real_validate(podcast_id, episode_ref)
        _write_transcript(
            monkeypatch,
            tmp_path,
            episode_ref="EP1",
            title="Zeta",
            segments=[{"id": 1, "start": 7.0, "end": 9.0, "text": "zeta only"}],
        )
        _write_seed(monkeypatch, tmp_path, episode_ref="EP1", title="Zeta")
        return result

    monkeypatch.setattr(cache, "validate_transcript", validate_then_add_a_variant)
    db_path = tmp_path / "cache.sqlite3"

    cache.index_episode("gooaye", "EP1", db_path=db_path)

    row, segment_texts = _read_episode_row(db_path, "EP1")
    assert row["transcript_status"] == "valid"
    assert row["segment_count"] == 3
    assert row["title"] == "Alpha"
    assert segment_texts == ["alpha only one", "alpha only two", "alpha only three"]
    assert row["transcript_json_path"] == str(alpha.json_path)
    assert row["transcript_text_path"] == str(alpha.text_path)
    assert row["transcript_srt_path"] == str(alpha.srt_path)


def test_index_episode_skips_a_first_sorted_file_that_fails_identity(monkeypatch, tmp_path):
    from corpus_ingest_core.cache import index_episode

    wrong_ref = json.dumps(
        {
            "podcast_id": "gooaye",
            "episode_ref": "EP999",
            "title": "Alpha",
            "segment_count": 2,
            "segments": [
                {"id": 1, "start": 1.0, "end": 2.0, "text": "alpha wrong one"},
                {"id": 2, "start": 3.0, "end": 4.0, "text": "alpha wrong two"},
            ],
        }
    )
    alpha = _write_transcript(monkeypatch, tmp_path, episode_ref="EP1", title="Alpha", json_text=wrong_ref)
    zeta = _write_transcript(
        monkeypatch,
        tmp_path,
        episode_ref="EP1",
        title="Zeta",
        segments=[{"id": 1, "start": 7.0, "end": 9.0, "text": "zeta only"}],
    )
    assert alpha.json_path.name < zeta.json_path.name
    db_path = tmp_path / "cache.sqlite3"

    index_episode("gooaye", "EP1", db_path=db_path)

    row, segment_texts = _read_episode_row(db_path, "EP1")
    assert row["transcript_status"] == "valid"
    assert row["segment_count"] == 1
    assert row["title"] == "Zeta"
    assert segment_texts == ["zeta only"]
    assert row["transcript_json_path"] == str(zeta.json_path)
    assert row["transcript_text_path"] == str(zeta.text_path)
    assert row["transcript_srt_path"] == str(zeta.srt_path)


def test_index_episode_stores_nothing_from_files_when_none_is_identity_valid(monkeypatch, tmp_path):
    from corpus_ingest_core.cache import index_episode

    for title in ("Alpha", "Zeta"):
        wrong_ref = json.dumps(
            {
                "podcast_id": "gooaye",
                "episode_ref": "EP999",
                "title": f"{title} wrong title",
                "segment_count": 1,
                "segments": [{"id": 1, "start": 1.0, "end": 2.0, "text": f"{title} wrong text"}],
            }
        )
        _write_transcript(monkeypatch, tmp_path, episode_ref="EP1", title=title, json_text=wrong_ref)
    db_path = tmp_path / "cache.sqlite3"

    index_episode("gooaye", "EP1", db_path=db_path)

    row, segment_texts = _read_episode_row(db_path, "EP1")
    assert row["transcript_status"] == "missing"
    assert row["transcript_json_path"] is None
    assert row["transcript_text_path"] is None
    assert row["transcript_srt_path"] is None
    assert row["title"] == "EP1"
    assert row["segment_count"] == 0
    assert segment_texts == []


def test_index_episode_reads_null_segment_text_as_empty(monkeypatch, tmp_path):
    from corpus_ingest_core.cache import index_episode

    transcript = _write_transcript(monkeypatch, tmp_path)
    payload = json.loads(transcript.json_path.read_text(encoding="utf-8"))
    payload["segments"][0]["text"] = None
    transcript.json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    db_path = tmp_path / "cache.sqlite3"

    index_episode("gooaye", "EP672", db_path=db_path)

    with sqlite3.connect(db_path) as connection:
        texts = [row[0] for row in connection.execute("select text from transcript_segments order by start")]
    assert texts == ["", "第二段文字"]
    assert "None" not in texts


def test_rebuild_cache_does_not_fail_when_fts5_unavailable(monkeypatch, tmp_path):
    from corpus_ingest_core import cache

    _write_transcript(monkeypatch, tmp_path)
    monkeypatch.setattr(cache, "is_fts5_available", lambda db_path=None: False)

    result = cache.rebuild_cache(
        podcast_id="gooaye",
        force=True,
        db_path=tmp_path / "cache.sqlite3",
    )

    assert result.indexed_episode_count == 1
    assert any("FTS5" in warning for warning in result.warnings)


_PIN_TRANSCRIPTS = {
    "EP1": (
        "Alpha",
        [
            {"id": 1, "start": 0.0, "end": 4.0, "text": "alpha nvidia opening"},
            {"id": 2, "start": 4.0, "end": 9.0, "text": "alpha closing words"},
        ],
    ),
    "EP2": (
        "Beta",
        [
            {"id": 1, "start": 0.0, "end": 3.0, "text": "beta nvidia intro"},
            {"id": 2, "start": 3.0, "end": 6.0, "text": "beta middle"},
            {"id": 3, "start": 6.0, "end": 10.0, "text": "beta outro"},
        ],
    ),
    "EP3": ("Gamma", [{"id": 1, "start": 1.0, "end": 2.0, "text": "gamma only"}]),
}
_PIN_CHANGED_EP2 = [
    {"id": 1, "start": 0.0, "end": 5.0, "text": "beta rewritten nvidia"},
    {"id": 2, "start": 5.0, "end": 7.5, "text": "beta tail"},
]


def _write_pin_corpus(monkeypatch, tmp_path):
    for episode_ref, (title, segments) in _PIN_TRANSCRIPTS.items():
        _write_transcript(monkeypatch, tmp_path, episode_ref=episode_ref, title=title, segments=segments)
    for episode_ref in ("EP1", "EP2"):
        _write_mentions(monkeypatch, tmp_path, episode_ref=episode_ref, title=_PIN_TRANSCRIPTS[episode_ref][0])


def _read_cache_rows(db_path, tmp_path):
    def normalized(value):
        if isinstance(value, str):
            return value.replace(str(tmp_path), "<tmp>").replace("\\", "/")
        return value

    with sqlite3.connect(db_path) as connection:
        episodes = [
            tuple(normalized(value) for value in row)
            for row in connection.execute(
                """
                select podcast_id, episode_ref, title, published_at, duration, guid, link, audio_url,
                       transcript_json_path, transcript_text_path, transcript_srt_path,
                       extractive_summary_path, semantic_summary_path,
                       mentions_json_path, mentions_markdown_path,
                       transcript_status, segment_count, last_segment_end_seconds
                from episodes order by podcast_id, episode_ref
                """
            )
        ]
        segments = connection.execute(
            """
            select podcast_id, episode_ref, segment_id, start, end, timestamp, text
            from transcript_segments order by podcast_id, episode_ref, segment_id, text
            """
        ).fetchall()
        fts = connection.execute(
            """
            select podcast_id, episode_ref, segment_id, text
            from transcript_segments_fts order by podcast_id, episode_ref, segment_id, text
            """
        ).fetchall()
        mentions = connection.execute(
            """
            select podcast_id, episode_ref, mention_type, text, normalized_text, count, confidence
            from mentions order by podcast_id, episode_ref, mention_type, normalized_text
            """
        ).fetchall()
        mention_evidence = connection.execute(
            """
            select podcast_id, episode_ref, mention_type, normalized_text, segment_id, start, end, timestamp, text
            from mention_evidence order by podcast_id, episode_ref, mention_type, normalized_text, segment_id, text
            """
        ).fetchall()
        matched = connection.execute(
            """
            select podcast_id, episode_ref, segment_id, text
            from transcript_segments_fts where transcript_segments_fts match ?
            order by podcast_id, episode_ref, segment_id, text
            """,
            ("nvidia",),
        ).fetchall()
    return {
        "episodes": episodes,
        "segments": segments,
        "fts": fts,
        "mentions": mentions,
        "mention_evidence": mention_evidence,
        "matched": matched,
    }


def _pin_episode_row(episode_ref, title, *, mentions, segment_count, last_end):
    stem = f"{episode_ref}__{title}"
    return (
        "gooaye",
        episode_ref,
        title,
        None,
        None,
        None,
        None,
        None,
        f"<tmp>/transcripts/gooaye/{stem}.json",
        f"<tmp>/transcripts/gooaye/{stem}.txt",
        f"<tmp>/transcripts/gooaye/{stem}.srt",
        None,
        None,
        f"<tmp>/mentions/gooaye/{stem}.mentions.json" if mentions else None,
        f"<tmp>/mentions/gooaye/{stem}.mentions.md" if mentions else None,
        "valid",
        segment_count,
        last_end,
    )


_PIN_MENTIONS = [
    ("gooaye", "EP1", "company", "台積電", "台積電", 2, "rule"),
    ("gooaye", "EP2", "company", "台積電", "台積電", 2, "rule"),
]
_PIN_MENTION_EVIDENCE = [
    ("gooaye", "EP1", "company", "台積電", "1", 1.0, 5.0, "[00:00:01 - 00:00:05]", "台積電 第一段"),
    ("gooaye", "EP2", "company", "台積電", "1", 1.0, 5.0, "[00:00:01 - 00:00:05]", "台積電 第一段"),
]
_PIN_ROWS_BEFORE_CHANGE = {
    "episodes": [
        _pin_episode_row("EP1", "Alpha", mentions=True, segment_count=2, last_end=9.0),
        _pin_episode_row("EP2", "Beta", mentions=True, segment_count=3, last_end=10.0),
        _pin_episode_row("EP3", "Gamma", mentions=False, segment_count=1, last_end=2.0),
    ],
    "segments": [
        ("gooaye", "EP1", "1", 0.0, 4.0, "[00:00:00 - 00:00:04]", "alpha nvidia opening"),
        ("gooaye", "EP1", "2", 4.0, 9.0, "[00:00:04 - 00:00:09]", "alpha closing words"),
        ("gooaye", "EP2", "1", 0.0, 3.0, "[00:00:00 - 00:00:03]", "beta nvidia intro"),
        ("gooaye", "EP2", "2", 3.0, 6.0, "[00:00:03 - 00:00:06]", "beta middle"),
        ("gooaye", "EP2", "3", 6.0, 10.0, "[00:00:06 - 00:00:10]", "beta outro"),
        ("gooaye", "EP3", "1", 1.0, 2.0, "[00:00:01 - 00:00:02]", "gamma only"),
    ],
    "fts": [
        ("gooaye", "EP1", "1", "alpha nvidia opening"),
        ("gooaye", "EP1", "2", "alpha closing words"),
        ("gooaye", "EP2", "1", "beta nvidia intro"),
        ("gooaye", "EP2", "2", "beta middle"),
        ("gooaye", "EP2", "3", "beta outro"),
        ("gooaye", "EP3", "1", "gamma only"),
    ],
    "mentions": _PIN_MENTIONS,
    "mention_evidence": _PIN_MENTION_EVIDENCE,
    "matched": [
        ("gooaye", "EP1", "1", "alpha nvidia opening"),
        ("gooaye", "EP2", "1", "beta nvidia intro"),
    ],
}
_PIN_ROWS_AFTER_CHANGE = {
    "episodes": [
        _pin_episode_row("EP1", "Alpha", mentions=True, segment_count=2, last_end=9.0),
        _pin_episode_row("EP2", "Beta", mentions=True, segment_count=2, last_end=7.5),
        _pin_episode_row("EP3", "Gamma", mentions=False, segment_count=1, last_end=2.0),
    ],
    "segments": [
        ("gooaye", "EP1", "1", 0.0, 4.0, "[00:00:00 - 00:00:04]", "alpha nvidia opening"),
        ("gooaye", "EP1", "2", 4.0, 9.0, "[00:00:04 - 00:00:09]", "alpha closing words"),
        ("gooaye", "EP2", "1", 0.0, 5.0, "[00:00:00 - 00:00:05]", "beta rewritten nvidia"),
        ("gooaye", "EP2", "2", 5.0, 7.5, "[00:00:05 - 00:00:07]", "beta tail"),
        ("gooaye", "EP3", "1", 1.0, 2.0, "[00:00:01 - 00:00:02]", "gamma only"),
    ],
    "fts": [
        ("gooaye", "EP1", "1", "alpha nvidia opening"),
        ("gooaye", "EP1", "2", "alpha closing words"),
        ("gooaye", "EP2", "1", "beta rewritten nvidia"),
        ("gooaye", "EP2", "2", "beta tail"),
        ("gooaye", "EP3", "1", "gamma only"),
    ],
    "mentions": _PIN_MENTIONS,
    "mention_evidence": _PIN_MENTION_EVIDENCE,
    "matched": [
        ("gooaye", "EP1", "1", "alpha nvidia opening"),
        ("gooaye", "EP2", "1", "beta rewritten nvidia"),
    ],
}


def _assert_one_fts_row_per_segment(rows, episode_refs):
    for episode_ref in episode_refs:
        segment_keys = sorted(row[2:3] + row[6:7] for row in rows["segments"] if row[1] == episode_ref)
        fts_keys = sorted(row[2:4] for row in rows["fts"] if row[1] == episode_ref)
        assert fts_keys == segment_keys, episode_ref


def test_rebuild_cache_keeps_the_same_rows_across_rebuilds_and_a_changed_transcript(monkeypatch, tmp_path):
    from corpus_ingest_core.cache import rebuild_cache

    _write_pin_corpus(monkeypatch, tmp_path)
    db_path = tmp_path / "cache.sqlite3"

    rebuild_cache(podcast_id="gooaye", force=False, db_path=db_path)
    assert _read_cache_rows(db_path, tmp_path) == _PIN_ROWS_BEFORE_CHANGE
    rebuild_cache(podcast_id="gooaye", force=True, db_path=db_path)
    assert _read_cache_rows(db_path, tmp_path) == _PIN_ROWS_BEFORE_CHANGE

    _write_transcript(monkeypatch, tmp_path, episode_ref="EP2", title="Beta", segments=_PIN_CHANGED_EP2)
    rebuild_cache(podcast_id="gooaye", force=False, db_path=db_path)
    after_non_force = _read_cache_rows(db_path, tmp_path)
    rebuild_cache(podcast_id="gooaye", force=True, db_path=db_path)
    after_force = _read_cache_rows(db_path, tmp_path)

    assert after_non_force == _PIN_ROWS_AFTER_CHANGE
    assert after_force == _PIN_ROWS_AFTER_CHANGE
    _assert_one_fts_row_per_segment(after_force, ("EP1", "EP2", "EP3"))


def _seed_existing_cache_rows(db_path):
    """Rows as the cache code writes them, but in an order a long-lived cache can hold.

    FTS rowids interleave episodes, leave a gap, carry a stale duplicate for an
    on-disk episode and belong to an episode whose artifacts are gone (EP900).
    """

    from corpus_ingest_core.cache import initialize_cache

    initialize_cache(db_path)
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            """
            insert into episodes (podcast_id, episode_ref, title, transcript_status, segment_count,
                                  last_segment_end_seconds, updated_at)
            values ('gooaye', 'EP900', 'Gone', 'valid', 2, 8.0, '2026-01-01T00:00:00+00:00')
            """
        )
        connection.executemany(
            """
            insert into transcript_segments (podcast_id, episode_ref, segment_id, start, end, timestamp, text)
            values ('gooaye', 'EP900', ?, ?, ?, ?, ?)
            """,
            [
                ("1", 0.0, 4.0, "[00:00:00 - 00:00:04]", "gone nvidia legacy"),
                ("2", 4.0, 8.0, "[00:00:04 - 00:00:08]", "gone second"),
            ],
        )
        connection.executemany(
            "insert into transcript_segments_fts (podcast_id, episode_ref, segment_id, text) values (?, ?, ?, ?)",
            [
                ("gooaye", "EP1", "1", "stale alpha nvidia"),
                ("gooaye", "EP900", "1", "gone nvidia legacy"),
                ("gooaye", "EP3", "1", "gamma only"),
                ("gooaye", "EP1", "2", "removed below"),
                ("gooaye", "EP2", "1", "stale beta nvidia"),
                ("gooaye", "EP900", "2", "gone second"),
                ("gooaye", "EP2", "1", "stale beta nvidia"),
                ("gooaye", "EP1", "2", "alpha closing words"),
            ],
        )
        connection.execute("delete from transcript_segments_fts where rowid = 4")


_PIN_GONE_EPISODE_ROW = (
    "gooaye",
    "EP900",
    "Gone",
    None,
    None,
    None,
    None,
    None,
    None,
    None,
    None,
    None,
    None,
    None,
    None,
    "valid",
    2,
    8.0,
)
_PIN_ROWS_WITH_EXISTING_CACHE = {
    "episodes": [*_PIN_ROWS_AFTER_CHANGE["episodes"], _PIN_GONE_EPISODE_ROW],
    "segments": [
        *_PIN_ROWS_AFTER_CHANGE["segments"],
        ("gooaye", "EP900", "1", 0.0, 4.0, "[00:00:00 - 00:00:04]", "gone nvidia legacy"),
        ("gooaye", "EP900", "2", 4.0, 8.0, "[00:00:04 - 00:00:08]", "gone second"),
    ],
    "fts": [
        *_PIN_ROWS_AFTER_CHANGE["fts"],
        ("gooaye", "EP900", "1", "gone nvidia legacy"),
        ("gooaye", "EP900", "2", "gone second"),
    ],
    "mentions": _PIN_MENTIONS,
    "mention_evidence": _PIN_MENTION_EVIDENCE,
    "matched": [
        *_PIN_ROWS_AFTER_CHANGE["matched"],
        ("gooaye", "EP900", "1", "gone nvidia legacy"),
    ],
}


def test_rebuild_cache_over_existing_fts_rows_keeps_the_same_rows(monkeypatch, tmp_path):
    from corpus_ingest_core.cache import rebuild_cache

    _write_pin_corpus(monkeypatch, tmp_path)
    _write_transcript(monkeypatch, tmp_path, episode_ref="EP2", title="Beta", segments=_PIN_CHANGED_EP2)
    for force in (False, True):
        db_path = tmp_path / f"existing-{force}.sqlite3"
        _seed_existing_cache_rows(db_path)

        rebuild_cache(podcast_id="gooaye", force=force, db_path=db_path)
        first = _read_cache_rows(db_path, tmp_path)
        rebuild_cache(podcast_id="gooaye", force=force, db_path=db_path)
        second = _read_cache_rows(db_path, tmp_path)

        assert first == _PIN_ROWS_WITH_EXISTING_CACHE, force
        assert second == _PIN_ROWS_WITH_EXISTING_CACHE, force
        _assert_one_fts_row_per_segment(second, ("EP1", "EP2", "EP3", "EP900"))


_UNBOUNDED_FTS_STATEMENT = re.compile(
    r"\b(select|delete)\b.*\btranscript_segments_fts\b(?!_)", re.IGNORECASE | re.DOTALL
)
_ROWID_BOUND = re.compile(r"\bwhere\b.*\browid\s*(between|>|>=|=|<|<=)", re.IGNORECASE | re.DOTALL)


def _trace_cache_statements(monkeypatch):
    statements: list[str] = []
    real_connect = sqlite3.connect

    def traced_connect(*args, **kwargs):
        connection = real_connect(*args, **kwargs)
        connection.set_trace_callback(statements.append)
        return connection

    monkeypatch.setattr(sqlite3, "connect", traced_connect)
    return statements


def _full_fts_scans(statements):
    # Statements an FTS5 module runs on its own shadow tables are traced with a
    # leading "--"; only the cache code's own statements matter here.
    return [
        statement
        for statement in statements
        if not statement.lstrip().startswith("--")
        and _UNBOUNDED_FTS_STATEMENT.search(statement)
        and not _ROWID_BOUND.search(statement)
    ]


def test_rebuild_cache_scans_the_fts_table_at_most_once_however_many_episodes(monkeypatch, tmp_path):
    from corpus_ingest_core import cache

    _write_pin_corpus(monkeypatch, tmp_path)
    db_path = tmp_path / "cache.sqlite3"
    cache.rebuild_cache(podcast_id="gooaye", force=False, db_path=db_path)
    real_connect = sqlite3.connect

    for force in (False, True):
        statements = _trace_cache_statements(monkeypatch)
        cache.rebuild_cache(podcast_id="gooaye", force=force, db_path=db_path)
        monkeypatch.setattr(sqlite3, "connect", real_connect)

        assert any("transcript_segments_fts" in statement for statement in statements)
        assert len(_full_fts_scans(statements)) <= 1, (force, _full_fts_scans(statements))


@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize(
    "other_writer_segment_count",
    [
        pytest.param(2, id="rows-all-below-the-highest-seen-rowid"),
        pytest.param(3, id="rows-straddling-the-highest-seen-rowid"),
    ],
)
def test_rebuild_cache_keeps_one_fts_row_per_segment_when_another_writer_indexes_between_episodes(
    monkeypatch, tmp_path, force, other_writer_segment_count
):
    from corpus_ingest_core import cache

    db_path = tmp_path / "cache.sqlite3"
    three = [{"id": i, "start": float(i), "end": float(i) + 1, "text": f"alpha {i}"} for i in (1, 2, 3)]
    _write_transcript(monkeypatch, tmp_path, episode_ref="EP1", title="Alpha", segments=three)
    cache.index_episode("gooaye", "EP1", db_path=db_path)  # FTS rowids 1-3
    # The rebuild shrinks EP1 to rowid 1, so the other writer's EP2 rows start at
    # rowid 2: below the highest rowid the rebuild has seen (3), or across it.
    _write_transcript(monkeypatch, tmp_path, episode_ref="EP1", title="Alpha", segments=three[:1])
    ep2_segments = _PIN_TRANSCRIPTS["EP2"][1][:other_writer_segment_count]
    _write_transcript(monkeypatch, tmp_path, episode_ref="EP2", title="Beta", segments=ep2_segments)
    real = cache._index_episode

    def with_other_writer(podcast_id, episode_ref, **kwargs):
        if episode_ref == "EP2" and kwargs["fts_rows"] is not None:
            real("gooaye", "EP2", force=False, db_path=db_path, fts_rows=None)  # commits before the rebuild's EP2
        return real(podcast_id, episode_ref, **kwargs)

    monkeypatch.setattr(cache, "_index_episode", with_other_writer)
    cache.rebuild_cache(podcast_id="gooaye", force=force, db_path=db_path)

    with sqlite3.connect(db_path) as connection:
        rows = connection.execute(
            "select segment_id from transcript_segments_fts where episode_ref = 'EP2' order by segment_id"
        ).fetchall()
    assert rows == [(str(segment["id"]),) for segment in ep2_segments]


@pytest.mark.parametrize("force", [False, True])
def test_rebuild_cache_runs_the_full_delete_when_another_writer_moves_a_located_fts_row(monkeypatch, tmp_path, force):
    from corpus_ingest_core import cache

    _write_pin_corpus(monkeypatch, tmp_path)
    db_path = tmp_path / "cache.sqlite3"
    cache.rebuild_cache(podcast_id="gooaye", force=False, db_path=db_path)  # EP1 rowids 1-2, EP2 3-5, EP3 6
    real = cache._index_episode

    def with_other_writer(podcast_id, episode_ref, **kwargs):
        if episode_ref == "EP2":
            # The rebuild has moved EP1 above rowid 6; the other writer moves EP2's
            # first row into the gap, below every rowid the rebuild will read again.
            with sqlite3.connect(db_path) as connection:
                assert connection.execute(
                    "select rowid, episode_ref, segment_id from transcript_segments_fts where rowid in (1, 3)"
                ).fetchall() == [(3, "EP2", "1")]
                connection.execute("delete from transcript_segments_fts where rowid = 3")
                connection.execute(
                    """
                    insert into transcript_segments_fts (rowid, podcast_id, episode_ref, segment_id, text)
                    values (1, 'gooaye', 'EP2', '1', 'beta nvidia intro')
                    """
                )
        return real(podcast_id, episode_ref, **kwargs)

    monkeypatch.setattr(cache, "_index_episode", with_other_writer)
    cache.rebuild_cache(podcast_id="gooaye", force=force, db_path=db_path)

    assert _read_cache_rows(db_path, tmp_path) == _PIN_ROWS_BEFORE_CHANGE


def test_rebuild_cache_rolls_back_an_episode_whose_write_fails_and_the_next_rebuild_restores_it(monkeypatch, tmp_path):
    from corpus_ingest_core import cache

    _write_pin_corpus(monkeypatch, tmp_path)
    db_path = tmp_path / "cache.sqlite3"
    cache.rebuild_cache(podcast_id="gooaye", force=False, db_path=db_path)
    with sqlite3.connect(db_path) as connection:
        ep1_updated_at = connection.execute("select updated_at from episodes where episode_ref = 'EP1'").fetchone()
    _write_transcript(monkeypatch, tmp_path, episode_ref="EP2", title="Beta", segments=_PIN_CHANGED_EP2)
    real_replace_mentions = cache._replace_mentions

    def failing_for_ep1(connection, podcast_id, episode_ref, *args):
        if episode_ref == "EP1":
            raise sqlite3.OperationalError("simulated write failure")
        return real_replace_mentions(connection, podcast_id, episode_ref, *args)

    monkeypatch.setattr(cache, "_replace_mentions", failing_for_ep1)
    result = cache.rebuild_cache(podcast_id="gooaye", force=True, db_path=db_path)

    # EP1 keeps every row it had, its mentions included; EP2 and EP3 are rebuilt.
    assert result.skipped_episode_count == 1
    assert any("gooaye/EP1" in problem for problem in result.problems)
    assert _read_cache_rows(db_path, tmp_path) == _PIN_ROWS_AFTER_CHANGE
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("select updated_at from episodes where episode_ref = 'EP1'").fetchone() == (
            ep1_updated_at
        )

    monkeypatch.setattr(cache, "_replace_mentions", real_replace_mentions)
    result = cache.rebuild_cache(podcast_id="gooaye", force=True, db_path=db_path)

    assert result.skipped_episode_count == 0
    restored = _read_cache_rows(db_path, tmp_path)
    assert restored == _PIN_ROWS_AFTER_CHANGE
    _assert_one_fts_row_per_segment(restored, ("EP1", "EP2", "EP3"))


@pytest.mark.parametrize("force", [False, True])
def test_rebuild_cache_runs_the_full_delete_when_locating_the_fts_rows_fails(monkeypatch, tmp_path, force):
    from corpus_ingest_core import cache

    _write_pin_corpus(monkeypatch, tmp_path)
    db_path = tmp_path / "cache.sqlite3"
    cache.rebuild_cache(podcast_id="gooaye", force=False, db_path=db_path)
    _write_transcript(monkeypatch, tmp_path, episode_ref="EP2", title="Beta", segments=_PIN_CHANGED_EP2)
    real_delete_episode = cache._FtsRowLocator.delete_episode

    def failing_for_ep2(self, connection, podcast_id, episode_ref, *args):
        if episode_ref == "EP2":
            raise sqlite3.OperationalError("simulated locator failure")
        return real_delete_episode(self, connection, podcast_id, episode_ref, *args)

    monkeypatch.setattr(cache._FtsRowLocator, "delete_episode", failing_for_ep2)
    cache.rebuild_cache(podcast_id="gooaye", force=force, db_path=db_path)

    assert _read_cache_rows(db_path, tmp_path) == _PIN_ROWS_AFTER_CHANGE


def test_rebuild_cache_cli_parses_options(monkeypatch, capsys, tmp_path):
    from scripts import rebuild_cache

    from corpus_ingest_core.models import CacheRebuildResult

    captured = {}

    def fake_rebuild_cache(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return CacheRebuildResult(
            db_path=str(tmp_path / "cache.sqlite3"),
            indexed_episode_count=1,
            skipped_episode_count=0,
            problems=[],
            warnings=[],
        )

    monkeypatch.setattr(rebuild_cache, "rebuild_cache", fake_rebuild_cache)
    monkeypatch.setattr(
        sys,
        "argv",
        ["rebuild_cache.py", "--podcast", "gooaye", "--force"],
    )

    rebuild_cache.main()

    payload = json.loads(capsys.readouterr().out)
    assert payload["indexed_episode_count"] == 1
    assert captured["args"] == ()
    assert captured["kwargs"] == {"podcast_id": "gooaye", "force": True}
