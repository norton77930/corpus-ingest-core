from __future__ import annotations

import json
import sys

import pytest


def _use_tmp_transcripts_dir(monkeypatch, tmp_path):
    from corpus_ingest_core import storage

    transcript_dir = tmp_path / "transcripts"
    monkeypatch.setattr(storage, "TRANSCRIPTS_DIR", transcript_dir)
    return transcript_dir


def _write_transcript(
    monkeypatch,
    tmp_path,
    *,
    podcast_id="gooaye",
    episode_ref="EP672",
    title="EP672 title",
    segments=None,
    segment_count=None,
    completed=True,
    include_legacy_metadata=False,
):
    from corpus_ingest_core.storage import transcript_asset_paths

    _use_tmp_transcripts_dir(monkeypatch, tmp_path)
    if segments is None:
        segments = [
            {"id": 1, "start": 0.0, "end": 1.25, "text": "第一段"},
            {"id": 2, "start": 65.123, "end": 66.5, "text": "第二段"},
        ]
    if segment_count is None:
        segment_count = len(segments)

    paths = transcript_asset_paths(podcast_id, episode_ref, title)
    paths.text_path.parent.mkdir(parents=True, exist_ok=True)
    paths.text_path.write_text("".join(f"{segment['text']}\n" for segment in segments), encoding="utf-8")
    paths.srt_path.write_text(
        "1\n00:00:00,000 --> 00:00:01,250\n第一段\n" if segments else "",
        encoding="utf-8",
    )
    payload = {
        "podcast_id": podcast_id,
        "episode_ref": episode_ref,
        "title": title,
        "model": "tiny",
        "language": "zh",
        "device": "cpu",
        "compute_type": "int8",
        "vad_filter": False,
        "text_path": str(paths.text_path),
        "srt_path": str(paths.srt_path),
        "json_path": str(paths.json_path),
        "segment_count": segment_count,
        "segments": segments,
    }
    if not include_legacy_metadata:
        payload.update(
            {
                "generated_at": "2026-06-21T00:00:00Z",
                "source_audio_path": "data/audio/gooaye/EP672.mp3",
                "source_audio_size_bytes": 1234,
                "last_segment_end_seconds": segments[-1]["end"] if segments else None,
                "completed": completed,
            }
        )
    paths.json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return paths


def test_validate_transcript_returns_valid_for_complete_outputs(monkeypatch, tmp_path):
    from corpus_ingest_core.validator import validate_transcript

    paths = _write_transcript(monkeypatch, tmp_path)

    result = validate_transcript("gooaye", "EP672")

    assert result.valid is True
    assert result.status == "valid"
    assert result.segment_count == 2
    assert result.last_segment_end_seconds == 66.5
    assert result.transcript_text_length > 0
    assert result.problems == []
    assert result.paths["json"] == str(paths.json_path)


def test_validate_transcript_missing_when_json_absent(monkeypatch, tmp_path):
    from corpus_ingest_core.validator import validate_transcript

    _use_tmp_transcripts_dir(monkeypatch, tmp_path)

    result = validate_transcript("gooaye", "EP999")

    assert result.valid is False
    assert result.status == "missing"
    assert result.segment_count == 0
    assert result.problems


def test_validate_transcript_incomplete_when_txt_missing(monkeypatch, tmp_path):
    from corpus_ingest_core.validator import validate_transcript

    paths = _write_transcript(monkeypatch, tmp_path)
    paths.text_path.unlink()

    result = validate_transcript("gooaye", "EP672")

    assert result.valid is False
    assert result.status == "incomplete_outputs"
    assert any("TXT" in problem for problem in result.problems)


def test_validate_transcript_incomplete_when_srt_missing(monkeypatch, tmp_path):
    from corpus_ingest_core.validator import validate_transcript

    paths = _write_transcript(monkeypatch, tmp_path)
    paths.srt_path.unlink()

    result = validate_transcript("gooaye", "EP672")

    assert result.valid is False
    assert result.status == "incomplete_outputs"
    assert any("SRT" in problem for problem in result.problems)


def test_validate_transcript_corrupt_when_json_invalid(monkeypatch, tmp_path):
    from corpus_ingest_core.storage import transcript_asset_paths
    from corpus_ingest_core.validator import validate_transcript

    _use_tmp_transcripts_dir(monkeypatch, tmp_path)
    paths = transcript_asset_paths("gooaye", "EP672", "EP672 title")
    paths.text_path.parent.mkdir(parents=True, exist_ok=True)
    paths.text_path.write_text("文字", encoding="utf-8")
    paths.srt_path.write_text("字幕", encoding="utf-8")
    paths.json_path.write_text("{not-json", encoding="utf-8")

    result = validate_transcript("gooaye", "EP672")

    assert result.valid is False
    assert result.status == "corrupt"
    assert any("JSON" in problem for problem in result.problems)


@pytest.mark.parametrize("label", ["TXT", "SRT"])
def test_validate_transcript_reports_non_utf8_output_instead_of_raising(monkeypatch, tmp_path, label):
    from corpus_ingest_core.validator import validate_transcript

    paths = _write_transcript(monkeypatch, tmp_path)
    broken = paths.text_path if label == "TXT" else paths.srt_path
    broken.write_bytes(b"\xff\xfe\x80 not utf-8")

    result = validate_transcript("gooaye", "EP672")

    assert result.valid is False
    assert any(f"{label} is not valid UTF-8: {broken.name}" in warning for warning in result.warnings)


def test_validate_transcript_reports_integer_timestamp_that_overflows_float(monkeypatch, tmp_path):
    from corpus_ingest_core.validator import validate_transcript

    _write_transcript(
        monkeypatch,
        tmp_path,
        segments=[{"id": 1, "start": 0.0, "end": 10**400, "text": "too long"}],
    )

    result = validate_transcript("gooaye", "EP672")

    assert result.valid is False
    assert result.status == "corrupt"
    assert any("segment 1" in problem for problem in result.problems)


def test_validate_transcript_empty_when_segments_empty(monkeypatch, tmp_path):
    from corpus_ingest_core.validator import validate_transcript

    _write_transcript(
        monkeypatch,
        tmp_path,
        episode_ref="smoke-test",
        title="smoke-test",
        segments=[],
        segment_count=0,
    )

    result = validate_transcript("gooaye", "smoke-test")

    assert result.valid is True
    assert result.status == "empty"
    assert result.segment_count == 0
    assert result.last_segment_end_seconds is None


def test_validate_transcript_warns_when_part_file_exists(monkeypatch, tmp_path):
    from corpus_ingest_core.validator import validate_transcript

    paths = _write_transcript(monkeypatch, tmp_path)
    paths.json_path.with_name(f"{paths.json_path.name}.part").write_text("partial", encoding="utf-8")

    result = validate_transcript("gooaye", "EP672")

    assert result.valid is True
    assert result.status == "valid"
    assert any(".part" in warning for warning in result.warnings)


def test_validate_transcript_partial_when_segment_count_mismatch(monkeypatch, tmp_path):
    from corpus_ingest_core.validator import validate_transcript

    _write_transcript(monkeypatch, tmp_path, segment_count=99)

    result = validate_transcript("gooaye", "EP672")

    assert result.valid is False
    assert result.status == "partial"
    assert any("segment_count" in problem for problem in result.problems)


def test_validate_transcript_legacy_metadata_warns_but_stays_valid(monkeypatch, tmp_path):
    from corpus_ingest_core.validator import validate_transcript

    _write_transcript(monkeypatch, tmp_path, include_legacy_metadata=True)

    result = validate_transcript("gooaye", "EP672")

    assert result.valid is True
    assert result.status == "valid"
    assert any("legacy" in warning for warning in result.warnings)


def _write_with_transcriber(monkeypatch, tmp_path):
    """Write a transcript through the transcriber's own writer, empty-text segment included."""

    import corpus_ingest_core.transcriber as transcriber
    from corpus_ingest_core.models import AudioAsset
    from corpus_ingest_core.storage import transcript_asset_paths

    _use_tmp_transcripts_dir(monkeypatch, tmp_path)
    audio_path = tmp_path / "audio.mp3"
    audio_path.write_bytes(b"audio")
    audio_asset = AudioAsset(
        podcast_id="gooaye",
        episode_ref="EP672",
        title="EP672 title",
        source_url="https://example.com/audio.mp3",
        local_path=audio_path,
        size_bytes=5,
        downloaded=False,
        already_exists=True,
    )
    paths = transcript_asset_paths("gooaye", "EP672", "EP672 title")
    transcriber._write_transcript_outputs(
        paths=paths,
        audio_asset=audio_asset,
        model_name="tiny",
        language="zh",
        device="cpu",
        compute_type="int8",
        vad_filter=False,
        segments=[
            {"id": 1, "start": 0.0, "end": 1.25, "text": "第一段"},
            {"id": 2, "start": 2.0, "end": 3.0, "text": ""},
            {"id": 3, "start": 65.123, "end": 66.5, "text": "第二段"},
        ],
        completed=True,
    )
    return paths


def _without_warnings(result) -> dict:
    fields = dict(vars(result))
    fields.pop("warnings")
    return fields


def test_validate_transcript_written_by_the_transcriber_has_no_mismatch_warning(monkeypatch, tmp_path):
    from corpus_ingest_core.validator import validate_transcript

    _write_with_transcriber(monkeypatch, tmp_path)

    result = validate_transcript("gooaye", "EP672")

    assert result.status == "valid"
    assert result.segment_count == 3
    assert result.warnings == []


def test_validate_transcript_warns_when_txt_does_not_match_json(monkeypatch, tmp_path):
    from corpus_ingest_core.validator import validate_transcript

    paths = _write_with_transcriber(monkeypatch, tmp_path)
    baseline = validate_transcript("gooaye", "EP672")
    paths.text_path.write_text("第三段\n\n第二段\n", encoding="utf-8")

    result = validate_transcript("gooaye", "EP672")

    assert result.warnings == [
        *baseline.warnings,
        f"transcript TXT does not match the JSON segments: {paths.text_path.name}",
    ]
    assert _without_warnings(result) == _without_warnings(baseline)


def test_validate_transcript_warns_when_srt_does_not_match_json(monkeypatch, tmp_path):
    from corpus_ingest_core.validator import validate_transcript

    paths = _write_with_transcriber(monkeypatch, tmp_path)
    baseline = validate_transcript("gooaye", "EP672")
    srt = paths.srt_path.read_text(encoding="utf-8")
    paths.srt_path.write_text(srt.replace("00:00:01,250", "00:00:01,260"), encoding="utf-8")

    result = validate_transcript("gooaye", "EP672")

    assert result.warnings == [
        *baseline.warnings,
        f"transcript SRT does not match the JSON segments: {paths.srt_path.name}",
    ]
    assert _without_warnings(result) == _without_warnings(baseline)


def test_validate_transcript_mismatch_warning_keeps_partial_status(monkeypatch, tmp_path):
    from corpus_ingest_core.validator import validate_transcript

    paths = _write_transcript(monkeypatch, tmp_path, segment_count=99)
    paths.srt_path.write_text(
        "1\n00:00:00,000 --> 00:00:01,250\n第一段\n\n2\n00:01:05,123 --> 00:01:06,500\n第二段\n", encoding="utf-8"
    )
    baseline = validate_transcript("gooaye", "EP672")
    paths.text_path.write_text("第三段\n第二段\n", encoding="utf-8")

    result = validate_transcript("gooaye", "EP672")

    assert baseline.status == "partial"
    assert result.warnings == [
        *baseline.warnings,
        f"transcript TXT does not match the JSON segments: {paths.text_path.name}",
    ]
    assert _without_warnings(result) == _without_warnings(baseline)


@pytest.mark.parametrize(
    ("segment_index", "bad_end"),
    [(1, float("nan")), (2, float("inf")), (2, 1e306)],
    ids=["nan-middle-end", "inf-last-end", "finite-but-overflows-in-milliseconds"],
)
def test_validate_transcript_does_not_raise_on_a_timestamp_the_srt_cannot_render(
    monkeypatch, tmp_path, segment_index, bad_end
):
    from corpus_ingest_core.validator import validate_transcript

    paths = _write_with_transcriber(monkeypatch, tmp_path)
    payload = json.loads(paths.json_path.read_text(encoding="utf-8"))
    payload["segments"][segment_index]["end"] = bad_end
    paths.json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    result = validate_transcript("gooaye", "EP672")

    assert result.status == "valid"
    assert result.problems == []
    assert result.segment_count == 3
    assert not any("does not match" in warning for warning in result.warnings)


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_validate_transcript_ignores_line_ending_differences(monkeypatch, tmp_path, newline):
    from corpus_ingest_core.validator import validate_transcript

    paths = _write_with_transcriber(monkeypatch, tmp_path)
    for path in (paths.text_path, paths.srt_path):
        content = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
        path.write_bytes(content.replace("\n", newline).encode("utf-8"))

    result = validate_transcript("gooaye", "EP672")

    assert result.status == "valid"
    assert result.warnings == []


def test_validate_transcript_cli_outputs_json(monkeypatch, capsys):
    from scripts import validate_transcript

    from corpus_ingest_core.models import TranscriptValidationResult

    result = TranscriptValidationResult(
        podcast_id="gooaye",
        episode_ref="EP672",
        valid=True,
        status="valid",
        segment_count=2,
        last_segment_end_seconds=66.5,
        transcript_text_length=6,
        problems=[],
        warnings=[],
        paths={"json": "transcript.json"},
    )
    captured = {}

    def fake_validate(*args):
        captured["args"] = args
        return result

    monkeypatch.setattr(validate_transcript, "validate_transcript", fake_validate)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "validate_transcript.py",
            "--podcast",
            "gooaye",
            "--episode",
            "EP672",
        ],
    )

    validate_transcript.main()

    payload = json.loads(capsys.readouterr().out)
    assert payload["podcast_id"] == "gooaye"
    assert payload["status"] == "valid"
    assert captured["args"] == ("gooaye", "EP672")
