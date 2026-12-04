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


def _seed_dir(monkeypatch, tmp_path, podcast_id):
    from corpus_ingest_core import storage

    monkeypatch.setattr(storage, "CORPUS_DIR", tmp_path / "corpus")
    seed_dir = tmp_path / "corpus" / podcast_id / "episode-seeds"
    seed_dir.mkdir(parents=True)
    return seed_dir


def test_seeded_episode_refs_returns_exact_refs(monkeypatch, tmp_path):
    from corpus_ingest_core.storage import seeded_episode_refs

    seed_dir = _seed_dir(monkeypatch, tmp_path, "gooaye")
    for ref in ("EP1", "dQw4w9WgXc_", "ab__cdefghi"):
        (seed_dir / f"{ref}.episode-seed.json").write_text("{}", encoding="utf-8")
    (seed_dir / "notes.txt").write_text("not a seed", encoding="utf-8")

    assert seeded_episode_refs("gooaye") == frozenset({"EP1", "dQw4w9WgXc_", "ab__cdefghi"})


def test_seeded_episode_refs_ignores_dot_files_unsafe_names_and_directories(monkeypatch, tmp_path):
    from corpus_ingest_core.storage import seeded_episode_refs

    seed_dir = _seed_dir(monkeypatch, tmp_path, "gooaye")
    (seed_dir / "EP1.episode-seed.json").write_text("{}", encoding="utf-8")
    (seed_dir / ".EP2.episode-seed.json").write_text("{}", encoding="utf-8")
    (seed_dir / "my notes.episode-seed.json").write_text("{}", encoding="utf-8")
    (seed_dir / "EP3.episode-seed.json").mkdir()

    assert seeded_episode_refs("gooaye") == frozenset({"EP1"})


def test_seeded_episode_refs_returns_empty_for_non_slug_podcast_id(monkeypatch, tmp_path):
    from corpus_ingest_core.storage import seeded_episode_refs

    seed_dir = _seed_dir(monkeypatch, tmp_path, "Bad_Pod")
    (seed_dir / "EP1.episode-seed.json").write_text("{}", encoding="utf-8")

    assert seeded_episode_refs("Bad_Pod") == frozenset()
    assert seeded_episode_refs("../gooaye") == frozenset()
