from __future__ import annotations

import json
import sys

import pytest


def _use_tmp_data_dirs(monkeypatch, tmp_path):
    from corpus_ingest_core import storage

    monkeypatch.setattr(storage, "MAPPINGS_DIR", tmp_path / "mappings")
    monkeypatch.setattr(storage, "EXTERNAL_DIR", tmp_path / "external")
    monkeypatch.setattr(storage, "STOCK_LENS_DIR", tmp_path / "stock-lens", raising=False)


def _write_mapping(
    monkeypatch,
    tmp_path,
    *,
    podcast_id="gooaye",
    episode_ref="EP672",
    title="EP672 title",
    mapping_status="final",
):
    from corpus_ingest_core.storage import industry_chain_mapping_asset_paths

    _use_tmp_data_dirs(monkeypatch, tmp_path)
    paths = industry_chain_mapping_asset_paths(podcast_id, episode_ref, title)
    paths.json_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "podcast_id": podcast_id,
        "episode_ref": episode_ref,
        "title": title,
        "mapping_mode": "deterministic-industry-chain-v1",
        "mapping_status": mapping_status,
        "source_status": {
            "episode_intelligence_report": "available",
            "mapping_config": "available",
        },
        "industry_chain_nodes": [],
        "stock_candidates": [
            {
                "company_name": "台積電",
                "tickers": ["2330.TW", "TSM"],
                "relation": "podcast_mention",
                "relation_type": "podcast_explicit",
                "evidence_status": "podcast_explicit",
                "verification_status": "podcast_evidence",
                "source_terms": ["台積電"],
                "evidence": [
                    {
                        "segment_id": 1,
                        "start": 83.1,
                        "end": 90.2,
                        "timestamp": "[00:01:23 - 00:01:30]",
                        "text": "今天聊到台積電、半導體和 AI 需求。",
                    }
                ],
            },
            {
                "company_name": "NVIDIA",
                "tickers": ["NVDA"],
                "relation": "accelerator_design",
                "relation_type": "inferred_from_industry",
                "evidence_status": "inferred_from_industry",
                "verification_status": "needs_verification",
                "source_terms": ["半導體"],
                "evidence": [
                    {
                        "segment_id": 1,
                        "start": 83.1,
                        "end": 90.2,
                        "timestamp": "[00:01:23 - 00:01:30]",
                        "text": "今天聊到台積電、半導體和 AI 需求。",
                    }
                ],
            },
        ],
        "warnings": [],
        "not_investment_advice": True,
    }
    paths.json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    paths.markdown_path.write_text("# mapping", encoding="utf-8")
    return paths


def _write_external_boundary(
    monkeypatch,
    tmp_path,
    *,
    podcast_id="gooaye",
    episode_ref="EP672",
    title="EP672 title",
    boundary_status="final",
):
    from corpus_ingest_core.storage import external_data_boundary_asset_paths

    _use_tmp_data_dirs(monkeypatch, tmp_path)
    paths = external_data_boundary_asset_paths(podcast_id, episode_ref, title)
    paths.json_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "podcast_id": podcast_id,
        "episode_ref": episode_ref,
        "title": title,
        "boundary_mode": "external-data-boundary-v1",
        "boundary_status": boundary_status,
        "source_status": {
            "industry_mapping": "available",
            "boundary_config": "available",
        },
        "candidate_boundaries": [
            {
                "company_name": "台積電",
                "tickers": ["2330.TW", "TSM"],
                "relation": "podcast_mention",
                "relation_type": "podcast_explicit",
                "evidence_status": "podcast_explicit",
                "verification_status": "podcast_evidence",
                "external_verification_status": "not_requested",
                "source_status": "not_fetched",
                "data_date": None,
                "required_external_checks": [
                    {
                        "data_type": "company_identity",
                        "label": "Company identity and legal entity",
                        "requires_source_status": True,
                        "requires_data_date": True,
                    }
                ],
            },
            {
                "company_name": "NVIDIA",
                "tickers": ["NVDA"],
                "relation": "accelerator_design",
                "relation_type": "inferred_from_industry",
                "evidence_status": "inferred_from_industry",
                "verification_status": "needs_verification",
                "external_verification_status": "not_requested",
                "source_status": "not_fetched",
                "data_date": None,
                "required_external_checks": [
                    {
                        "data_type": "market_snapshot",
                        "label": "Price, market cap, and liquidity snapshot",
                        "requires_source_status": True,
                        "requires_data_date": True,
                    }
                ],
            },
        ],
        "warnings": [],
        "not_investment_advice": True,
    }
    paths.json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    paths.markdown_path.write_text("# boundary", encoding="utf-8")
    return paths


def test_generate_stock_lens_report_writes_json_and_markdown(monkeypatch, tmp_path):
    import corpus_ingest_core.stock_lens as stock_lens

    _write_mapping(monkeypatch, tmp_path)
    _write_external_boundary(monkeypatch, tmp_path)

    asset = stock_lens.generate_stock_lens_report("gooaye", "台積電")

    payload = json.loads(asset.report_json_path.read_text(encoding="utf-8"))
    markdown = asset.report_markdown_path.read_text(encoding="utf-8")
    assert asset.generated is True
    assert asset.already_exists is False
    assert asset.report_status == "final"
    assert asset.match_count == 1
    assert payload["report_mode"] == "deterministic-stock-lens-v1"
    assert payload["query_match_summary"]["direct_podcast_evidence_count"] == 1
    assert payload["direct_podcast_evidence"][0]["company_name"] == "台積電"
    assert payload["direct_podcast_evidence"][0]["evidence"][0]["timestamp"] == ("[00:01:23 - 00:01:30]")
    assert payload["direct_podcast_evidence"][0]["external_boundary"] == {
        "external_verification_status": "not_requested",
        "source_status": "not_fetched",
        "data_date": None,
        "required_external_checks": [
            {
                "data_type": "company_identity",
                "label": "Company identity and legal entity",
                "requires_source_status": True,
                "requires_data_date": True,
            }
        ],
    }
    assert payload["gooaye_lens"]["dimension_count"] == 6
    assert "This report does not constitute investment advice." in markdown
    assert "No target price" in markdown


def test_generate_stock_lens_report_matches_ticker_as_inferred_lead(monkeypatch, tmp_path):
    import corpus_ingest_core.stock_lens as stock_lens

    _write_mapping(monkeypatch, tmp_path)
    _write_external_boundary(monkeypatch, tmp_path)

    asset = stock_lens.generate_stock_lens_report("gooaye", "nvda")
    payload = json.loads(asset.report_json_path.read_text(encoding="utf-8"))

    assert asset.report_status == "no-direct-podcast-evidence"
    assert payload["query_match_summary"]["direct_podcast_evidence_count"] == 0
    assert payload["query_match_summary"]["inferred_research_lead_count"] == 1
    assert payload["inferred_research_leads"][0]["company_name"] == "NVIDIA"
    assert payload["inferred_research_leads"][0]["verification_status"] == "needs_verification"
    assert payload["inferred_research_leads"][0]["evidence_status"] == "inferred_from_industry"


def test_generate_stock_lens_report_without_match_states_no_direct_evidence(monkeypatch, tmp_path):
    import corpus_ingest_core.stock_lens as stock_lens

    _write_mapping(monkeypatch, tmp_path)
    _write_external_boundary(monkeypatch, tmp_path)

    asset = stock_lens.generate_stock_lens_report("gooaye", "不存在公司")
    payload = json.loads(asset.report_json_path.read_text(encoding="utf-8"))
    markdown = asset.report_markdown_path.read_text(encoding="utf-8")

    assert asset.report_status == "no-direct-podcast-evidence"
    assert payload["direct_podcast_evidence"] == []
    assert payload["inferred_research_leads"] == []
    assert payload["query_match_summary"]["no_direct_podcast_evidence"] is True
    assert "no direct podcast evidence found" in markdown


def test_generate_stock_lens_report_fails_when_external_boundary_missing(monkeypatch, tmp_path):
    """Identity-bound stock-lens lineage requires the mapping's boundary artifact."""

    import corpus_ingest_core.stock_lens as stock_lens
    from corpus_ingest_core.errors import StockLensReportInputError

    _write_mapping(monkeypatch, tmp_path)

    with pytest.raises(StockLensReportInputError, match="external boundary missing"):
        stock_lens.generate_stock_lens_report("gooaye", "台積電")


def test_red_stock_lens_rejects_alpha_boundary_for_corrected_mapping(monkeypatch, tmp_path):
    """A same-episode lexical boundary is never a substitute for mapping title identity."""

    import corpus_ingest_core.stock_lens as stock_lens
    from corpus_ingest_core.errors import StockLensReportInputError

    _write_mapping(monkeypatch, tmp_path, episode_ref="EP672", title="EP672 Corrected")
    _write_external_boundary(monkeypatch, tmp_path, episode_ref="EP672", title="EP672 Alpha")

    with pytest.raises(StockLensReportInputError, match="external boundary missing|identity"):
        stock_lens.generate_stock_lens_report("gooaye", "台積電")


def test_generate_stock_lens_report_handles_partial_matched_artifacts(monkeypatch, tmp_path):
    import corpus_ingest_core.stock_lens as stock_lens
    from corpus_ingest_core.errors import StockLensReportInputError

    _write_mapping(monkeypatch, tmp_path, mapping_status="partial-draft")
    _write_external_boundary(monkeypatch, tmp_path, boundary_status="partial-draft")

    with pytest.raises(StockLensReportInputError, match="partial-draft"):
        stock_lens.generate_stock_lens_report("gooaye", "台積電")

    asset = stock_lens.generate_stock_lens_report("gooaye", "台積電", allow_partial=True)
    payload = json.loads(asset.report_json_path.read_text(encoding="utf-8"))

    assert asset.report_status == "partial-draft"
    assert payload["report_status"] == "partial-draft"


def test_generate_stock_lens_report_reuses_existing_without_force(monkeypatch, tmp_path):
    import corpus_ingest_core.stock_lens as stock_lens
    from corpus_ingest_core.storage import stock_lens_report_asset_paths

    _write_mapping(monkeypatch, tmp_path)
    _write_external_boundary(monkeypatch, tmp_path)
    paths = stock_lens_report_asset_paths("gooaye", "台積電")
    paths.json_path.parent.mkdir(parents=True, exist_ok=True)
    paths.json_path.write_text("existing json", encoding="utf-8")
    paths.markdown_path.write_text("existing markdown", encoding="utf-8")

    asset = stock_lens.generate_stock_lens_report("gooaye", "台積電")

    assert asset.generated is False
    assert asset.already_exists is True
    assert paths.json_path.read_text(encoding="utf-8") == "existing json"

    regenerated = stock_lens.generate_stock_lens_report("gooaye", "台積電", force=True)
    assert regenerated.generated is True
    assert "existing json" not in paths.json_path.read_text(encoding="utf-8")


def test_stock_lens_report_path_removes_illegal_characters_and_emoji():
    from corpus_ingest_core.storage import stock_lens_report_asset_paths

    paths = stock_lens_report_asset_paths("gooaye", " bad <stock> 🐣 : / \\ | ? * ok ")

    assert not any(character in paths.json_path.name for character in '<>:"/\\|?*')
    assert "🐣" not in paths.json_path.name
    assert paths.json_path.name == "bad_stock_ok.stock-lens.json"
    assert paths.markdown_path.name == "bad_stock_ok.stock-lens.md"


def test_stock_lens_report_cli_parses_options_and_outputs_json(monkeypatch, capsys, tmp_path):
    from scripts import generate_stock_lens_report

    from corpus_ingest_core.models import StockLensReportAsset

    asset = StockLensReportAsset(
        podcast_id="gooaye",
        stock_query="台積電",
        report_json_path=tmp_path / "report.json",
        report_markdown_path=tmp_path / "report.md",
        report_status="final",
        match_count=1,
        warning_count=0,
        generated=True,
        already_exists=False,
    )
    captured = {}

    def fake_generate(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return asset

    monkeypatch.setattr(
        generate_stock_lens_report,
        "generate_stock_lens_report",
        fake_generate,
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "generate_stock_lens_report.py",
            "--podcast",
            "gooaye",
            "--stock",
            "台積電",
            "--force",
            "--allow-partial",
            "--max-evidence-items",
            "5",
        ],
    )

    generate_stock_lens_report.main()

    payload = json.loads(capsys.readouterr().out)
    assert payload["report_json_path"] == str(tmp_path / "report.json")
    assert payload["match_count"] == 1
    assert captured["args"] == ("gooaye", "台積電")
    assert captured["kwargs"] == {
        "force": True,
        "allow_partial": True,
        "max_evidence_items": 5,
    }


def _use_tmp_transcript_dirs(monkeypatch, tmp_path):
    from corpus_ingest_core import storage

    monkeypatch.setattr(storage, "TRANSCRIPTS_DIR", tmp_path / "transcripts")
    monkeypatch.setattr(storage, "CORPUS_DIR", tmp_path / "corpus")


def _write_transcript(monkeypatch, tmp_path, *, podcast_id="gooaye", episode_ref="EP672", title="EP672 title"):
    from corpus_ingest_core.storage import transcript_asset_paths

    _use_tmp_transcript_dirs(monkeypatch, tmp_path)
    paths = transcript_asset_paths(podcast_id, episode_ref, title)
    paths.json_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"podcast_id": podcast_id, "episode_ref": episode_ref, "title": title, "segments": []}
    paths.json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return paths


def _write_episode(monkeypatch, tmp_path, *, episode_ref, title, mapping_status="final"):
    """Write one mapping and the boundary for the same title; return the mapping paths."""

    mapping = _write_mapping(monkeypatch, tmp_path, episode_ref=episode_ref, title=title, mapping_status=mapping_status)
    _write_external_boundary(monkeypatch, tmp_path, episode_ref=episode_ref, title=title)
    return mapping


def _report_payload(asset):
    return json.loads(asset.report_json_path.read_text(encoding="utf-8"))


def _contribution(payload):
    """The report parts that a doubled episode would change (absolute paths dropped)."""

    def without_path(items):
        return [{key: value for key, value in item.items() if key != "source_mapping_path"} for item in items]

    return {
        "summary": payload["query_match_summary"],
        "direct": without_path(payload["direct_podcast_evidence"]),
        "inferred": without_path(payload["inferred_research_leads"]),
        "needs": payload["external_verification_needs"],
        "lineage": [
            (item["role"], item["path"].rsplit("/", 1)[-1], item["sha256"]) for item in payload["input_set_lineage"]
        ],
    }


def test_stock_lens_counts_an_episode_once_when_its_title_changed(monkeypatch, tmp_path):
    import corpus_ingest_core.stock_lens as stock_lens

    _write_episode(monkeypatch, tmp_path, episode_ref="EP672", title="EP672 new title")
    baseline = _report_payload(stock_lens.generate_stock_lens_report("gooaye", "台積電"))
    assert baseline["warnings"] == []

    old_mapping = _write_episode(monkeypatch, tmp_path, episode_ref="EP672", title="EP672 old title")
    _write_transcript(monkeypatch, tmp_path, episode_ref="EP672", title="EP672 new title")
    asset = stock_lens.generate_stock_lens_report("gooaye", "台積電", force=True)
    payload = _report_payload(asset)

    assert _contribution(payload) == _contribution(baseline)
    assert payload["query_match_summary"]["matched_candidate_count"] == 1
    assert asset.match_count == 1
    assert [item["title"] for item in payload["direct_podcast_evidence"]] == ["EP672 new title"]
    assert payload["warnings"] == [f"ignored stale industry mapping variant: {old_mapping.json_path.name}"]
    assert asset.warning_count == 1
    assert str(tmp_path) not in payload["warnings"][0]


def test_stock_lens_decides_the_current_mapping_once_per_episode(monkeypatch, tmp_path):
    import corpus_ingest_core.stock_lens as stock_lens
    from corpus_ingest_core.canonical_transcript import CanonicalTranscriptIdentity

    _write_episode(monkeypatch, tmp_path, episode_ref="EP672", title="EP672 new title")
    old_mapping = _write_episode(monkeypatch, tmp_path, episode_ref="EP672", title="EP672 old title")
    transcript = _write_transcript(monkeypatch, tmp_path, episode_ref="EP672", title="EP672 new title")
    titles = iter(["EP672 new title", "EP672 old title", "EP672 old title"])

    def flipping_identity(podcast_id, episode_ref):
        return CanonicalTranscriptIdentity(
            podcast_id=podcast_id,
            episode_ref=episode_ref,
            title=next(titles),
            paths=transcript,
            json_sha256="0" * 64,
        )

    monkeypatch.setattr(stock_lens, "current_canonical_transcript_identity", flipping_identity)

    asset = stock_lens.generate_stock_lens_report("gooaye", "台積電")
    payload = _report_payload(asset)

    assert asset.match_count == 1
    assert payload["query_match_summary"]["matched_candidate_count"] == 1
    assert [item["title"] for item in payload["direct_podcast_evidence"]] == ["EP672 new title"]
    assert payload["warnings"] == [f"ignored stale industry mapping variant: {old_mapping.json_path.name}"]


def test_stock_lens_ignores_a_stale_variant_that_is_partial_draft(monkeypatch, tmp_path):
    import corpus_ingest_core.stock_lens as stock_lens

    _write_episode(monkeypatch, tmp_path, episode_ref="EP672", title="EP672 new title")
    _write_episode(monkeypatch, tmp_path, episode_ref="EP672", title="EP672 old title", mapping_status="partial-draft")
    _write_transcript(monkeypatch, tmp_path, episode_ref="EP672", title="EP672 new title")

    asset = stock_lens.generate_stock_lens_report("gooaye", "台積電")

    assert asset.report_status == "final"
    assert asset.match_count == 1


@pytest.mark.parametrize("transcript_title", [None, "EP672 unrelated title"])
def test_stock_lens_leaves_out_an_undecidable_episode_but_keeps_the_others(monkeypatch, tmp_path, transcript_title):
    import corpus_ingest_core.stock_lens as stock_lens
    from corpus_ingest_core.storage import external_data_boundary_asset_paths

    old_mapping = _write_episode(monkeypatch, tmp_path, episode_ref="EP672", title="EP672 old title")
    new_mapping = _write_episode(monkeypatch, tmp_path, episode_ref="EP672", title="EP672 new title")
    other_mapping = _write_episode(monkeypatch, tmp_path, episode_ref="EP673", title="EP673 title")
    _use_tmp_transcript_dirs(monkeypatch, tmp_path)
    if transcript_title is not None:
        _write_transcript(monkeypatch, tmp_path, episode_ref="EP672", title=transcript_title)

    asset = stock_lens.generate_stock_lens_report("gooaye", "台積電")
    payload = _report_payload(asset)

    assert asset.report_json_path.is_file()
    assert [item["episode_ref"] for item in payload["direct_podcast_evidence"]] == ["EP673"]
    assert payload["query_match_summary"]["matched_candidate_count"] == 1
    assert len(payload["external_verification_needs"]) == 1
    lineage_names = {item["path"].rsplit("/", 1)[-1] for item in payload["input_set_lineage"]}
    other_boundary = external_data_boundary_asset_paths("gooaye", "EP673", "EP673 title")
    assert lineage_names == {other_mapping.json_path.name, other_boundary.json_path.name}
    names = ", ".join(sorted((old_mapping.json_path.name, new_mapping.json_path.name)))
    assert payload["warnings"] == [f"industry mapping variants could not be resolved for EP672: {names}"]
    assert asset.warning_count == 1


def test_stock_lens_with_one_mapping_per_episode_is_unchanged(monkeypatch, tmp_path):
    import corpus_ingest_core.stock_lens as stock_lens

    _write_episode(monkeypatch, tmp_path, episode_ref="EP672", title="EP672 title")
    _write_episode(monkeypatch, tmp_path, episode_ref="EP673", title="EP673 title")
    _use_tmp_transcript_dirs(monkeypatch, tmp_path)

    asset = stock_lens.generate_stock_lens_report("gooaye", "台積電")
    payload = _report_payload(asset)

    assert [item["episode_ref"] for item in payload["direct_podcast_evidence"]] == ["EP672", "EP673"]
    assert payload["query_match_summary"] == {
        "stock_query": "台積電",
        "matched_candidate_count": 2,
        "direct_podcast_evidence_count": 2,
        "inferred_research_lead_count": 0,
        "no_direct_podcast_evidence": False,
    }
    assert len(payload["external_verification_needs"]) == 2
    assert len(payload["input_set_lineage"]) == 4
    assert payload["warnings"] == []
    assert asset.match_count == 2
    assert asset.warning_count == 0
