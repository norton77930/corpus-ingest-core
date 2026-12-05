"""Build one ablation condition tree from a `git archive` tar.

usage: build.py <base.tar> <A|B|C> <dest_dir> [deselect.txt]

The three conditions differ ONLY in agent-facing text. Everything else
(source, tests, the deselect list, product skills, human-facing docs) is
identical across conditions.
"""

from __future__ import annotations

import shutil
import sys
import tarfile
from pathlib import Path

# Process text: removed in B and C.
PROCESS = [
    ".specify/templates",
    ".specify/scripts",
    ".specify/workflows",
    ".specify/integrations",
    ".specify/init-options.json",
    ".specify/integration.json",
    "specs",
    "docs/agent-handoff.md",
    "docs/ai-development-framework.md",
    "docs/verification-matrix.md",
    "docs/roadmap.md",
    "docs/mvp-requirements.md",
    "docs/epic-corpus-semantic-completion-closeout.md",
]
PROCESS_GLOBS = [".agents/skills/speckit-*"]

# Domain text: removed in C only.
DOMAIN = [
    ".specify",
    "docs/architecture.md",
    "docs/architecture-decision-records",
    ".agents/skills/README.md",
]

MINIMAL_ROOT = """# Repository Agent Instructions

- Use TDD for new behavior and keep changes surgical.
- Never read, print or commit `.env`.
- Generated content must not give buy/sell/hold recommendations, target prices, guaranteed returns or personalized investment advice.
- Verify before claiming completion: `python -m pytest` and `python -m compileall src scripts`.
"""

HOOK = '''

# --- baseline: tests coupled to documentation text are not collected ---
def pytest_collection_modifyitems(config, items):
    import pathlib

    listing = pathlib.Path(__file__).with_name("_deselected.txt")
    if not listing.exists():
        return
    skip = {line.strip() for line in listing.read_text(encoding="utf-8").splitlines() if line.strip()}
    keep, drop = [], []
    for item in items:
        base = item.nodeid.split("[", 1)[0]
        (drop if base in skip else keep).append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep
'''


def remove(root: Path, rel: str) -> None:
    target = root / rel
    if target.is_dir():
        shutil.rmtree(target)
    elif target.exists():
        target.unlink()


def domain_only_agents(text: str) -> str:
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "## Engineering Rules")
    body = [line for line in lines[start:] if "verification-matrix" not in line]
    return "# Repository Agent Instructions\n\n" + "\n".join(body).rstrip() + "\n"


def main() -> int:
    tar_path, cond, dest = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    deselect = Path(sys.argv[4]) if len(sys.argv) > 4 else None
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    with tarfile.open(tar_path) as tar:
        tar.extractall(dest, filter="data")
    (dest / "pax_global_header").unlink(missing_ok=True)

    agents = dest / "AGENTS.md"
    if cond in ("B", "C"):
        for rel in PROCESS:
            remove(dest, rel)
        for pattern in PROCESS_GLOBS:
            for hit in dest.glob(pattern):
                shutil.rmtree(hit)
        agents.write_text(domain_only_agents(agents.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    if cond == "C":
        for rel in DOMAIN:
            remove(dest, rel)
        agents.write_text(MINIMAL_ROOT, encoding="utf-8", newline="\n")

    if deselect is not None:
        conftest = dest / "tests" / "conftest.py"
        source = conftest.read_text(encoding="utf-8")
        if "def pytest_collection_modifyitems" in source:
            raise SystemExit("conftest already defines pytest_collection_modifyitems")
        conftest.write_text(source.rstrip() + "\n" + HOOK, encoding="utf-8", newline="\n")
        shutil.copyfile(deselect, dest / "tests" / "_deselected.txt")
    print(f"built {cond} at {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
