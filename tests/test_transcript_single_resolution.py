"""Callers read the transcript validate_transcript selected, never a second resolution.

Pins (normal episode, two title variants, missing or blocked transcript) fix what
each caller reads and returns; the ``*_reads_the_validated_variant`` tests add a
seeded title variant right after validation, so a caller that resolves again would
read the new variant instead of the one that was validated (SPEC063 pattern, see
``test_summarizer.test_summarize_episode_uses_the_selection_validation_made_even_if_a_variant_appears_later``).
"""

from __future__ import annotations

import json

import pytest

from tests.conftest import use_tmp_data_dirs

ALPHA_SEGMENTS = [
    {"id": 1, "start": 0.0, "end": 5.0, "text": "alphaonly 台積電 opening"},
    {"id": 2, "start": 6.0, "end": 9.0, "text": "alphaonly 利率 closing"},
]
ZETA_SEGMENTS = [{"id": 1, "start": 0.0, "end": 5.0, "text": "zetaonly 台積電 seeded"}]


def _write(
    tmp_path,
    *,
    episode_ref="EP1",
    title="Alpha",
    segments=ALPHA_SEGMENTS,
    completed=True,
    json_text=None,
    write_text=True,
    write_srt=True,
):
    from corpus_ingest_core.storage import transcript_asset_paths
    from corpus_ingest_core.transcript_rendering import render_transcript_srt, render_transcript_text

    paths = transcript_asset_paths("gooaye", episode_ref, title)
    paths.json_path.parent.mkdir(parents=True, exist_ok=True)
    if write_text:
        paths.text_path.write_text(render_transcript_text(segments), encoding="utf-8")
    if write_srt:
        paths.srt_path.write_text(render_transcript_srt(segments), encoding="utf-8")
    if json_text is None:
        json_text = json.dumps(
            {
                "podcast_id": "gooaye",
                "episode_ref": episode_ref,
                "title": title,
                "language": "zh",
                "segment_count": len(segments),
                "completed": completed,
                "segments": segments,
            },
            ensure_ascii=False,
        )
    paths.json_path.write_text(json_text, encoding="utf-8")
    return paths


def _seed(title, episode_ref="EP1"):
    from corpus_ingest_core import storage

    seed_path = storage.corpus_episode_seed_asset_path("gooaye", episode_ref)
    seed_path.parent.mkdir(parents=True, exist_ok=True)
    seed_path.write_text(
        json.dumps({"podcast_id": "gooaye", "episode_ref": episode_ref, "title": title}),
        encoding="utf-8",
    )


def _two_variants_seeded_zeta(tmp_path, **zeta_kwargs):
    alpha = _write(tmp_path)
    zeta = _write(tmp_path, title="Zeta", segments=ZETA_SEGMENTS, **zeta_kwargs)
    assert alpha.json_path.name < zeta.json_path.name
    _seed("Zeta")
    return alpha, zeta


def _validate_then_add_seeded_zeta(module, monkeypatch, tmp_path, **zeta_kwargs):
    real_validate = module.validate_transcript

    def validate_then_add_a_variant(podcast_id, episode_ref):
        result = real_validate(podcast_id, episode_ref)
        _write(tmp_path, title="Zeta", segments=ZETA_SEGMENTS, **zeta_kwargs)
        _seed("Zeta")
        return result

    monkeypatch.setattr(module, "validate_transcript", validate_then_add_a_variant)


def _blocked(tmp_path, status):
    """Create the on-disk state for ``status`` and return the episode_ref."""

    if status == "missing":
        return "EP999"
    if status == "corrupt":
        _write(tmp_path, json_text="{not-json")
    elif status == "incomplete_outputs":
        _write(tmp_path, write_srt=False)
    elif status == "partial":
        _write(tmp_path, completed=False)
    return "EP1"


def _problems(episode_ref):
    from corpus_ingest_core.validator import validate_transcript

    return "; ".join(validate_transcript("gooaye", episode_ref).problems)


# Error text shared by entity_extractor, episode_intelligence and semantic_summarizer.
_ANALYSIS_ERRORS = {
    "missing": ("TranscriptMissingError", "Transcript not found: {details}"),
    "incomplete_outputs": ("TranscriptMissingError", "Transcript output is incomplete: {details}"),
    "corrupt": ("TranscriptParseError", "Malformed transcript JSON: {details}"),
    "partial": ("TranscriptParseError", "transcript validation status is partial; pass --allow-partial to proceed."),
}


def _assert_analysis_error(call, tmp_path, status):
    from corpus_ingest_core import errors

    episode_ref = _blocked(tmp_path, status)
    error_name, template = _ANALYSIS_ERRORS[status]
    expected = template.format(details=_problems(episode_ref))
    with pytest.raises(getattr(errors, error_name)) as excinfo:
        call(episode_ref)
    assert type(excinfo.value) is getattr(errors, error_name)
    assert str(excinfo.value) == expected


# --- entity_extractor.extract_mentions -------------------------------------------------


def test_extract_mentions_reads_the_one_transcript(monkeypatch, tmp_path):
    from corpus_ingest_core.entity_extractor import extract_mentions

    use_tmp_data_dirs(monkeypatch, tmp_path)
    alpha = _write(tmp_path)

    asset = extract_mentions("gooaye", "EP1")

    assert asset.source_transcript_json_path == alpha.json_path
    assert (asset.title, asset.segment_count) == ("Alpha", 2)


def test_extract_mentions_reads_the_seeded_variant(monkeypatch, tmp_path):
    from corpus_ingest_core.entity_extractor import extract_mentions

    use_tmp_data_dirs(monkeypatch, tmp_path)
    _, zeta = _two_variants_seeded_zeta(tmp_path)

    asset = extract_mentions("gooaye", "EP1")

    assert asset.source_transcript_json_path == zeta.json_path
    assert (asset.title, asset.segment_count) == ("Zeta", 1)


@pytest.mark.parametrize("status", ["missing", "corrupt", "incomplete_outputs", "partial"])
def test_extract_mentions_blocked_transcript_errors(monkeypatch, tmp_path, status):
    from corpus_ingest_core.entity_extractor import extract_mentions

    use_tmp_data_dirs(monkeypatch, tmp_path)
    _assert_analysis_error(lambda ref: extract_mentions("gooaye", ref), tmp_path, status)


def test_extract_mentions_allow_partial_reads_the_partial_transcript(monkeypatch, tmp_path):
    from corpus_ingest_core.entity_extractor import extract_mentions

    use_tmp_data_dirs(monkeypatch, tmp_path)
    alpha = _write(tmp_path, completed=False)

    asset = extract_mentions("gooaye", "EP1", allow_partial=True)

    assert asset.source_transcript_json_path == alpha.json_path


def test_extract_mentions_reads_the_validated_variant(monkeypatch, tmp_path):
    import corpus_ingest_core.entity_extractor as module

    use_tmp_data_dirs(monkeypatch, tmp_path)
    alpha = _write(tmp_path)
    _validate_then_add_seeded_zeta(module, monkeypatch, tmp_path)

    asset = module.extract_mentions("gooaye", "EP1")

    assert asset.source_transcript_json_path == alpha.json_path
    assert (asset.title, asset.segment_count) == ("Alpha", 2)


# --- episode_intelligence.generate_episode_intelligence_report -------------------------


def test_episode_intelligence_reads_the_one_transcript(monkeypatch, tmp_path):
    from corpus_ingest_core.episode_intelligence import generate_episode_intelligence_report

    use_tmp_data_dirs(monkeypatch, tmp_path)
    _write(tmp_path)

    asset = generate_episode_intelligence_report("gooaye", "EP1")

    assert (asset.title, asset.segment_count, asset.transcript_status) == ("Alpha", 2, "valid")


def test_episode_intelligence_reads_the_seeded_variant(monkeypatch, tmp_path):
    from corpus_ingest_core.episode_intelligence import generate_episode_intelligence_report

    use_tmp_data_dirs(monkeypatch, tmp_path)
    _two_variants_seeded_zeta(tmp_path)

    asset = generate_episode_intelligence_report("gooaye", "EP1")

    assert (asset.title, asset.segment_count) == ("Zeta", 1)
    assert "zetaonly" in asset.report_json_path.read_text(encoding="utf-8")


@pytest.mark.parametrize("status", ["missing", "corrupt", "incomplete_outputs", "partial"])
def test_episode_intelligence_blocked_transcript_errors(monkeypatch, tmp_path, status):
    from corpus_ingest_core.episode_intelligence import generate_episode_intelligence_report

    use_tmp_data_dirs(monkeypatch, tmp_path)
    _assert_analysis_error(lambda ref: generate_episode_intelligence_report("gooaye", ref), tmp_path, status)


def test_episode_intelligence_reads_the_validated_variant(monkeypatch, tmp_path):
    import corpus_ingest_core.episode_intelligence as module

    use_tmp_data_dirs(monkeypatch, tmp_path)
    _write(tmp_path)
    _validate_then_add_seeded_zeta(module, monkeypatch, tmp_path)

    asset = module.generate_episode_intelligence_report("gooaye", "EP1")

    assert (asset.title, asset.segment_count) == ("Alpha", 2)
    assert "zetaonly" not in asset.report_json_path.read_text(encoding="utf-8")


# --- semantic_summarizer.semantic_summarize_episode ------------------------------------


class _FakeProvider:
    def summarize_chunk(self, chunk):
        return f"### Chunk {chunk['index']}"

    def summarize_final(self, *, podcast_display_name, episode_ref, title, chunk_summaries):
        return "## 本集主題"


def _semantic(monkeypatch, episode_ref, **kwargs):
    import corpus_ingest_core.semantic_summarizer as module

    monkeypatch.setattr(module, "_build_provider", lambda **_: _FakeProvider())
    return module.semantic_summarize_episode(
        "gooaye",
        episode_ref,
        api_cost_ack=module.SEMANTIC_API_COST_ACK,
        model="test-model",
        **kwargs,
    )


def test_semantic_summarizer_reads_the_one_transcript(monkeypatch, tmp_path):
    use_tmp_data_dirs(monkeypatch, tmp_path)
    alpha = _write(tmp_path)

    asset = _semantic(monkeypatch, "EP1")

    assert (asset.transcript_json_path, asset.transcript_text_path) == (alpha.json_path, alpha.text_path)
    assert (asset.title, asset.segment_count) == ("Alpha", 2)


def test_semantic_summarizer_reads_the_seeded_variant(monkeypatch, tmp_path):
    use_tmp_data_dirs(monkeypatch, tmp_path)
    _, zeta = _two_variants_seeded_zeta(tmp_path)

    asset = _semantic(monkeypatch, "EP1")

    assert (asset.transcript_json_path, asset.transcript_text_path) == (zeta.json_path, zeta.text_path)
    assert (asset.title, asset.segment_count) == ("Zeta", 1)


@pytest.mark.parametrize("status", ["missing", "corrupt", "incomplete_outputs", "partial"])
def test_semantic_summarizer_blocked_transcript_errors(monkeypatch, tmp_path, status):
    use_tmp_data_dirs(monkeypatch, tmp_path)
    _assert_analysis_error(lambda ref: _semantic(monkeypatch, ref), tmp_path, status)


def test_semantic_summarizer_reads_the_validated_variant(monkeypatch, tmp_path):
    import corpus_ingest_core.semantic_summarizer as module

    use_tmp_data_dirs(monkeypatch, tmp_path)
    alpha = _write(tmp_path)
    _validate_then_add_seeded_zeta(module, monkeypatch, tmp_path)

    asset = _semantic(monkeypatch, "EP1")

    assert (asset.transcript_json_path, asset.transcript_text_path) == (alpha.json_path, alpha.text_path)
    assert (asset.title, asset.segment_count) == ("Alpha", 2)


# --- research_workflow.run_research_workflow -------------------------------------------


def test_research_workflow_plans_to_read_the_one_transcript(monkeypatch, tmp_path):
    from corpus_ingest_core.research_workflow import run_research_workflow

    use_tmp_data_dirs(monkeypatch, tmp_path)
    alpha = _write(tmp_path)

    result = run_research_workflow("gooaye", "EP1")

    assert result.planned_reads == [str(alpha.json_path)]
    assert (result.workflow_status, result.transcript_status) == ("planned", "valid")


def test_research_workflow_plans_to_read_the_seeded_variant(monkeypatch, tmp_path):
    from corpus_ingest_core.research_workflow import run_research_workflow

    use_tmp_data_dirs(monkeypatch, tmp_path)
    _, zeta = _two_variants_seeded_zeta(tmp_path)

    result = run_research_workflow("gooaye", "EP1")

    assert result.planned_reads == [str(zeta.json_path)]


@pytest.mark.parametrize("status", ["missing", "corrupt", "incomplete_outputs", "partial"])
def test_research_workflow_blocked_transcript(monkeypatch, tmp_path, status):
    from corpus_ingest_core.errors import ResearchWorkflowInputError
    from corpus_ingest_core.research_workflow import run_research_workflow
    from corpus_ingest_core.storage import transcript_asset_paths

    use_tmp_data_dirs(monkeypatch, tmp_path)
    episode_ref = _blocked(tmp_path, status)
    details = _problems(episode_ref)

    dry_run = run_research_workflow("gooaye", episode_ref)
    expected_reads = [] if status == "missing" else [str(transcript_asset_paths("gooaye", "EP1", "Alpha").json_path)]
    assert dry_run.planned_reads == expected_reads
    assert (dry_run.workflow_status, dry_run.transcript_status) == ("blocked", status)
    with pytest.raises(ResearchWorkflowInputError) as excinfo:
        run_research_workflow("gooaye", episode_ref, confirm=True)
    assert str(excinfo.value) == f"transcript validation status is {status}: {details}"


def test_research_workflow_missing_with_part_file_plans_no_read(monkeypatch, tmp_path):
    from corpus_ingest_core import storage
    from corpus_ingest_core.research_workflow import run_research_workflow

    use_tmp_data_dirs(monkeypatch, tmp_path)
    part = storage.TRANSCRIPTS_DIR / "gooaye" / "EP1__Alpha.json.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_text("{", encoding="utf-8")

    result = run_research_workflow("gooaye", "EP1")

    assert result.transcript_status == "missing"
    assert result.planned_reads == []


def test_research_workflow_allow_partial_plans_to_read_the_partial_transcript(monkeypatch, tmp_path):
    from corpus_ingest_core.research_workflow import run_research_workflow

    use_tmp_data_dirs(monkeypatch, tmp_path)
    alpha = _write(tmp_path, completed=False)

    result = run_research_workflow("gooaye", "EP1", allow_partial=True)

    assert result.planned_reads == [str(alpha.json_path)]
    assert result.workflow_status == "planned"


def test_research_workflow_plans_to_read_the_validated_variant(monkeypatch, tmp_path):
    import corpus_ingest_core.research_workflow as module

    use_tmp_data_dirs(monkeypatch, tmp_path)
    alpha = _write(tmp_path)
    _validate_then_add_seeded_zeta(module, monkeypatch, tmp_path)

    result = module.run_research_workflow("gooaye", "EP1")

    assert result.planned_reads == [str(alpha.json_path)]


# --- latest_episode_verified_research_report_workflow_runner._adopt_complete_bundle ----
# Its transcript read is the completeness check before _transcript_title; a spy on
# _transcript_title shows whether that check passed.  _transcript_title itself and
# assemble_verified_research_report resolve on their own and are not covered here.


def _adopt(monkeypatch, episode_ref="EP1"):
    import corpus_ingest_core.latest_episode_verified_research_report_workflow_runner as runner

    reached: list[tuple[str, str]] = []

    def spy_title(podcast_id, ref):
        reached.append((podcast_id, ref))
        return "spy"

    monkeypatch.setattr(runner, "_transcript_title", spy_title)
    return runner._adopt_complete_bundle("gooaye", episode_ref, None), reached


def test_adoption_checks_the_one_transcript(monkeypatch, tmp_path):
    use_tmp_data_dirs(monkeypatch, tmp_path)
    _write(tmp_path)

    result, reached = _adopt(monkeypatch)

    assert result is None
    assert reached == [("gooaye", "EP1")]


def test_adoption_checks_the_seeded_variant(monkeypatch, tmp_path):
    use_tmp_data_dirs(monkeypatch, tmp_path)
    _write(tmp_path, write_srt=False)
    _write(tmp_path, title="Zeta", segments=ZETA_SEGMENTS)
    _seed("Zeta")

    result, reached = _adopt(monkeypatch)

    assert result is None
    assert reached == [("gooaye", "EP1")]


def test_adoption_rejects_an_incomplete_seeded_variant(monkeypatch, tmp_path):
    use_tmp_data_dirs(monkeypatch, tmp_path)
    _two_variants_seeded_zeta(tmp_path, write_srt=False)

    result, reached = _adopt(monkeypatch)

    assert result is None
    assert reached == []


@pytest.mark.parametrize("status", ["missing", "corrupt", "incomplete_outputs", "partial"])
def test_adoption_skips_a_blocked_transcript(monkeypatch, tmp_path, status):
    use_tmp_data_dirs(monkeypatch, tmp_path)
    episode_ref = _blocked(tmp_path, status)

    result, reached = _adopt(monkeypatch, episode_ref)

    assert result is None
    assert reached == []


def test_adoption_checks_the_validated_variant(monkeypatch, tmp_path):
    import corpus_ingest_core.latest_episode_verified_research_report_workflow_runner as runner

    use_tmp_data_dirs(monkeypatch, tmp_path)
    _write(tmp_path)
    # The variant added after validation has only its JSON: a second resolution
    # would pick it and fail the completeness check the validated one passes.
    _validate_then_add_seeded_zeta(runner, monkeypatch, tmp_path, write_text=False, write_srt=False)

    result, reached = _adopt(monkeypatch)

    assert result is None
    assert reached == [("gooaye", "EP1")]
