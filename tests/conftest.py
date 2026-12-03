"""Shared test fixtures for corpus-ingest-core.

Consolidation contract (specs/025-core-consolidation FR-008): tests that need
isolated artifact roots use the opt-in ``tmp_data_dirs`` fixture (or the plain
``use_tmp_data_dirs`` helper when a non-fixture call site needs it) instead of
re-declaring the historical per-file ``_use_tmp_data_dirs`` copies. Coverage of
``storage`` directory constants is reflective so future ``*_DIR`` additions are
patched automatically; the evals reports-dir bypass bindings are enumerated
explicitly so a rename fails loudly here, in one place.
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

EVALS_REPORTS_DIR_BINDINGS = (
    ("corpus_ingest_core.corpus_index", "SEMANTIC_REVIEW_REPORTS_DIR"),
    ("corpus_ingest_core.research_llm_smoke_review", "REPORTS_DIR"),
    ("corpus_ingest_core.semantic_summary_smoke_review", "REPORTS_DIR"),
    ("corpus_ingest_core.stock_lens_synthesis", "SEMANTIC_REVIEW_REPORTS_DIR"),
)


def pytest_configure(config: pytest.Config) -> None:
    """Create the parent of ``--basetemp`` so a fresh clone can run the suite.

    ``pyproject.toml`` sets ``--basetemp=.pytest-tmp/run``, and spec quickstarts
    use siblings such as ``.pytest-tmp/run-009-empty``: ``.pytest-tmp/`` is a
    container for several named basetemps, so each run clears only its own.
    pytest creates a basetemp with ``parents=False``, so on a machine that has
    never run the suite the container does not exist yet and every test wanting
    ``tmp_path`` errors during setup with ``WinError 3``. It reproduces on any
    clean checkout; CI found it on the first run.
    """

    basetemp = config.getoption("basetemp", None)
    if basetemp:
        Path(basetemp).parent.mkdir(parents=True, exist_ok=True)

    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from corpus_ingest_core.local_env_names import DATA_DIR_ENV, env_is_set, names_for

    if env_is_set(DATA_DIR_ENV):
        named = " or ".join(names_for(DATA_DIR_ENV))
        raise pytest.UsageError(
            f"{named} is set, and the suite cannot run with "
            "it. Nine path-contract assertions compare against a literal "
            "hardcoded data/ path -- specs/025 FR-008 protects that "
            "default, and tests/test_data_dir_fixture_contract.py strips this "
            "variable out of a subprocess to verify it. Those nine fail with a "
            "message naming no environment variable at all, which is why the "
            "run stops here instead. Unset it for the run; relocating data/ "
            "still works at runtime, and the conflict is only with the tests. "
            "Tests that need isolated roots use the tmp_data_dirs fixture in "
            "this file, never this variable."
        )


def storage_dir_constant_names() -> list[str]:
    from corpus_ingest_core import storage

    return sorted(
        name
        for name, value in vars(storage).items()
        if name.isupper() and name.endswith("_DIR") and isinstance(value, Path)
    )


def use_tmp_data_dirs(monkeypatch, tmp_path: Path) -> Path:
    """Redirect every artifact root to ``tmp_path``; returns the review dir."""
    from corpus_ingest_core import storage

    review_dir = tmp_path / "evals" / "research-llm-smoke" / "reports"
    for name in storage_dir_constant_names():
        if name == "DATA_DIR":
            monkeypatch.setattr(storage, name, tmp_path)
            continue
        if name == "EVALS_RESEARCH_SMOKE_REPORTS_DIR":
            monkeypatch.setattr(storage, name, review_dir)
            continue
        leaf = getattr(storage, name).name
        monkeypatch.setattr(storage, name, tmp_path / leaf)
    for module_name, attribute in EVALS_REPORTS_DIR_BINDINGS:
        module = importlib.import_module(module_name)
        monkeypatch.setattr(module, attribute, review_dir)
    return review_dir


@pytest.fixture
def tmp_data_dirs(monkeypatch, tmp_path: Path) -> Path:
    """Opt-in fixture: isolated data/evals roots under ``tmp_path``."""
    use_tmp_data_dirs(monkeypatch, tmp_path)
    return tmp_path


@pytest.fixture
def configured_source(tmp_data_dirs, monkeypatch, host_allows_owned_workers):
    """Isolated data roots plus a profile registry and offline metadata fakes.

    Shared by the source-preparation test modules; preview must never download.
    The host's job-object policy is pinned to "no job" so in-process tests do
    not depend on the machine that runs them (a CI runner can forbid breakaway,
    which turns every preview into ``worker_host_incompatible``). Tests about
    the policy itself patch ``_windows_job_limits`` or ``_worker_flags`` again.
    """
    from corpus_ingest_core import config, source_preparation, x_video_ingest, youtube_video_ingest

    monkeypatch.setattr(source_preparation, "_windows_job_limits", lambda: None)

    registry = tmp_data_dirs / "profiles.yaml"
    registry.write_text(
        "podcasts:\n  x-demo:\n    display_name: Demo\n    source_type: x-video\n    language: en\n  yt-demo:\n    display_name: Demo\n    source_type: yt-video\n    language: en\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "DEFAULT_CONFIG_PATH", registry)
    info = {"title": "Demo", "uploader_id": "@demo", "upload_date": "20261001", "duration": 1}
    monkeypatch.setattr(x_video_ingest, "_resolve_metadata", lambda _: dict(info))
    monkeypatch.setattr(youtube_video_ingest, "_resolve_metadata", lambda _: dict(info))
    for module in (x_video_ingest, youtube_video_ingest):
        monkeypatch.setattr(
            module,
            "load_podcast_profile",
            lambda podcast_id: config.load_podcast_profile(podcast_id, config.DEFAULT_CONFIG_PATH),
        )
        monkeypatch.setattr(module, "_acquire_audio", lambda *_: pytest.fail("preview must not download"))
    return tmp_data_dirs


@pytest.fixture(scope="session")
def host_allows_owned_workers():
    """Whether this machine lets a worker outlive the process that starts it.

    Read once, before ``configured_source`` pins the policy for a test.
    """
    from corpus_ingest_core import source_preparation

    try:
        source_preparation._worker_flags()
    except source_preparation.PreparationError:
        return False
    return True


@pytest.fixture
def owned_worker_host(host_allows_owned_workers):
    """Skip a real-process worker test on a host that forbids job breakaway.

    Those tests start unpatched child processes, so the pinned policy in
    ``configured_source`` cannot reach them.
    """
    if not host_allows_owned_workers:
        pytest.skip("host job object forbids worker breakaway")


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    """Writer for synthetic prepared transcript assets under an isolated root."""
    import json

    from corpus_ingest_core import storage

    root = tmp_path / "transcripts"
    root.mkdir()
    monkeypatch.setattr(storage, "TRANSCRIPTS_DIR", root)

    def write(podcast="show", episode="EP1", title="Evidence", segments=None, **updates):
        paths = storage.transcript_asset_paths(podcast, episode, title)
        paths.json_path.parent.mkdir(exist_ok=True)
        payload = dict(
            podcast_id=podcast,
            episode_ref=episode,
            title=title,
            language="en",
            completed=True,
            segments=segments
            if segments is not None
            else [
                dict(id=17, start=0, end=12, text="Verification first."),
                dict(id=17, start=10, end=15, text="CLI tools are deterministic."),
                dict(id={"hostile": "id"}, start=20, end=30, text="Skills preserve lessons."),
            ],
        )
        payload["segment_count"] = len(payload["segments"])
        payload.update(updates)
        paths.json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        paths.text_path.write_text("Source text", encoding="utf-8")
        paths.srt_path.write_text("1\n00:00:00,000 --> 00:00:12,000\nVerification first.", encoding="utf-8")
        return paths, payload

    return root, write
