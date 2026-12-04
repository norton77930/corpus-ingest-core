import pytest

from corpus_ingest_core import (
    entity_extractor,
    episode_intelligence,
    semantic_summarizer,
    summarizer,
    validator,
)
from corpus_ingest_core.errors import TranscriptParseError

_RAW_SEGMENTS = [
    {"id": 1, "start": 0.0, "end": 1.0, "text": "hello"},
    {"id": 2, "start": 1.0, "end": 2.0, "text": None},
]


def _normalize(module, raw_segments):
    if module is validator:
        return validator._normalize_segments(raw_segments, [])
    return module._normalize_segments(raw_segments)


@pytest.mark.parametrize(
    "module",
    [validator, summarizer, semantic_summarizer, entity_extractor, episode_intelligence],
    ids=lambda module: module.__name__.rsplit(".", 1)[-1],
)
def test_null_segment_text_is_read_as_empty_text_not_the_word_none(module):
    segments = _normalize(module, [dict(segment) for segment in _RAW_SEGMENTS])

    assert [segment["text"] for segment in segments] == ["hello", ""]
    assert "None" not in repr(segments)


def test_summarizer_still_rejects_a_segment_without_a_text_key():
    with pytest.raises(TranscriptParseError):
        summarizer._normalize_segments([{"id": 1, "start": 0.0, "end": 1.0}])
