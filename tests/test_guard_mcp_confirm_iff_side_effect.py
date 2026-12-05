"""MCP dry-run-first guard, converse direction (AGENTS.md, constitution III).

``tests/test_mcp_tool_registry_contract.py`` already asserts that every tool
in ``SIDE_EFFECT_TOOLS`` takes ``confirm`` defaulting to ``False`` (checked on
the Python signature). This guard adds what that test does not: on the
published MCP input schema, a tool exposes ``confirm`` *only if* it is a
side-effect tool, and the published default is ``False``. Together the two
make the rule "has confirm if and only if side-effect, default False".

The side-effect classification is imported from the registry contract test so
there is one source of truth for it.
"""

from __future__ import annotations

import asyncio

import pytest

from tests.test_mcp_tool_registry_contract import SIDE_EFFECT_TOOLS


def confirm_violations(tool_properties: dict[str, dict], side_effect_tools: set[str]) -> list[str]:
    """Check registered tool schemas: confirm present iff side-effect, default False."""
    violations = []
    for name, properties in sorted(tool_properties.items()):
        has_confirm = "confirm" in properties
        is_side_effect = name in side_effect_tools
        if has_confirm and not is_side_effect:
            violations.append(f"{name}: exposes confirm but is not classified as a side-effect tool")
        if is_side_effect and not has_confirm:
            violations.append(f"{name}: side-effect tool without confirm")
        if has_confirm and properties["confirm"].get("default", "<missing>") is not False:
            violations.append(f"{name}: confirm default must be False")
    return violations


def _registered_tool_properties() -> dict[str, dict]:
    from corpus_ingest_core import mcp_server

    tools = asyncio.run(mcp_server.mcp.list_tools())
    return {tool.name: tool.inputSchema.get("properties", {}) for tool in tools}


def test_registered_tools_expose_confirm_iff_side_effect_with_false_default():
    properties = _registered_tool_properties()
    assert SIDE_EFFECT_TOOLS <= set(properties)
    assert len(properties) > len(SIDE_EFFECT_TOOLS), "the read-only side must not be empty"
    assert confirm_violations(properties, set(SIDE_EFFECT_TOOLS)) == []


@pytest.mark.parametrize(
    ("properties", "expected"),
    [
        ({"read_tool": {"confirm": {"default": False}}}, "read_tool: exposes confirm"),
        ({"write_tool": {"podcast_id": {}}}, "write_tool: side-effect tool without confirm"),
        ({"write_tool": {"confirm": {"default": True}}}, "write_tool: confirm default must be False"),
        ({"write_tool": {"confirm": {"type": "boolean"}}}, "write_tool: confirm default must be False"),
    ],
)
def test_checker_detects_a_violation(properties, expected):
    violations = confirm_violations(properties, {"write_tool"})
    assert any(violation.startswith(expected) for violation in violations)


def test_checker_accepts_a_conforming_registry():
    properties = {"read_tool": {"limit": {}}, "write_tool": {"confirm": {"default": False}}}
    assert confirm_violations(properties, {"write_tool"}) == []
