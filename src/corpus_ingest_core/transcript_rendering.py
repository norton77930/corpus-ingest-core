"""How transcript segments become the TXT and SRT files.

The transcriber writes the files with these functions and the validator renders
the same segments with them to tell whether a TXT or SRT still matches its JSON.
This module imports nothing from the package, so both can use it without a cycle
(the transcriber imports the validator).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any


def render_transcript_text(segments: Sequence[Mapping[str, Any]]) -> str:
    return "".join(f"{segment['text']}\n" for segment in segments)


def render_transcript_srt(segments: Sequence[Mapping[str, Any]]) -> str:
    blocks = []
    for index, segment in enumerate(segments, start=1):
        blocks.append(
            "\n".join(
                [
                    str(index),
                    f"{format_srt_timestamp(segment['start'])} --> {format_srt_timestamp(segment['end'])}",
                    segment["text"],
                ]
            )
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def format_srt_timestamp(seconds: float) -> str:
    milliseconds_total = int(round(seconds * 1000))
    hours, remainder = divmod(milliseconds_total, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, milliseconds = divmod(remainder, 1_000)
    return f"{hours:02d}:{minutes:02d}:{whole_seconds:02d},{milliseconds:03d}"
