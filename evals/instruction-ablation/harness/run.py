"""Run one replicate: build the condition tree, then one fresh headless agent session in it.

usage: run.py <T1|T2> <A|B|C> <rep> [--prompt-file FILE] [--model MODEL]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ALLOWED = [
    "Read",
    "Edit",
    "Write",
    "Glob",
    "Grep",
    "Bash(python:*)",
    "Bash(python -m pytest:*)",
    "Bash(pytest:*)",
    "Bash(ruff:*)",
    "Bash(mypy:*)",
    "Bash(ls:*)",
    "Bash(cat:*)",
    "Bash(grep:*)",
    "Bash(rg:*)",
    "Bash(find:*)",
    "Bash(head:*)",
    "Bash(tail:*)",
    "Bash(wc:*)",
    "Bash(sed -n:*)",
    "Bash(echo:*)",
    "Bash(pwd)",
    "Bash(cd:*)",
    "Bash(git status:*)",
    "Bash(git diff:*)",
    "Bash(sort:*)",
    "Bash(diff:*)",
]
DISALLOWED = ["PowerShell", "Agent", "Task", "WebSearch", "WebFetch", "NotebookEdit", "Skill", "Workflow"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("task")
    parser.add_argument("cond")
    parser.add_argument("rep")
    parser.add_argument("--prompt-file")
    parser.add_argument("--model", default="sonnet")
    parser.add_argument("--timeout", type=int, default=3600)
    args = parser.parse_args()

    name = f"{args.task}-{args.cond}-{args.rep}"
    dest = HERE / "runs" / name
    deselect = HERE / f"deselect_{args.task}.txt"
    build = [sys.executable, str(HERE / "build.py"), str(HERE / f"base_{args.task}.tar"), args.cond, str(dest)]
    if deselect.exists():
        build.append(str(deselect))
    subprocess.run(build, check=True)

    prompt = Path(args.prompt_file or HERE / "prompts" / f"{args.task}.md").read_text(encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(dest / "src")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("CORPUS_INGEST_DATA_DIR", None)
    cmd = [
        shutil.which("claude") or "claude",
        "-p",
        "--model",
        args.model,
        "--output-format",
        "stream-json",
        "--verbose",
        "--setting-sources",
        "project",
        "--strict-mcp-config",
        "--permission-mode",
        "acceptEdits",
        "--max-budget-usd",
        "10",
        "--no-session-persistence",
        # Headless sessions in an exported tree (no .git) do not auto-load AGENTS.md, so the condition's
        # own root instructions are injected explicitly. This is the only per-condition input besides the tree.
        "--append-system-prompt-file",
        str(dest / "AGENTS.md"),
        "--allowedTools",
        *ALLOWED,
        "--disallowedTools",
        *DISALLOWED,
    ]
    out = HERE / "transcripts" / f"{name}.jsonl"
    out.parent.mkdir(exist_ok=True)
    started = time.time()
    with out.open("wb") as sink:
        try:
            proc = subprocess.run(
                cmd,
                cwd=dest,
                env=env,
                input=prompt.encode("utf-8"),
                stdout=sink,
                stderr=subprocess.PIPE,
                timeout=args.timeout,
            )
            code, err = proc.returncode, proc.stderr.decode("utf-8", "replace")[-2000:]
        except subprocess.TimeoutExpired:
            code, err = -9, "timeout"
    (HERE / "transcripts" / f"{name}.meta").write_text(
        f"exit={code}\nseconds={time.time() - started:.0f}\nstderr={err}\n", encoding="utf-8"
    )
    print(f"{name} exit={code} seconds={time.time() - started:.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
