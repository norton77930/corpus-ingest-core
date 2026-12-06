"""Find the tests of a condition-C tree that fail because they read deleted documentation text.

usage: deselect.py <tree> <out.txt>

Runs only the test files that mention a removed path, and writes the failing test functions (without
parameter ids) to <out.txt>.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

MENTIONS = re.compile(
    r"specs|\.specify|speckit|agent-handoff|ai-development-framework|verification-matrix|roadmap|mvp-requirements|"
    r"closeout|architecture|constitution|AGENTS|\.agents|skills|\.md\b|docs",
    re.I,
)


def main() -> int:
    tree, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
    files = sorted(
        p.relative_to(tree).as_posix()
        for p in (tree / "tests").glob("test_*.py")
        if MENTIONS.search(p.read_text(encoding="utf-8", errors="replace"))
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(tree / "src")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("CORPUS_INGEST_DATA_DIR", None)
    xml = tree / ".pytest-tmp" / "deselect.xml"
    xml.parent.mkdir(exist_ok=True)
    skip = ["tests/test_console_entry_points.py"]  # starts installed console scripts; unrelated to text
    files = [f for f in files if f not in skip]
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "-x" if False else "-q",
            f"--junitxml={xml}",
            *files,
        ],
        cwd=tree,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=3000,
    )
    failing = set()
    total = 0
    for case in ET.parse(xml).getroot().iter("testcase"):
        total += 1
        if case.find("failure") is not None or case.find("error") is not None:
            failing.add(case.get("classname", "").replace(".", "/") + ".py::" + case.get("name", "").split("[", 1)[0])
    out.write_text("\n".join(sorted(failing)) + "\n", encoding="utf-8")
    by_file: dict[str, int] = {}
    for nodeid in failing:
        by_file[nodeid.split("::")[0]] = by_file.get(nodeid.split("::")[0], 0) + 1
    print(
        f"{tree.name}: ran {len(files)} files, {total} tests, {len(failing)} failing test functions in {len(by_file)} files"
    )
    for name, count in sorted(by_file.items(), key=lambda kv: -kv[1]):
        print(f"  {count:4d} {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
