from __future__ import annotations

import argparse
import asyncio
import inspect
import json
import platform
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from corpus_ingest_core import storage
from corpus_ingest_core.errors import PodcastIngestCoreError
from corpus_ingest_core.search import search_mentions, search_transcripts

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = PROJECT_ROOT / "scripts" / "run_mcp_server.py"
DEFAULT_QUERY = "台積電"
COMPLETION_TOOL_NAME = "run_corpus_episode_completion_workflow"
COMPLETION_SKILL_PATH = PROJECT_ROOT / ".agents" / "skills" / "corpus-episode-completion" / "SKILL.md"
LATEST_DETERMINISTIC_TOOL_NAME = "run_corpus_latest_episode_deterministic_workflow"
LATEST_DETERMINISTIC_SKILL_PATH = PROJECT_ROOT / ".agents" / "skills" / "corpus-latest-episode-processing" / "SKILL.md"
VERIFIED_RESEARCH_REPORT_TOOL_NAME = "run_latest_episode_verified_research_report_workflow"
VERIFIED_RESEARCH_REPORT_SKILL_PATH = (
    PROJECT_ROOT / ".agents" / "skills" / "latest-episode-verified-research-report" / "SKILL.md"
)
EPISODE_VERIFIED_RESEARCH_REPORT_TOOL_NAME = "run_episode_verified_research_report_workflow"
EPISODE_VERIFIED_RESEARCH_REPORT_SKILL_PATH = (
    PROJECT_ROOT / ".agents" / "skills" / "episode-verified-research-report" / "SKILL.md"
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate local MCP server setup readiness.")
    parser.add_argument("--podcast", default="gooaye", help="Podcast ID (default: gooaye).")
    parser.add_argument("--query", default=DEFAULT_QUERY, help="Search smoke query.")
    return parser.parse_args(argv)


def run_validation(podcast_id: str = "gooaye", query: str = DEFAULT_QUERY) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []
    next_steps = [
        "Configure Codex ~/.codex/config.toml with the stdio server command.",
        "Run /mcp in Codex TUI to confirm the server is active.",
        "For Claude-style clients, configure a stdio MCP server pointing to scripts/run_mcp_server.py.",
    ]

    _add_check(
        checks,
        "python_version",
        sys.version_info >= (3, 11),
        version=platform.python_version(),
    )

    mcp_server = None
    try:
        import corpus_ingest_core  # noqa: F401

        _add_check(checks, "package_import", True)
    except Exception as exc:
        _add_check(checks, "package_import", False, message=str(exc))

    try:
        from corpus_ingest_core import mcp_server as imported_mcp_server

        mcp_server = imported_mcp_server
        _add_check(checks, "mcp_server_import", True)
    except Exception as exc:
        _add_check(checks, "mcp_server_import", False, message=str(exc))

    if mcp_server is not None:
        server_name = getattr(getattr(mcp_server, "mcp", None), "name", None)
        _add_check(
            checks,
            "mcp_server_object",
            server_name == "corpus-ingest-core",
            server_name=server_name,
        )
    else:
        _add_check(checks, "mcp_server_object", False, message="mcp_server import failed.")

    _add_check(
        checks,
        "run_mcp_server_exists",
        RUNNER_PATH.exists(),
        path=str(RUNNER_PATH),
    )

    cache_path = storage.cache_db_path()
    cache_exists = cache_path.exists()
    _add_check(checks, "cache_db_exists", cache_exists, path=str(cache_path))
    if not cache_exists:
        warnings.append(
            f"Run python scripts/rebuild_cache.py --podcast {podcast_id} --force before using search tools."
        )
    else:
        _check_search_tools(checks, warnings, podcast_id=podcast_id, query=query)

    if mcp_server is not None:
        _check_mcp_guards(checks, mcp_server, podcast_id=podcast_id)
        _check_completion_surface(checks, mcp_server)
    else:
        _add_check(checks, "side_effect_dry_run_protection", False, message="mcp_server import failed.")
        _add_check(checks, "semantic_ack_guard", False, message="mcp_server import failed.")
        _add_check(checks, "completion_tool_registry", False, message="mcp_server import failed.")
        _add_check(checks, "source_revalidation_tool_registry", False, message="mcp_server import failed.")
        _add_check(checks, "completion_skill_metadata", False, message="mcp_server import failed.")
        _add_check(
            checks,
            "completion_confirmed_next_guard",
            False,
            message="mcp_server import failed.",
        )
        _add_check(
            checks,
            "verified_research_report_skill_metadata",
            False,
            message="mcp_server import failed.",
        )
        _add_check(
            checks,
            "verified_research_report_confirmed_guard",
            False,
            message="mcp_server import failed.",
        )

    ok = all(check["ok"] for check in checks)
    return {
        "ok": ok,
        "checks": checks,
        "warnings": warnings,
        "next_steps": next_steps,
    }


def main() -> None:
    args = parse_args()
    payload = run_validation(podcast_id=args.podcast, query=args.query)
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _check_search_tools(
    checks: list[dict[str, Any]],
    warnings: list[str],
    *,
    podcast_id: str,
    query: str,
) -> None:
    try:
        transcript_results = search_transcripts(
            query,
            podcast_id=podcast_id,
            limit=5,
            search_mode="auto",
        )
        _add_check(
            checks,
            "search_transcripts",
            bool(transcript_results),
            result_count=len(transcript_results),
        )
        if not transcript_results:
            warnings.append(f"Transcript search returned no results for query: {query}")
    except PodcastIngestCoreError as exc:
        _add_check(checks, "search_transcripts", False, message=str(exc))
    except Exception as exc:
        _add_check(checks, "search_transcripts", False, message=str(exc))

    try:
        mention_results = search_mentions(query, podcast_id=podcast_id, limit=5)
        _add_check(
            checks,
            "search_mentions",
            bool(mention_results),
            result_count=len(mention_results),
        )
        if not mention_results:
            warnings.append(f"Mention search returned no results for query: {query}")
    except PodcastIngestCoreError as exc:
        _add_check(checks, "search_mentions", False, message=str(exc))
    except Exception as exc:
        _add_check(checks, "search_mentions", False, message=str(exc))


def _check_mcp_guards(checks: list[dict[str, Any]], mcp_server, *, podcast_id: str) -> None:
    try:
        dry_run = mcp_server.transcribe_episode(
            podcast_id=podcast_id,
            episode_ref="latest",
            confirm=False,
        )
        _add_check(
            checks,
            "side_effect_dry_run_protection",
            dry_run.get("ok") is True and dry_run.get("dry_run") is True,
            tool="transcribe_episode",
        )
    except Exception as exc:
        _add_check(checks, "side_effect_dry_run_protection", False, message=str(exc))

    try:
        rejected = mcp_server.semantic_summarize_episode(
            podcast_id=podcast_id,
            episode_ref="latest",
            confirm=True,
            api_cost_ack="",
        )
        _add_check(
            checks,
            "semantic_ack_guard",
            rejected.get("ok") is False and rejected.get("error_type") == "ValueError",
            tool="semantic_summarize_episode",
        )
    except Exception as exc:
        _add_check(checks, "semantic_ack_guard", False, message=str(exc))


def _check_completion_surface(checks: list[dict[str, Any]], mcp_server) -> None:
    """Check only locally discoverable 016 agent-surface safety boundaries."""

    try:
        tools = asyncio.run(mcp_server.mcp.list_tools())
        tool_names = {tool.name for tool in tools}
        _add_check(
            checks,
            "completion_tool_registry",
            len(tool_names) == 35
            and "generate_study_guide_bundle" in tool_names
            and "suggest_learning_workflow_next_step" in tool_names
            and "inspect_workflow_derivation_lineage" in tool_names
            and "inspect_study_guide_lineage" in tool_names
            and "inspect_learning_bundle_recovery" in tool_names
            and "inspect_learning_workflow_status" in tool_names
            and "advance_learning_workflow" in tool_names
            and "prepare_learning_source" in tool_names
            and "inspect_source_preparation_job" in tool_names
            and "query_source_content" in tool_names
            and "generate_stock_lens_report" in tool_names
            and "query_verified_research_report_catalog" in tool_names
            and "revalidate_verified_research_report_sources" in tool_names
            and COMPLETION_TOOL_NAME in tool_names
            and LATEST_DETERMINISTIC_TOOL_NAME in tool_names
            and VERIFIED_RESEARCH_REPORT_TOOL_NAME in tool_names
            and EPISODE_VERIFIED_RESEARCH_REPORT_TOOL_NAME in tool_names,
            tool_count=len(tool_names),
            tool=EPISODE_VERIFIED_RESEARCH_REPORT_TOOL_NAME,
        )
    except Exception:
        _add_check(
            checks,
            "completion_tool_registry",
            False,
            message="completion tool registry discovery failed.",
        )

    try:
        signature = inspect.signature(mcp_server.revalidate_verified_research_report_sources)
        missing_root = mcp_server.revalidate_verified_research_report_sources(
            "setup-validator-missing-root", "EP1", "a" * 64
        )
        _add_check(
            checks,
            "source_revalidation_tool_registry",
            list(signature.parameters) == ["podcast_id", "episode_ref", "source_digest"]
            and missing_root.get("ok") is True
            and set(missing_root) == {"ok", "data"},
            tool="revalidate_verified_research_report_sources",
        )
    except Exception:
        _add_check(
            checks,
            "source_revalidation_tool_registry",
            False,
            message="source revalidation tool check failed.",
        )

    try:
        skill_text = COMPLETION_SKILL_PATH.read_text(encoding="utf-8")
        _add_check(
            checks,
            "completion_skill_metadata",
            _has_completion_skill_metadata(skill_text),
            path=str(COMPLETION_SKILL_PATH),
        )
    except OSError:
        _add_check(
            checks,
            "completion_skill_metadata",
            False,
            message="completion skill metadata is unavailable.",
        )

    try:
        skill_text = LATEST_DETERMINISTIC_SKILL_PATH.read_text(encoding="utf-8")
        _add_check(
            checks,
            "latest_deterministic_skill_metadata",
            _has_latest_deterministic_skill_metadata(skill_text),
            path=str(LATEST_DETERMINISTIC_SKILL_PATH),
        )
    except OSError:
        _add_check(
            checks,
            "latest_deterministic_skill_metadata",
            False,
            message="latest deterministic skill metadata is unavailable.",
        )

    try:
        rejected = mcp_server.run_corpus_episode_completion_workflow(
            podcast_id="unsafe/podcast",
            episode_ref="latest",
            action="next",
            confirm=True,
        )
        _add_check(
            checks,
            "completion_confirmed_next_guard",
            rejected.get("ok") is False
            and rejected.get("error_type") == "CorpusEpisodeCompletionWorkflowRunnerFailedError",
            tool=COMPLETION_TOOL_NAME,
        )
    except Exception:
        _add_check(
            checks,
            "completion_confirmed_next_guard",
            False,
            message="completion confirmed-next guard failed.",
        )

    try:
        skill_text = VERIFIED_RESEARCH_REPORT_SKILL_PATH.read_text(encoding="utf-8")
        _add_check(
            checks,
            "verified_research_report_skill_metadata",
            _has_verified_research_report_skill_metadata(skill_text),
            path=str(VERIFIED_RESEARCH_REPORT_SKILL_PATH),
        )
    except OSError:
        _add_check(
            checks,
            "verified_research_report_skill_metadata",
            False,
            message="verified research report skill metadata is unavailable.",
        )

    try:
        skill_text = EPISODE_VERIFIED_RESEARCH_REPORT_SKILL_PATH.read_text(encoding="utf-8")
        _add_check(
            checks,
            "episode_verified_research_report_skill_metadata",
            _has_episode_verified_research_report_skill_metadata(skill_text),
            path=str(EPISODE_VERIFIED_RESEARCH_REPORT_SKILL_PATH),
        )
    except OSError:
        _add_check(
            checks,
            "episode_verified_research_report_skill_metadata",
            False,
            message="episode verified research report skill metadata is unavailable.",
        )

    try:
        rejected = mcp_server.run_latest_episode_verified_research_report_workflow(
            podcast_id="unsafe/podcast",
            confirm=True,
            expected_episode_ref=None,
            api_cost_ack="",
        )
        _add_check(
            checks,
            "verified_research_report_confirmed_guard",
            rejected.get("ok") is False
            and rejected.get("error_type") == "LatestEpisodeVerifiedResearchReportWorkflowRunnerFailedError",
            tool=VERIFIED_RESEARCH_REPORT_TOOL_NAME,
        )
    except Exception:
        _add_check(
            checks,
            "verified_research_report_confirmed_guard",
            False,
            message="verified research report confirmed guard failed.",
        )


def _has_completion_skill_metadata(skill_text: str) -> bool:
    lines = skill_text.splitlines()
    return (
        len(lines) >= 4
        and lines[0] == "---"
        and lines[1] == "name: corpus-episode-completion"
        and lines[2]
        in {
            "description: Safely preview and advance one podcast episode by one explicit MCP-managed action with human approval.",
            'description: "Use for one approved podcast episode completion step."',
        }
        and lines[3] == "---"
    )


def _has_latest_deterministic_skill_metadata(skill_text: str) -> bool:
    lines = skill_text.splitlines()
    return (
        len(lines) >= 4
        and lines[0] == "---"
        and lines[1] == "name: corpus-latest-episode-processing"
        and lines[2]
        in {
            "description: Process one configured podcast's latest deterministic workflow once with confirmed MCP execution after an explicit request.",
            'description: "Use to run one latest episode workflow once after approval."',
        }
        and lines[3] == "---"
    )


def _has_verified_research_report_skill_metadata(skill_text: str) -> bool:
    lines = skill_text.splitlines()
    return (
        len(lines) >= 4
        and lines[0] == "---"
        and lines[1] == "name: latest-episode-verified-research-report"
        and lines[2]
        in {
            "description: Preview and, after explicit episode-scoped approval plus exact acknowledgement, complete one latest verified research report workflow through one MCP call.",
            'description: "Use to preview/complete the latest verified episode report."',
        }
        and lines[3] == "---"
    )


def _has_episode_verified_research_report_skill_metadata(skill_text: str) -> bool:
    lines = skill_text.splitlines()
    return (
        len(lines) >= 4
        and lines[0] == "---"
        and lines[1] == "name: episode-verified-research-report"
        and lines[2]
        in {
            "description: Preview and, after explicit episode_ref approval, publish one verified research report for a named episode through one MCP call (assemble/publish only; no api_cost_ack).",
            'description: "Use to preview/publish a named episode\'s verified report."',
        }
        and lines[3] == "---"
    )


def _add_check(
    checks: list[dict[str, Any]],
    name: str,
    ok: bool,
    **metadata: Any,
) -> None:
    check = {"name": name, "ok": bool(ok)}
    check.update(metadata)
    checks.append(check)


if __name__ == "__main__":
    main()
