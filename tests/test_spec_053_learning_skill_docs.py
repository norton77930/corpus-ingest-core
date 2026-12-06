from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_spec053_operator_docs():
    text = (ROOT / "docs/mcp-usage.md").read_text(encoding="utf-8")
    assert "learning-workflow-advance" in text
    assert "offline" in text.lower()
