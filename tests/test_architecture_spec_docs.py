from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_operator_docs_use_working_llm_profile_not_unavailable_gb10():
    paths = [
        DOCS / "api.md",
        DOCS / "research-llm-smoke.md",
    ]
    for path in paths:
        text = _read(path)
        assert "--llm-profile pro4500" in text
        assert "--llm-profile gb10" not in text


def test_014_stabilization_docs_define_strict_zero_file_dry_run():
    assert "zero-file" in _read(DOCS / "api.md")


def test_015_semantic_remediation_docs_contract():
    readme = (ROOT / "docs" / "api.md").read_text(encoding="utf-8")

    assert "run_corpus_semantic_remediation" in readme
    assert "run_corpus_semantic_remediation.py" in readme
    assert "strict zero-file" in readme
    assert "semantic_summary" in readme
    assert "semantic_review" in readme
    assert "corpus-semantic-remediation-run.json" in readme


def test_016_completion_workflow_docs_and_agent_surface_contract():
    readme = _read(DOCS / "api.md")
    mcp_usage = _read(DOCS / "mcp-usage.md")

    assert "run_corpus_episode_completion_workflow" in readme
    assert "run_corpus_episode_completion_workflow.py" in readme
    assert "corpus-episode-completion-workflow-run.json" in readme
    assert "strict zero-file" in readme
    assert "run_corpus_episode_completion_workflow" in mcp_usage
    assert "corpus-episode-completion" in mcp_usage


def test_017_latest_episode_deterministic_workflow_docs_and_agent_surface_contract():
    skill = _read(ROOT / ".agents" / "skills" / "corpus-latest-episode-processing" / "SKILL.md")
    readme = _read(DOCS / "api.md")
    mcp_usage = _read(DOCS / "mcp-usage.md")

    assert "run_corpus_latest_episode_deterministic_workflow" in readme
    assert "run_corpus_latest_episode_deterministic_workflow.py" in readme
    assert "run_corpus_latest_episode_deterministic_workflow" in mcp_usage
    assert "corpus-latest-episode-processing" in mcp_usage
    for text in (
        readme,
        mcp_usage,
    ):
        assert "SPEC 017 is Implemented" in text
    assert "Acknowledge once that the explicit natural-language request is a one-time execution authorization" in skill
    assert "Call `run_corpus_latest_episode_deterministic_workflow` exactly once with `confirm=true`" in skill
    assert "Report the metadata-only result once and stop" in skill
    assert "Do not call with `confirm=false` before the confirmed call" in skill
    assert "Do not call this tool more than once" in skill
    assert "Do not call with `confirm=true`" not in skill


def test_018_verified_research_report_docs_and_agent_surface_contract():
    readme = _read(DOCS / "api.md")
    mcp_usage = _read(DOCS / "mcp-usage.md")

    assert "run_latest_episode_verified_research_report_workflow" in readme
    assert "run_latest_episode_verified_research_report_workflow.py" in readme
    assert "run_latest_episode_verified_research_report_workflow" in mcp_usage
    assert "latest-episode-verified-research-report" in mcp_usage
    assert "run_episode_verified_research_report_workflow" in readme


def test_readme_lists_current_corpus_workflow_surfaces_in_their_sections():
    # The full surface listing moved out of README.md into docs/api.md, so the
    # README could become a human-facing introduction. The invariant is
    # unchanged: each corpus workflow surface must appear in the section that
    # documents that kind of surface, not just somewhere in the file.
    api = _read(DOCS / "api.md")
    directory_section = api.split("## CLI reference", 1)[1].split("## MCP tool registry", 1)[0]
    core_block = api.split("## Core function reference", 1)[1].split("```python", 1)[1].split("```", 1)[0]
    output_section = api.split("## Output paths", 1)[1].split("## CLI reference", 1)[0]
    mcp_section = api.split("## MCP tool registry", 1)[1]

    for script in [
        "run_corpus_episode_completion_workflow.py",
        "run_corpus_latest_episode_deterministic_workflow.py",
    ]:
        assert script in directory_section

    for function in [
        "run_corpus_semantic_remediation(",
        "run_corpus_episode_completion_workflow(",
        "run_corpus_latest_episode_deterministic_workflow(",
    ]:
        assert function in core_block

    for report in [
        "corpus-episode-completion-workflow-run.json",
        "corpus-episode-completion-workflow-run.md",
        "corpus-latest-episode-deterministic-workflow-run.json",
        "corpus-latest-episode-deterministic-workflow-run.md",
    ]:
        assert report in output_section

    for tool in [
        "run_corpus_episode_completion_workflow",
        "run_corpus_latest_episode_deterministic_workflow",
    ]:
        assert f"- `{tool}`" in mcp_section
