"""MCP callers cannot choose the LLM API key variable or base URL.

Over MCP these come from local configuration only: the default ``API_KEY``
variable and the server-side ``BASE_URL`` / ``OPENAI_BASE_URL`` environment.
CLI scripts and the Python API keep their explicit options.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

PLACEHOLDER = "placeholder-value-not-a-real-key"
LOCAL_BASE_URL = "https://local-llm.example.test/v1"
OTHER_BASE_URL = "https://elsewhere.example.test/v1"
OTHER_KEY_ENV = "GITHUB_TOKEN"


def _call_tool(name: str, arguments: dict[str, object]) -> dict[str, object]:
    from corpus_ingest_core import mcp_server

    result = asyncio.run(mcp_server.mcp.call_tool(name, arguments))
    assert isinstance(result, tuple)
    return result[1]


@pytest.fixture
def provider_spy(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, object]]]:
    """Record every route by which an MCP call could reach provider construction."""

    from corpus_ingest_core import (
        corpus_episode_completion_workflow_runner,
        research_workflow,
        semantic_summarizer,
        stock_lens_synthesis,
    )

    calls: list[tuple[str, dict[str, object]]] = []

    def recorder(label: str):
        def record(*args: object, **kwargs: object) -> None:
            calls.append((label, kwargs))
            raise AssertionError(f"{label} must not run")

        return record

    monkeypatch.setattr(semantic_summarizer, "create_provider", recorder("semantic create_provider"))
    monkeypatch.setattr(stock_lens_synthesis, "create_provider", recorder("synthesis create_provider"))
    monkeypatch.setattr(semantic_summarizer, "semantic_summarize_episode", recorder("semantic core"))
    monkeypatch.setattr(research_workflow, "run_research_workflow", recorder("research core"))
    monkeypatch.setattr(
        corpus_episode_completion_workflow_runner,
        "run_corpus_episode_completion_workflow",
        recorder("completion core"),
    )
    monkeypatch.setenv(OTHER_KEY_ENV, PLACEHOLDER)
    return calls


def _ack() -> str:
    from corpus_ingest_core.mcp_runtime import SEMANTIC_API_COST_ACK

    return SEMANTIC_API_COST_ACK


_SEMANTIC_BASE = {"podcast_id": "gooaye", "episode_ref": "EP672"}
_RESEARCH_BASE = {
    "podcast_id": "gooaye",
    "episode_ref": "EP672",
    "stock_query": "台積電",
    "include_semantic_summary": True,
    "include_stock_lens_synthesis": True,
}
_COMPLETION_CONFIRMED = {"podcast_id": "gooaye", "episode_ref": "EP672", "action": "semantic_summary"}
_COMPLETION_PREVIEW = {"podcast_id": "gooaye", "episode_ref": "latest", "action": "next"}

_OVERRIDE_CASES = [
    ("semantic_summarize_episode", _SEMANTIC_BASE, {"api_key_env": OTHER_KEY_ENV}),
    ("semantic_summarize_episode", _SEMANTIC_BASE, {"base_url": OTHER_BASE_URL}),
    ("run_research_workflow", _RESEARCH_BASE, {"semantic_api_key_env": OTHER_KEY_ENV}),
    ("run_research_workflow", _RESEARCH_BASE, {"semantic_base_url": OTHER_BASE_URL}),
    ("run_research_workflow", _RESEARCH_BASE, {"synthesis_api_key_env": OTHER_KEY_ENV}),
    ("run_research_workflow", _RESEARCH_BASE, {"synthesis_base_url": OTHER_BASE_URL}),
    ("run_corpus_episode_completion_workflow", None, {"semantic_api_key_env": OTHER_KEY_ENV}),
    ("run_corpus_episode_completion_workflow", None, {"semantic_base_url": OTHER_BASE_URL}),
]


@pytest.mark.parametrize("confirm", [True, False], ids=["confirmed", "preview"])
@pytest.mark.parametrize(
    ("tool_name", "base_arguments", "override"),
    _OVERRIDE_CASES,
    ids=[f"{name}-{next(iter(override))}" for name, _base, override in _OVERRIDE_CASES],
)
def test_mcp_tool_refuses_a_caller_chosen_key_variable_or_base_url(
    provider_spy, tool_name, base_arguments, override, confirm
):
    if base_arguments is None:
        base_arguments = _COMPLETION_CONFIRMED if confirm else _COMPLETION_PREVIEW
    arguments: dict[str, object] = {**base_arguments, **override, "confirm": confirm}
    if confirm:
        arguments["api_cost_ack"] = _ack()

    response = _call_tool(tool_name, arguments)

    assert response["ok"] is False
    assert provider_spy == []
    assert PLACEHOLDER not in str(response)
    assert OTHER_BASE_URL not in str(response)


# --- local configuration still decides ----------------------------------------


@pytest.fixture
def local_llm_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in ("BASE_URL", "OPENAI_BASE_URL", "MODEL", "OPENAI_MODEL", "API_KEY", OTHER_KEY_ENV):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("API_KEY", PLACEHOLDER)
    monkeypatch.setenv("BASE_URL", LOCAL_BASE_URL)
    monkeypatch.setenv("MODEL", "local-model")
    return monkeypatch


def _real_provider(*, provider: str, base_url: object, api_key_env: object):
    from corpus_ingest_core.llm_provider import create_provider

    assert base_url is None or isinstance(base_url, str)
    assert isinstance(api_key_env, str)
    return create_provider(provider, base_url=base_url, api_key_env=api_key_env, api_cost_ack=_ack())


def test_semantic_summarize_without_override_uses_api_key_and_local_base_url(local_llm_env):
    from corpus_ingest_core import semantic_summarizer
    from corpus_ingest_core.models import SummaryAsset

    seen: dict[str, object] = {}

    def fake_core(**kwargs):
        provider = _real_provider(
            provider=kwargs["provider"], base_url=kwargs["base_url"], api_key_env=kwargs["api_key_env"]
        )
        seen.update(api_key_env=kwargs["api_key_env"], base_url=provider.base_url)
        seen["key_matches"] = provider.api_key == PLACEHOLDER
        return SummaryAsset(
            podcast_id=kwargs["podcast_id"],
            episode_ref=kwargs["episode_ref"],
            title="Semantic Summary",
            summary_path=Path("data/summaries/gooaye/EP672.semantic.md"),
            transcript_json_path=Path("data/transcripts/gooaye/EP672.json"),
            transcript_text_path=Path("data/transcripts/gooaye/EP672.txt"),
            segment_count=1,
            summary_mode="semantic-llm",
            generated=True,
        )

    local_llm_env.setattr(semantic_summarizer, "semantic_summarize_episode", fake_core)

    response = _call_tool("semantic_summarize_episode", {**_SEMANTIC_BASE, "confirm": True, "api_cost_ack": _ack()})

    assert response["ok"] is True
    assert seen == {"api_key_env": "API_KEY", "base_url": LOCAL_BASE_URL, "key_matches": True}
    assert PLACEHOLDER not in str(response)


def test_semantic_summarize_preview_reports_local_configuration(local_llm_env):
    from corpus_ingest_core import validator

    local_llm_env.setattr(
        validator,
        "validate_transcript",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("no transcript in this test")),
    )

    response = _call_tool("semantic_summarize_episode", {**_SEMANTIC_BASE, "confirm": False})

    assert response["ok"] is True
    assert response["inputs"]["api_key_env"] == "API_KEY"
    assert response["inputs"]["api_key_env_configured"] is True
    assert response["inputs"]["base_url_configured"] is True
    assert PLACEHOLDER not in str(response)
    assert LOCAL_BASE_URL not in str(response)


def test_research_workflow_without_override_uses_api_key_and_local_base_url(local_llm_env):
    from corpus_ingest_core import research_workflow

    seen: dict[str, object] = {}

    def fake_core(**kwargs):
        for stage in ("semantic", "synthesis"):
            provider = _real_provider(
                provider=kwargs[f"{stage}_provider"],
                base_url=kwargs[f"{stage}_base_url"],
                api_key_env=kwargs[f"{stage}_api_key_env"],
            )
            seen[stage] = (kwargs[f"{stage}_api_key_env"], provider.base_url, provider.api_key == PLACEHOLDER)
        return {"fake": "result"}

    local_llm_env.setattr(research_workflow, "run_research_workflow", fake_core)

    response = _call_tool("run_research_workflow", {**_RESEARCH_BASE, "confirm": True, "api_cost_ack": _ack()})

    assert response["ok"] is True
    assert seen == {
        "semantic": ("API_KEY", LOCAL_BASE_URL, True),
        "synthesis": ("API_KEY", LOCAL_BASE_URL, True),
    }


def test_completion_workflow_without_override_uses_api_key_and_local_base_url(local_llm_env):
    from corpus_ingest_core import corpus_episode_completion_workflow_runner as runner

    seen: dict[str, object] = {}

    def fake_core(**kwargs):
        provider = _real_provider(
            provider=kwargs["semantic_provider"],
            base_url=kwargs["semantic_base_url"],
            api_key_env=kwargs["semantic_api_key_env"],
        )
        seen.update(
            api_key_env=kwargs["semantic_api_key_env"],
            base_url=provider.base_url,
            key_matches=provider.api_key == PLACEHOLDER,
        )
        return SimpleNamespace(selected_action="semantic_summary", rows=[])

    local_llm_env.setattr(runner, "run_corpus_episode_completion_workflow", fake_core)
    local_llm_env.setattr(runner, "result_to_dict", lambda value: {"selected_action": value.selected_action})

    response = _call_tool(
        "run_corpus_episode_completion_workflow",
        {**_COMPLETION_CONFIRMED, "confirm": True, "api_cost_ack": _ack()},
    )

    assert response == {"ok": True, "data": {"selected_action": "semantic_summary"}}
    assert seen == {"api_key_env": "API_KEY", "base_url": LOCAL_BASE_URL, "key_matches": True}


@pytest.mark.parametrize(
    ("tool_name", "arguments"),
    [
        ("semantic_summarize_episode", {**_SEMANTIC_BASE, "api_key_env": "API_KEY", "base_url": None}),
        (
            "run_research_workflow",
            {
                **_RESEARCH_BASE,
                "semantic_api_key_env": "API_KEY",
                "semantic_base_url": None,
                "synthesis_api_key_env": "API_KEY",
                "synthesis_base_url": None,
            },
        ),
    ],
)
def test_mcp_tool_accepts_the_default_values_spelled_out(local_llm_env, tool_name, arguments):
    """A client that sends the advertised defaults explicitly keeps working."""

    from corpus_ingest_core import research_workflow, validator

    local_llm_env.setattr(
        validator,
        "validate_transcript",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("no transcript in this test")),
    )
    local_llm_env.setattr(
        research_workflow,
        "run_research_workflow",
        lambda **_kwargs: SimpleNamespace(
            planned_writes=[],
            steps=[],
            requires_confirmation=True,
            workflow_status="planned",
            transcript_status="valid",
            planned_reads=[],
            external_api_steps=[],
            warnings=[],
            not_investment_advice=True,
            requires_api_cost_ack=True,
            required_acknowledgement=None,
        ),
    )

    response = _call_tool(tool_name, {**arguments, "confirm": False})

    assert response["ok"] is True


# --- CLI and Python API keep their explicit options ----------------------------


def test_python_api_still_honours_explicit_key_variable_and_base_url(local_llm_env):
    from corpus_ingest_core.llm_provider import create_provider

    local_llm_env.setenv("CUSTOM_LLM_KEY", PLACEHOLDER + "-custom")

    provider = create_provider(
        "openai-compatible",
        base_url="https://explicit.example.test/v1",
        api_key_env="CUSTOM_LLM_KEY",
        api_cost_ack=_ack(),
    )

    assert provider.base_url == "https://explicit.example.test/v1"
    assert provider.api_key == PLACEHOLDER + "-custom"


def test_completion_cli_still_forwards_explicit_key_variable_and_base_url(monkeypatch, capsys):
    from scripts import run_corpus_episode_completion_workflow as cli

    captured: dict[str, object] = {}

    def fake_core(podcast_id, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace()

    monkeypatch.setattr(cli, "run_corpus_episode_completion_workflow", fake_core)
    monkeypatch.setattr(cli, "result_to_dict", lambda _result: {"ok": True})

    exit_code = cli.main(
        [
            "--podcast",
            "gooaye",
            "--semantic-base-url",
            "https://explicit.example.test/v1",
            "--semantic-api-key-env",
            "CUSTOM_LLM_KEY",
        ]
    )

    assert exit_code == 0
    assert captured["semantic_base_url"] == "https://explicit.example.test/v1"
    assert captured["semantic_api_key_env"] == "CUSTOM_LLM_KEY"
    capsys.readouterr()
