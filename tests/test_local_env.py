from __future__ import annotations

import os

import pytest


def test_load_local_env_loads_simple_values(monkeypatch, tmp_path):
    from corpus_ingest_core.local_env import load_local_env

    env_path = tmp_path / ".env"
    env_path.write_text(
        "API_KEY=secret-value\nMODEL=GB10\nBASE_URL=https://api.example.com/v1\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("MODEL", raising=False)
    monkeypatch.delenv("BASE_URL", raising=False)

    result = load_local_env(env_path)

    assert result.loaded is True
    assert result.path == env_path
    assert result.loaded_env_var_names == ["API_KEY", "MODEL", "BASE_URL"]
    assert os.environ["API_KEY"] == "secret-value"
    assert os.environ["MODEL"] == "GB10"
    assert os.environ["BASE_URL"] == "https://api.example.com/v1"


def test_load_local_env_supports_comments_quotes_and_export(monkeypatch, tmp_path):
    from corpus_ingest_core.local_env import load_local_env

    env_path = tmp_path / ".env"
    env_path.write_text(
        """
# local LLM config
export API_KEY='secret-value'
MODEL="GB10"

BASE_URL=https://api.example.com/v1
""".strip(),
        encoding="utf-8",
    )
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("MODEL", raising=False)
    monkeypatch.delenv("BASE_URL", raising=False)

    result = load_local_env(env_path)

    assert result.loaded is True
    assert result.loaded_env_var_names == ["API_KEY", "MODEL", "BASE_URL"]
    assert os.environ["API_KEY"] == "secret-value"
    assert os.environ["MODEL"] == "GB10"


def test_load_local_env_ignores_utf8_bom_on_first_line(monkeypatch, tmp_path):
    from corpus_ingest_core.local_env import load_local_env

    env_path = tmp_path / ".env"
    env_path.write_bytes(b"\xef\xbb\xbfAPI_KEY=secret-value\nMODEL=GB10\n")
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("MODEL", raising=False)

    result = load_local_env(env_path)

    assert result.loaded_env_var_names == ["API_KEY", "MODEL"]
    assert os.environ["API_KEY"] == "secret-value"


def test_load_local_env_missing_file_is_not_failure(tmp_path):
    from corpus_ingest_core.local_env import load_local_env

    result = load_local_env(tmp_path / ".env")

    assert result.loaded is False
    assert result.loaded_env_var_names == []


def test_load_local_env_does_not_overwrite_existing_env(monkeypatch, tmp_path):
    from corpus_ingest_core.local_env import load_local_env

    env_path = tmp_path / ".env"
    env_path.write_text("API_KEY=file-secret\nMODEL=GB10\n", encoding="utf-8")
    monkeypatch.setenv("API_KEY", "session-secret")
    monkeypatch.delenv("MODEL", raising=False)

    result = load_local_env(env_path)

    assert os.environ["API_KEY"] == "session-secret"
    assert os.environ["MODEL"] == "GB10"
    assert result.loaded_env_var_names == ["MODEL"]
    assert result.skipped_env_var_names == ["API_KEY"]


def test_load_local_env_rejects_malformed_line_without_secret_value(tmp_path):
    from corpus_ingest_core.errors import LLMProviderConfigError
    from corpus_ingest_core.local_env import load_local_env

    env_path = tmp_path / ".env"
    env_path.write_text("API_KEY=secret-value\nnot a valid line\n", encoding="utf-8")

    with pytest.raises(LLMProviderConfigError) as exc_info:
        load_local_env(env_path)

    message = str(exc_info.value)
    assert "line 2" in message
    assert "secret-value" not in message


def test_local_env_result_metadata_does_not_include_secret_values(monkeypatch, tmp_path):
    from corpus_ingest_core.local_env import load_local_env, local_env_metadata

    env_path = tmp_path / ".env"
    env_path.write_text("API_KEY=secret-value\nMODEL=GB10\n", encoding="utf-8")
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("MODEL", raising=False)

    metadata = local_env_metadata(load_local_env(env_path))

    assert metadata == {
        "env_file_loaded": True,
        "env_file_path": str(env_path),
        "loaded_env_var_names": ["API_KEY", "MODEL"],
        "skipped_env_var_names": [],
    }
    assert "secret-value" not in str(metadata)


def test_load_local_env_unless_disabled_loads_the_file_by_default(monkeypatch, tmp_path):
    from corpus_ingest_core.local_env import load_local_env_unless_disabled

    env_path = tmp_path / "dummy.env"
    env_path.write_text("DUMMY_ONE=dummy-value\n", encoding="utf-8")
    # setenv-then-delenv makes monkeypatch remove the variable again at teardown.
    monkeypatch.setenv("DUMMY_ONE", "placeholder")
    monkeypatch.delenv("DUMMY_ONE")

    result = load_local_env_unless_disabled(env_path, disabled=False)

    assert result.loaded is True
    assert result.path == env_path
    assert result.loaded_env_var_names == ["DUMMY_ONE"]
    assert os.environ["DUMMY_ONE"] == "dummy-value"


def test_load_local_env_unless_disabled_returns_empty_result_without_reading(monkeypatch, tmp_path):
    from corpus_ingest_core.local_env import load_local_env_unless_disabled

    env_path = tmp_path / "dummy.env"
    env_path.write_text("DUMMY_TWO=dummy-value\n", encoding="utf-8")
    monkeypatch.delenv("DUMMY_TWO", raising=False)

    result = load_local_env_unless_disabled(str(env_path), disabled=True)

    assert result.loaded is False
    assert result.path == env_path
    assert result.loaded_env_var_names == []
    assert result.skipped_env_var_names == []
    assert "DUMMY_TWO" not in os.environ
