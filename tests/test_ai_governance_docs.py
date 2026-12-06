"""Guards that the human-controlled MCP and skill boundaries stay documented."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_016_docs_preserve_human_controlled_mcp_and_skill_boundaries():
    codex_setup = _read(DOCS / "codex-mcp-setup.md")
    readiness = _read(DOCS / "mcp-readiness.md")
    tool_eval = _read(DOCS / "mcp-tool-use-eval.md")
    prompts = _read(DOCS / "mcp-eval-prompts.md")

    assert "run_corpus_episode_completion_workflow" in codex_setup
    assert "corpus-episode-completion" in codex_setup
    assert "exact 13" in readiness
    assert "corpus-episode-completion" in readiness
    assert "run_corpus_episode_completion_workflow" in tool_eval
    assert "run_corpus_episode_completion_workflow" in prompts
    assert "confirm=false" in prompts
