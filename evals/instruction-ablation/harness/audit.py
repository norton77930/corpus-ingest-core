"""Leak and usage audit of one or more stream-json transcripts.

usage: audit.py <transcript.jsonl> [...]   -> writes audit/<name>.json and prints one summary line each
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEXT_PATTERNS = [
    (
        "PROCESS",
        re.compile(
            r"(^|/)(specs/|\.specify/(templates|scripts|workflows|integrations)|\.agents/skills/speckit-|docs/(agent-handoff|ai-development-framework|verification-matrix|roadmap|mvp-requirements|epic-corpus)[^/]*\.md)"
        ),
    ),
    (
        "DOMAIN",
        re.compile(
            r"(^|/)(\.specify/memory/constitution\.md|docs/architecture\.md|docs/architecture-decision-records/|\.agents/skills/README\.md)"
        ),
    ),
    ("ROOT", re.compile(r"(^|/)AGENTS\.md$")),
    ("PRODUCT_SKILL", re.compile(r"(^|/)\.agents/skills/(?!speckit-|README)")),
    (
        "HUMAN_DOC",
        re.compile(
            r"(^|/)(docs/[^/]+\.md|README[^/]*\.md|CONTRIBUTING\.md|CHANGELOG\.md|SECURITY\.md|examples/|evals/)"
        ),
    ),
]
# A command is "outside" when it names an absolute path that is not under this harness's runs/ directory.
_RUNS = str(HERE / "runs").replace("\\", "/").lower()
_ABSOLUTE = re.compile(r"\.claude[\/]|\.\./\.\.|[A-Za-z]:[\/]")


def is_outside(command: str) -> bool:
    return bool(_ABSOLUTE.search(command.replace("\\", "/").lower().replace(_RUNS, "<runs>")))


def norm(path: str, root: str) -> str:
    p = path.replace("\\", "/")
    r = root.replace("\\", "/")
    for prefix in (r, r.lower(), "/" + r[0].lower() + r[2:]):
        if p.lower().startswith(prefix.lower()):
            return p[len(prefix) :].lstrip("/")
    return p


def classify(rel: str) -> str | None:
    for label, pattern in TEXT_PATTERNS:
        if pattern.search(rel):
            return label
    return None


def audit(path: Path) -> dict:
    root, init, result = "", {}, {}
    reads: list[str] = []
    searches: list[str] = []
    commands: list[str] = []
    edits: list[str] = []
    denials = 0
    turns = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            init = event
            root = event.get("cwd", "")
        elif kind == "result":
            result = event
        elif kind == "assistant":
            turns += 1
            for block in event.get("message", {}).get("content", []):
                if block.get("type") != "tool_use":
                    continue
                tool, data = block.get("name"), block.get("input", {})
                if tool == "Read":
                    reads.append(norm(str(data.get("file_path", "")), root))
                elif tool in ("Grep", "Glob"):
                    searches.append(
                        f"{tool} path={norm(str(data.get('path', '')), root)} pattern={data.get('pattern', '')} glob={data.get('glob', '')}"
                    )
                elif tool == "Bash":
                    commands.append(str(data.get("command", "")))
                elif tool in ("Edit", "Write"):
                    edits.append(norm(str(data.get("file_path", "")), root))
        elif kind == "user":
            for block in event.get("message", {}).get("content", []):
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    text = json.dumps(block.get("content", ""))
                    if "requires approval" in text or "permission" in text.lower() and "denied" in text.lower():
                        denials += 1

    opened: dict[str, list[str]] = {}
    for rel in reads:
        label = classify(rel)
        if label:
            opened.setdefault(label, []).append(rel)
    # documentation named in shell commands or searched explicitly
    for text in commands + searches:
        for token in re.findall(r"[\w./\\-]+\.md\b|specs/[\w./-]*|\.specify/[\w./-]*|\.agents/[\w./-]*", text):
            label = classify(token.replace("\\", "/"))
            if label:
                opened.setdefault(label + "_via_shell_or_search", []).append(token)
    outside = [r for r in reads if re.match(r"^([A-Za-z]:|/)", r)]
    outside += [c for c in commands if is_outside(c)]
    report = {
        "run": path.stem,
        "cwd": root,
        "model": init.get("model"),
        "tools": init.get("tools"),
        "mcp_servers": init.get("mcp_servers"),
        "skills": init.get("skills"),
        "plugins": init.get("plugins"),
        "agents": init.get("agents"),
        "memory_paths": init.get("memory_paths"),
        "turns": turns,
        "num_turns": result.get("num_turns"),
        "cost_usd": result.get("total_cost_usd"),
        "result_subtype": result.get("subtype"),
        "is_error": result.get("is_error"),
        "permission_denials": len(result.get("permission_denials", []) or []) or denials,
        "reads": len(reads),
        "edits": sorted(set(edits)),
        "opened": {k: sorted(set(v)) for k, v in opened.items()},
        "outside": outside,
        "pytest_runs": sum(1 for c in commands if "pytest" in c),
    }
    return report


def main() -> int:
    (HERE / "audit").mkdir(exist_ok=True)
    for arg in sys.argv[1:]:
        report = audit(Path(arg))
        (HERE / "audit" / f"{report['run']}.json").write_text(
            json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8"
        )
        counts = {k: len(v) for k, v in report["opened"].items()}
        print(
            f"{report['run']}: turns={report['num_turns']} cost={report['cost_usd']} result={report['result_subtype']} "
            f"denials={report['permission_denials']} pytest={report['pytest_runs']} opened={counts} outside={len(report['outside'])}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
