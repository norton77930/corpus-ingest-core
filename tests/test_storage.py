from __future__ import annotations

import pytest


@pytest.mark.parametrize(
    ("name", "known_refs", "expected"),
    [
        ("dQw4w9WgXc___My_Title.json", {"dQw4w9WgXc_"}, "dQw4w9WgXc_"),
        ("dQw4w9WgXc___My_Title.json", set(), "dQw4w9WgXc"),
        ("ab__cdefghi__Title.json", {"ab__cdefghi"}, "ab__cdefghi"),
        ("EP1__Alpha.json", {"EP1"}, "EP1"),
        ("EP1.episode-seed.json", {"EP1"}, None),
    ],
)
def test_episode_ref_from_artifact_name_prefers_longest_known_ref(name, known_refs, expected):
    from corpus_ingest_core.storage import episode_ref_from_artifact_name

    assert episode_ref_from_artifact_name(name, known_refs) == expected
