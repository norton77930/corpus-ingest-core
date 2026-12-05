"""One default LLM API key environment variable name: ``API_KEY``.

Owner decision 2026-12-05 ("approach A"): every LLM entry point defaults to
reading the key from ``API_KEY``, with no fallback to ``OPENAI_API_KEY``. A name
passed explicitly (``api_key_env=`` / ``--api-key-env`` / a profile's
``api_key_env``) is still honoured for any variable, ``OPENAI_API_KEY``
included.

Only variable names appear here; the values are inert placeholders and no
network call is made.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CONSTANT_MODULE = ROOT / "src" / "corpus_ingest_core" / "local_env_names.py"
OLD_DEFAULT = "OPENAI_API_KEY"
NEW_DEFAULT = "API_KEY"
PLACEHOLDER = "test-key"


def _app_python_files() -> list[Path]:
    core_dir = ROOT / "src" / "corpus_ingest_core"
    scripts_dir = ROOT / "scripts"
    return sorted(core_dir.glob("*.py")) + sorted(scripts_dir.glob("*.py"))


def _string_literal_offenders(value: str, *, allowed: set[Path]) -> list[str]:
    """Every ``"<value>"`` string constant in ``src/`` and ``scripts/``.

    An exact string constant is how a name becomes a default: a parameter
    default, an argparse ``default=``, an ``x or "..."`` fallback, a returned
    routing pair. Prose that merely mentions the name inside a docstring or a
    comment is tolerated, because it is not an exact constant.
    """

    offenders = []
    for path in _app_python_files():
        if path in allowed:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and node.value == value:
                offenders.append(f"{path.relative_to(ROOT).as_posix()}:{node.lineno}")
    return offenders


def test_default_api_key_env_constant_is_api_key():
    from corpus_ingest_core.local_env_names import DEFAULT_API_KEY_ENV_NAME

    assert DEFAULT_API_KEY_ENV_NAME == NEW_DEFAULT


def test_no_openai_api_key_literal_in_src_or_scripts():
    offenders = _string_literal_offenders(OLD_DEFAULT, allowed=set())

    assert not offenders, (
        f"{OLD_DEFAULT!r} must not be a default; use local_env_names.DEFAULT_API_KEY_ENV_NAME "
        f"and let callers pass {OLD_DEFAULT!r} explicitly: {offenders}"
    )


def test_api_key_default_literal_lives_only_in_the_constant_module():
    offenders = _string_literal_offenders(NEW_DEFAULT, allowed={CONSTANT_MODULE})

    assert not offenders, f"refer to local_env_names.DEFAULT_API_KEY_ENV_NAME instead of {NEW_DEFAULT!r}: {offenders}"


@pytest.fixture
def no_key_env(monkeypatch):
    monkeypatch.delenv(NEW_DEFAULT, raising=False)
    monkeypatch.delenv(OLD_DEFAULT, raising=False)
    return monkeypatch


# --- Provider seam ------------------------------------------------------------


def _create(**kwargs):
    from corpus_ingest_core.llm_provider import SEMANTIC_API_COST_ACK, create_provider

    return create_provider(
        "openai-compatible",
        model="test-model",
        api_cost_ack=SEMANTIC_API_COST_ACK,
        **kwargs,
    )


def test_provider_reads_api_key_by_default(no_key_env):
    no_key_env.setenv(NEW_DEFAULT, PLACEHOLDER)

    provider = _create()

    assert provider.api_key == PLACEHOLDER


def test_provider_does_not_fall_back_to_openai_api_key(no_key_env):
    from corpus_ingest_core.errors import LLMProviderConfigError

    no_key_env.setenv(OLD_DEFAULT, PLACEHOLDER)

    with pytest.raises(LLMProviderConfigError) as excinfo:
        _create()

    assert str(excinfo.value) == f"Missing LLM API key environment variable: {NEW_DEFAULT}"
    assert PLACEHOLDER not in str(excinfo.value)


def test_provider_honours_an_explicit_openai_api_key_name(no_key_env):
    no_key_env.setenv(OLD_DEFAULT, PLACEHOLDER)

    provider = _create(api_key_env=OLD_DEFAULT)

    assert provider.api_key == PLACEHOLDER


# --- Script entry point: run_corpus_semantic_remediation.py -------------------


def _run_remediation_cli(monkeypatch, *extra_args: str, confirm: bool = True):
    """Run the CLI; the fake core builds the real provider from the name it got."""

    from scripts import run_corpus_semantic_remediation as cli

    from corpus_ingest_core.errors import PodcastIngestCoreError
    from corpus_ingest_core.llm_provider import create_provider
    from corpus_ingest_core.semantic_summarizer import SEMANTIC_API_COST_ACK

    seen: dict[str, object] = {}

    def fake_core(podcast_id, **kwargs):
        seen["api_key_env"] = kwargs["api_key_env"]
        if kwargs["confirm"]:
            try:
                create_provider(
                    kwargs["provider"],
                    model="test-model",
                    api_key_env=kwargs["api_key_env"],
                    api_cost_ack=kwargs["api_cost_ack"],
                )
            except PodcastIngestCoreError as exc:
                seen["error"] = exc
                raise
        return "sentinel"

    # The CLI must not read the operator's .env here.
    monkeypatch.setattr(cli, "_load_local_env_from_args", lambda args: None)
    monkeypatch.setattr(cli, "run_corpus_semantic_remediation", fake_core)
    monkeypatch.setattr(cli, "result_to_dict", lambda result: {"ok": result == "sentinel"})
    argv = ["run_corpus_semantic_remediation.py", "--podcast", "gooaye", "--episode", "EP700", "--no-env-file"]
    if confirm:
        argv += ["--action", "semantic_summary", "--confirm", "--api-cost-ack", SEMANTIC_API_COST_ACK]
    monkeypatch.setattr(cli.sys, "argv", [*argv, *extra_args])

    exit_code = 0
    try:
        cli.main()
    except SystemExit as exc:
        exit_code = exc.code if isinstance(exc.code, int) else 1
    return exit_code, seen


def test_remediation_cli_dry_run_passes_api_key_by_default(no_key_env):
    exit_code, seen = _run_remediation_cli(no_key_env, confirm=False)

    assert exit_code == 0
    assert seen["api_key_env"] == NEW_DEFAULT


def test_remediation_cli_reads_api_key_by_default(no_key_env, capsys):
    no_key_env.setenv(NEW_DEFAULT, PLACEHOLDER)

    exit_code, seen = _run_remediation_cli(no_key_env)

    assert exit_code == 0
    assert seen["api_key_env"] == NEW_DEFAULT
    assert "error" not in seen
    assert PLACEHOLDER not in capsys.readouterr().out


def test_remediation_cli_does_not_fall_back_to_openai_api_key(no_key_env, capsys):
    no_key_env.setenv(OLD_DEFAULT, PLACEHOLDER)

    exit_code, seen = _run_remediation_cli(no_key_env)

    captured = capsys.readouterr()
    assert exit_code == 1
    assert seen["api_key_env"] == NEW_DEFAULT
    assert str(seen["error"]) == f"Missing LLM API key environment variable: {NEW_DEFAULT}"
    assert "LLMProviderConfigError" in captured.err
    assert PLACEHOLDER not in captured.out + captured.err


def test_remediation_cli_honours_an_explicit_openai_api_key_name(no_key_env, capsys):
    no_key_env.setenv(OLD_DEFAULT, PLACEHOLDER)

    exit_code, seen = _run_remediation_cli(no_key_env, "--api-key-env", OLD_DEFAULT)

    assert exit_code == 0
    assert seen["api_key_env"] == OLD_DEFAULT
    assert "error" not in seen
    assert PLACEHOLDER not in capsys.readouterr().out
