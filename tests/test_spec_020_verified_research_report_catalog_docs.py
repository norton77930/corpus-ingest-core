"""Documentation contract for implemented SPEC 020 catalog surfaces."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_spec_020_user_docs_and_setup_align_with_the_current_catalog_contract() -> None:
    readme = (ROOT / "docs" / "api.md").read_text(encoding="utf-8")
    usage = (ROOT / "docs" / "mcp-usage.md").read_text(encoding="utf-8")
    setup_docs = "\n".join(
        (ROOT / "docs" / filename).read_text(encoding="utf-8")
        for filename in ("claude-mcp-setup.md", "codex-mcp-setup.md")
    )

    for text in (readme, usage, setup_docs):
        assert "query_verified_research_report_catalog" in text
        assert "17" in text

    for text in (readme, usage):
        assert "query_verified_research_report_catalog.py" in text
        assert "source_currentness_status=not_evaluated" in text
        assert "no raw manifest" in text
        assert "no DB/FTS/vector/cache" in text
        assert "no RSS/HTTP/LLM/.env/download/transcription/remediation" in text
        assert "no latest selector" in text
        assert 'search "EP672" --podcast-id gooaye' in text
        assert 'search "台積電"' not in text
