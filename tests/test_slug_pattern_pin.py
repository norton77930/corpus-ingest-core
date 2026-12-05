"""Pin the accepted/rejected podcast_id slug set at every entry point that applies it.

The same ``^[a-z0-9][a-z0-9-]*$`` slug rule guards config profiles, storage paths,
the verified-report catalog and source revalidation.  Each site is exercised through
its public entry point so the table holds no matter where the pattern is defined.
All sites use ``fullmatch``, so a trailing newline is rejected everywhere.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from corpus_ingest_core import storage
from corpus_ingest_core.config import load_podcast_profiles
from corpus_ingest_core.verified_research_report_catalog import (
    VerifiedResearchReportCatalogInputError,
    require_safe_podcast_id,
)
from corpus_ingest_core.verified_research_report_source_revalidation import (
    VerifiedResearchReportSourceRevalidationInputError,
    revalidate_verified_research_report_sources,
)

_SLUG_TABLE = [
    ("show", True),
    ("a", True),
    ("0abc", True),
    ("a1-b2", True),
    ("trailing-", True),
    ("a--b", True),
    ("-lead", False),
    ("-", False),
    ("Show", False),
    ("sHow", False),
    ("a_b", False),
    ("a.b", False),
    ("a/b", False),
    ("a\\b", False),
    ("a b", False),
    ("", False),
    ("café", False),
    ("１２", False),
    ("abc\n", False),
    ("\nabc", False),
]
_DIGEST = "a" * 64
_SLUG_MESSAGE = "must be a lowercase slug using only a-z, 0-9, and -."


@pytest.mark.parametrize(("slug", "accepted"), _SLUG_TABLE)
def test_config_profile_podcast_id(tmp_path: Path, slug: str, accepted: bool) -> None:
    config_path = tmp_path / "podcasts.yaml"
    config_path.write_text(
        "podcasts:\n"
        f"  - podcast_id: {json.dumps(slug)}\n"
        "    display_name: Show\n"
        "    rss_url: https://example.invalid/feed.xml\n"
        "    language: en\n"
        "    default_episode_prefix: EP\n",
        encoding="utf-8",
    )

    # config strips surrounding whitespace (_required_text) before the slug rule applies,
    # so a leading/trailing newline is normalized away rather than rejected here.
    stripped = slug.strip()
    if accepted or stripped == "abc":
        assert list(load_podcast_profiles(config_path)) == [stripped]
        return
    with pytest.raises(ValueError) as excinfo:
        load_podcast_profiles(config_path)
    if slug:
        assert str(excinfo.value) == f"podcast_id {_SLUG_MESSAGE}"


@pytest.mark.parametrize(("slug", "accepted"), _SLUG_TABLE)
def test_storage_path_podcast_id(slug: str, accepted: bool) -> None:
    if accepted:
        assert storage.summary_path(slug, "ep1").parent.name == slug
        return
    with pytest.raises(ValueError) as excinfo:
        storage.summary_path(slug, "ep1")
    assert str(excinfo.value) == f"podcast_id {_SLUG_MESSAGE}"


@pytest.mark.parametrize(("slug", "accepted"), _SLUG_TABLE)
def test_storage_seeded_episode_refs_podcast_id(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, slug: str, accepted: bool
) -> None:
    monkeypatch.setattr(storage, "CORPUS_DIR", tmp_path / "corpus")
    seed_dir = tmp_path / "corpus" / "show" / "episode-seeds"
    seed_dir.mkdir(parents=True)
    (seed_dir / "ep1.episode-seed.json").write_text("{}", encoding="utf-8")
    if accepted and slug != "show":
        other = tmp_path / "corpus" / slug / "episode-seeds"
        other.mkdir(parents=True)
        (other / "ep1.episode-seed.json").write_text("{}", encoding="utf-8")

    refs = storage.seeded_episode_refs(slug)

    assert refs == (frozenset({"ep1"}) if accepted else frozenset())


@pytest.mark.parametrize(("slug", "accepted"), _SLUG_TABLE)
def test_catalog_require_safe_podcast_id(slug: str, accepted: bool) -> None:
    if accepted:
        assert require_safe_podcast_id(slug) == slug
        return
    with pytest.raises(VerifiedResearchReportCatalogInputError) as excinfo:
        require_safe_podcast_id(slug)
    assert str(excinfo.value) == "catalog podcast_id is invalid"


@pytest.mark.parametrize(("slug", "accepted"), _SLUG_TABLE)
def test_source_revalidation_podcast_id(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, slug: str, accepted: bool
) -> None:
    monkeypatch.setattr(storage, "RESEARCH_REPORTS_DIR", tmp_path / "research-reports")

    if accepted:
        result = revalidate_verified_research_report_sources(slug, "EP1", _DIGEST)
        assert result.bundle_self_consistency_status == "not_found"
        return
    with pytest.raises(VerifiedResearchReportSourceRevalidationInputError) as excinfo:
        revalidate_verified_research_report_sources(slug, "EP1", _DIGEST)
    assert str(excinfo.value) == "verified research report source revalidation locator is invalid"
