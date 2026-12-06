"""Discoverability of the source learning entry skill in operator docs."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_entry_is_discoverable_in_operator_docs():
    for name in ("docs/mcp-usage.md", "docs/install-and-porting.md"):
        assert "source-learning-entry" in (ROOT / name).read_text(encoding="utf-8"), name
