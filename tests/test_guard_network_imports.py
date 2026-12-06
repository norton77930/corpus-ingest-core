"""Network import allowlist for core (AGENTS.md bounded external data, ADR-0002).

Invariants protected:
- Only the modules in ``ALLOWED_NETWORK_IMPORTS`` import a network-capable
  library, and each imports exactly the listed ones. Lazy imports inside a
  function count too (the scan walks the whole AST).
- The allowlist only shrinks: an entry whose module stops importing a listed
  library fails as stale, so the list always describes the real network
  surface.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORE_DIR = ROOT / "src" / "corpus_ingest_core"

# A module matches when it equals an entry or is a submodule of it.
NETWORK_MODULES = frozenset(
    {
        "requests",
        "httpx",
        "urllib3",
        "urllib.request",
        "http.client",
        "http.server",
        "socket",
        "ssl",
        "aiohttp",
        "websockets",
        "ftplib",
        "smtplib",
        "xmlrpc.client",
        "yt_dlp",
        "feedparser",
        "openai",
        "anthropic",
        "huggingface_hub",
        "faster_whisper",  # WhisperModel downloads model weights on first use
        "mcp",  # ships stdio and HTTP transports, client and server
        "uvicorn",
        "starlette",
    }
)

# core module file -> (exact network modules it imports, reason). Shrink-only.
ALLOWED_NETWORK_IMPORTS: dict[str, tuple[frozenset[str], str]] = {
    "downloader.py": (frozenset({"requests"}), "downloads episode audio over HTTP"),
    "feed_reader.py": (frozenset({"feedparser"}), "fetches and parses the podcast RSS feed"),
    "learning_mcp_acceptance.py": (
        frozenset({"httpx", "mcp"}),
        "connects to a running MCP server over stdio or HTTP for acceptance checks",
    ),
    "llm_provider.py": (frozenset({"requests"}), "calls the OpenAI-compatible LLM API behind the cost ack"),
    "mcp_runtime.py": (frozenset({"mcp"}), "hosts the FastMCP server instance"),
    "transcriber.py": (frozenset({"faster_whisper"}), "loads Whisper models, which may download weights"),
    "video_acquire.py": (frozenset({"yt_dlp"}), "downloads X and YouTube video"),
}


def network_imports(source: str) -> set[str]:
    """Return the network-capable roots (as named in NETWORK_MODULES) a source imports."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            names = [node.module, *(f"{node.module}.{alias.name}" for alias in node.names)]
        else:
            continue
        for name in names:
            found |= {root for root in NETWORK_MODULES if name == root or name.startswith(root + ".")}
    return found


def _actual() -> dict[str, set[str]]:
    return {path.name: network_imports(path.read_text(encoding="utf-8")) for path in sorted(CORE_DIR.glob("*.py"))}


def test_only_allowlisted_core_modules_import_network_libraries():
    actual = _actual()
    assert len(actual) >= 50
    unexpected = {
        name: sorted(found) for name, found in actual.items() if found and name not in ALLOWED_NETWORK_IMPORTS
    }
    assert unexpected == {}, "a new network dependency in core needs a reviewed allowlist entry"


def test_allowlist_is_exact_and_not_stale():
    actual = _actual()
    for name, (expected, reason) in ALLOWED_NETWORK_IMPORTS.items():
        assert reason
        assert actual.get(name) == set(expected), f"{name} network imports changed; update or shrink its entry"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import requests\n", {"requests"}),
        ("def f():\n    import yt_dlp\n", {"yt_dlp"}),
        ("from urllib import request\n", {"urllib.request"}),
        ("from http.client import HTTPSConnection\n", {"http.client"}),
        ("from mcp.client.stdio import stdio_client\n", {"mcp"}),
        ("import socket, json\n", {"socket"}),
    ],
)
def test_checker_detects_a_network_import(source, expected):
    assert network_imports(source) == expected


def test_checker_ignores_pure_url_parsing():
    assert network_imports("from urllib.parse import urlparse\nimport json\n") == set()
