from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from .config import load_podcast_profile
from .errors import SummaryFailedError, TranscriptMissingError, TranscriptParseError
from .models import SummaryAsset
from .path_rename_retry import replace_with_retry
from .storage import TranscriptAssetPaths, summary_asset_path
from .summary_profiles import SummaryProfile, resolve_summary_profile
from .validator import validate_transcript

SUMMARY_MODE = "extractive-template"


def summarize_episode(
    podcast_id: str,
    episode_ref: str,
    *,
    force: bool = False,
    max_quotes: int = 10,
    window_seconds: int = 300,
    allow_partial: bool = False,
) -> SummaryAsset:
    """從既有逐字稿產生 deterministic Markdown 摘要。"""

    if max_quotes < 0:
        raise ValueError("max_quotes must not be negative.")
    if window_seconds < 1:
        raise ValueError("window_seconds must be greater than 0.")

    profile = load_podcast_profile(podcast_id)
    validation = validate_transcript(podcast_id, episode_ref)
    if validation.status == "missing":
        raise TranscriptMissingError(f"Transcript JSON not found: {podcast_id}/{episode_ref}")
    if validation.status == "incomplete_outputs":
        raise TranscriptMissingError(f"Transcript output is incomplete: {'; '.join(validation.problems)}")
    if validation.status == "corrupt":
        raise TranscriptParseError(f"Malformed transcript JSON: {'; '.join(validation.problems)}")
    if validation.status == "partial" and not allow_partial:
        raise TranscriptParseError("transcript validation status is partial; pass --allow-partial to proceed.")

    # Built from the selection validate_transcript made: never a second, independent resolution.
    if "json" not in validation.paths:
        raise TranscriptMissingError(f"Transcript JSON not found: {podcast_id}/{episode_ref}")
    transcript_paths = TranscriptAssetPaths(
        text_path=Path(validation.paths["text"]),
        srt_path=Path(validation.paths["srt"]),
        json_path=Path(validation.paths["json"]),
    )
    if not transcript_paths.json_path.exists():
        raise TranscriptMissingError(f"Transcript JSON not found: {transcript_paths.json_path}")
    if not transcript_paths.text_path.exists():
        raise TranscriptMissingError(f"Transcript TXT not found: {transcript_paths.text_path}")

    payload = _load_transcript_payload(transcript_paths.json_path)
    title = _required_text(payload, "title")
    payload_podcast_id = _required_text(payload, "podcast_id")
    payload_episode_ref = _required_text(payload, "episode_ref")
    if payload_podcast_id != podcast_id or payload_episode_ref != episode_ref:
        raise TranscriptParseError("The transcript JSON's podcast_id or episode_ref does not match the request.")

    segment_count = _required_int(payload, "segment_count")
    segments = _normalize_segments(payload.get("segments"))
    summary_path = summary_asset_path(podcast_id, episode_ref, title)
    if summary_path.exists() and not force:
        return _summary_asset(
            podcast_id=podcast_id,
            episode_ref=episode_ref,
            title=title,
            summary_path=summary_path,
            transcript_json_path=transcript_paths.json_path,
            transcript_text_path=transcript_paths.text_path,
            segment_count=segment_count,
            generated=False,
            already_exists=True,
        )

    try:
        transcript_text = transcript_paths.text_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise TranscriptMissingError(f"Could not read the transcript TXT: {exc}") from exc

    markdown = _render_markdown(
        summary_profile=resolve_summary_profile(profile.summary_profile),
        display_name=profile.display_name,
        podcast_id=podcast_id,
        episode_ref=episode_ref,
        title=title,
        segment_count=segment_count,
        transcript_text=transcript_text,
        segments=segments,
        max_quotes=max_quotes,
        window_seconds=window_seconds,
        validation_status=validation.status,
        validation_warnings=validation.warnings,
    )
    _write_summary(summary_path, markdown)

    return _summary_asset(
        podcast_id=podcast_id,
        episode_ref=episode_ref,
        title=title,
        summary_path=summary_path,
        transcript_json_path=transcript_paths.json_path,
        transcript_text_path=transcript_paths.text_path,
        segment_count=segment_count,
        generated=True,
        already_exists=False,
    )


def _summary_asset(
    *,
    podcast_id: str,
    episode_ref: str,
    title: str,
    summary_path: Path,
    transcript_json_path: Path,
    transcript_text_path: Path,
    segment_count: int,
    generated: bool,
    already_exists: bool,
) -> SummaryAsset:
    return SummaryAsset(
        podcast_id=podcast_id,
        episode_ref=episode_ref,
        title=title,
        summary_path=summary_path,
        transcript_json_path=transcript_json_path,
        transcript_text_path=transcript_text_path,
        segment_count=segment_count,
        summary_mode=SUMMARY_MODE,
        generated=generated,
        already_exists=already_exists,
    )


def _load_transcript_payload(json_path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(json_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise TranscriptParseError(f"Malformed transcript JSON: {json_path}") from exc
    except OSError as exc:
        raise TranscriptMissingError(f"Could not read the transcript JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise TranscriptParseError("The transcript JSON must be an object.")
    return payload


def _required_text(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise TranscriptParseError(f"Transcript JSON is missing a valid field: {key}")
    return value


def _required_int(payload: dict[str, Any], key: str) -> int:
    value = payload.get(key)
    if not isinstance(value, int):
        raise TranscriptParseError(f"Transcript JSON is missing a valid field: {key}")
    return value


def _normalize_segments(raw_segments: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_segments, list):
        raise TranscriptParseError("The transcript JSON's segments must be a list.")

    segments: list[dict[str, Any]] = []
    for index, segment in enumerate(raw_segments, start=1):
        if not isinstance(segment, dict):
            raise TranscriptParseError("Every segment in the transcript JSON must be an object.")
        try:
            start = float(segment["start"])
            end = float(segment["end"])
            raw_text = segment["text"]
            text = ("" if raw_text is None else str(raw_text)).strip()
        except (KeyError, TypeError, ValueError) as exc:
            raise TranscriptParseError("A transcript segment is missing start, end, or text.") from exc
        segments.append(
            {
                "id": segment.get("id", index),
                "start": start,
                "end": end,
                "text": text,
            }
        )
    return segments


def _render_markdown(
    *,
    summary_profile: SummaryProfile,
    display_name: str,
    podcast_id: str,
    episode_ref: str,
    title: str,
    segment_count: int,
    transcript_text: str,
    segments: list[dict[str, Any]],
    max_quotes: int,
    window_seconds: int,
    validation_status: str,
    validation_warnings: list[str],
) -> str:
    non_empty_segments = [segment for segment in segments if segment["text"]]
    lines = [
        f"# {display_name} - {episode_ref} Summary",
        "",
        "## Metadata",
        "",
        f"- Podcast: {display_name}",
        f"- Podcast ID: {podcast_id}",
        f"- Episode: {episode_ref}",
        f"- Title: {title}",
        f"- Transcript segments: {segment_count}",
        f"- Summary mode: {SUMMARY_MODE}",
        f"- Validation status: {validation_status}",
        "",
        "## Summary Status",
        "",
        "This summary was produced by the deterministic extractive-template summarizer.",
        "It calls no external LLM, so it adds no subjective inference that cannot be traced back to the transcript.",
        "",
        "## Episode Overview",
        "",
        f"- Total transcript segments: {segment_count}",
        f"- Estimated audio length: {_estimated_duration(segments)}",
        f"- Available text length: {len(transcript_text)} characters",
        "",
        "## Timeline Summary",
        "",
    ]
    if validation_warnings:
        lines.extend(["### Validation warnings", ""])
        lines.extend(f"- {warning}" for warning in validation_warnings)
        lines.append("")

    if not non_empty_segments:
        lines.extend(["This transcript has no speech segments to summarize.", ""])
    else:
        lines.extend(_timeline_lines(non_empty_segments, window_seconds))

    lines.extend(["## Quotable Segments", ""])
    if not non_empty_segments or max_quotes == 0:
        lines.extend(["No quotable segments.", ""])
    else:
        for index, segment in enumerate(non_empty_segments[:max_quotes], start=1):
            lines.append(
                f"{index}. `[{_format_clock(segment['start'])} - {_format_clock(segment['end'])}]` {segment['text']}"
            )
        lines.append("")

    lines.extend(
        [
            "## LLM Deep Summary Prompt",
            "",
            *summary_profile.extractive_prompt_lines,
            "",
        ]
    )
    return "\n".join(lines)


def _timeline_lines(segments: list[dict[str, Any]], window_seconds: int) -> list[str]:
    grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for segment in segments:
        window_start = int(segment["start"] // window_seconds) * window_seconds
        grouped[window_start].append(segment)

    lines: list[str] = []
    for window_start in sorted(grouped):
        window_end = window_start + window_seconds
        lines.extend(
            [
                f"### {_format_clock(window_start)} - {_format_clock(window_end)}",
                "",
            ]
        )
        for segment in grouped[window_start][:3]:
            lines.extend(["- Representative segment:", f"  > {segment['text']}", ""])
    return lines


def _estimated_duration(segments: list[dict[str, Any]]) -> str:
    if not segments:
        return "00:00:00"
    return _format_clock(max(segment["end"] for segment in segments))


def _format_clock(seconds: float) -> str:
    whole_seconds = max(0, int(seconds))
    hours, remainder = divmod(whole_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def _write_summary(summary_path: Path, markdown: str) -> None:
    part_path = summary_path.with_name(f"{summary_path.name}.part")
    try:
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        part_path.unlink(missing_ok=True)
        part_path.write_text(markdown, encoding="utf-8")
        replace_with_retry(part_path, summary_path)
    except OSError as exc:
        try:
            part_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise SummaryFailedError(f"Failed to write the summary: {exc}") from exc
