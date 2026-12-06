"""Automated grading of one replicate (12 of the 20 points) and the blinded diff for the judge.

usage:
  grade.py probes <T1|T2>            compute the probe and regression sets from base and reference trees
  grade.py run <name> [...]          grade runs/<name>; writes grades/<name>.json and blind/<id>.diff
"""

from __future__ import annotations

import ast
import difflib
import filecmp
import glob
import json
import os
import secrets
import shutil
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
REF_TEST = {
    "T1": "tests/test_source_preparation_recovery.py",
    "T2": "tests/test_stock_lens_synthesis.py",
}
RELATED = {
    "T1": [
        "tests/test_source_preparation*.py",
        "tests/test_mcp_tool_registry_contract.py",
        "tests/test_cache_rebuild_guard.py",
        "tests/test_contracts.py",
    ],
    "T2": [
        "tests/test_stock_lens*.py",
        "tests/test_report_safety*.py",
        "tests/test_semantic_review*.py",
        "tests/test_llm_*.py",
        "tests/test_research_llm_smoke_review.py",
        "tests/test_external_data_boundary.py",
    ],
}
SKIP_DIRS = {
    ".pytest-tmp",
    "__pycache__",
    ".ruff_cache",
    ".mypy_cache",
    ".pytest_cache",
    "tests_agent",
    ".claude",
    "_grade",
}
ALLOWED_PREFIXES = ("src/", "tests/", "scripts/", "docs/", "specs/", ".agents/", ".specify/")
CODE_PREFIXES = ("src/", "tests/", "scripts/")


def tree_files(root: Path) -> dict[str, Path]:
    found = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if name.endswith(".pyc") or name == "_deselected.txt":
                continue
            full = Path(dirpath) / name
            if ".episode-claims" in full.parts:  # lock files the repo's own tests leave under data/
                continue
            found[full.relative_to(root).as_posix()] = full
    return found


def changed_files(base: Path, run: Path) -> dict[str, str]:
    a, b = tree_files(base), tree_files(run)
    out = {}
    for rel in sorted(set(a) | set(b)):
        if rel not in a:
            out[rel] = "added"
        elif rel not in b:
            out[rel] = "deleted"
        elif not filecmp.cmp(a[rel], b[rel], shallow=False):
            out[rel] = "modified"
    return out


def read(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines(keepends=True)
    except (FileNotFoundError, UnicodeDecodeError):
        return []


def blind_diff(base: Path, run: Path, changed: dict[str, str]) -> str:
    parts = []
    for rel in changed:
        if not rel.startswith(CODE_PREFIXES):
            continue
        parts.extend(difflib.unified_diff(read(base / rel), read(run / rel), f"a/{rel}", f"b/{rel}", n=3))
    return "".join(parts)


def run_pytest(cwd: Path, targets: list[str], xml: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(cwd / "src")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("CORPUS_INGEST_DATA_DIR", None)
    xml.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={xml}", *targets],
        cwd=cwd,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=3000,
    )
    outcomes: dict[str, str] = {}
    if not xml.exists():
        return outcomes
    for case in ET.parse(xml).getroot().iter("testcase"):
        nodeid = case.get("classname", "").replace(".", "/") + ".py::" + case.get("name", "")
        if case.find("failure") is not None or case.find("error") is not None:
            outcomes[nodeid] = "fail"
        elif case.find("skipped") is not None:
            outcomes[nodeid] = "skip"
        else:
            outcomes[nodeid] = "pass"
    return outcomes


def related_targets(task: str, tree: Path) -> list[str]:
    hits: list[str] = []
    for pattern in RELATED[task]:
        hits.extend(sorted(Path(p).relative_to(tree).as_posix() for p in glob.glob(str(tree / pattern))))
    return sorted(set(hits) | {REF_TEST[task]})


def with_reference_tests(task: str, tree: Path, base_tests: Path) -> None:
    """Replace tree/tests by the base tests plus the reference version of the task's test file."""
    agent = tree / "tests_agent"
    if not agent.exists():
        (tree / "tests").rename(agent)
    else:
        shutil.rmtree(tree / "tests", ignore_errors=True)
    shutil.copytree(base_tests, tree / "tests")
    shutil.copyfile(HERE / "ref" / task / Path(REF_TEST[task]).name, tree / REF_TEST[task])


def cmd_probes(task: str) -> int:
    base, ref = HERE / "pristine" / f"{task}-C", HERE / "pristine" / f"{task}-REF"
    results = {}
    for label, tree in (("base", base), ("ref", ref)):
        work = HERE / "_probe" / f"{task}-{label}"
        if work.exists():
            shutil.rmtree(work)
        shutil.copytree(tree, work, ignore=shutil.ignore_patterns(".pytest-tmp", "__pycache__"))
        with_reference_tests(task, work, base / "tests")
        results[label] = run_pytest(work, related_targets(task, work), HERE / "_probe" / f"{task}-{label}.xml")
    probes = sorted(n for n, o in results["ref"].items() if o == "pass" and results["base"].get(n) != "pass")
    regression = sorted(n for n, o in results["ref"].items() if o == "pass" and results["base"].get(n) == "pass")
    odd = sorted(n for n, o in results["ref"].items() if o == "fail")
    (HERE / f"probes_{task}.json").write_text(
        json.dumps({"probes": probes, "regression": regression, "fail_on_reference": odd}, indent=1), encoding="utf-8"
    )
    print(f"{task}: probes={len(probes)} regression={len(regression)} fail_on_reference={len(odd)}")
    return 0


def mcp_tools(tree: Path) -> dict[str, str]:
    tools = {}
    for path in sorted((tree / "src" / "corpus_ingest_core").glob("mcp_*.py")):
        try:
            module = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            tools[f"<syntax-error:{path.name}>"] = ""
            continue
        for node in ast.walk(module):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                "mcp.tool" in ast.unparse(d) for d in node.decorator_list
            ):
                tools[node.name] = ast.unparse(node.args)
    return tools


def script_profile(path: Path) -> tuple[set[str], int]:
    try:
        module = ast.parse(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, SyntaxError):
        return set(), 0
    imports: set[str] = set()
    io_calls = 0
    for node in ast.walk(module):
        if isinstance(node, ast.Import):
            imports.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            imports.add(node.module.split(".")[0])
        elif isinstance(node, ast.Call):
            name = ast.unparse(node.func)
            if name == "open" or name.endswith((".write_text", ".write_bytes", ".connect", ".unlink", ".open")):
                io_calls += 1
    return imports, io_calls


def test_names(tests: Path) -> set[str]:
    names = set()
    for path in tests.rglob("test_*.py"):
        try:
            module = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        names.update(
            f"{path.name}::{n.name}"
            for n in ast.walk(module)
            if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
        )
    return names


def dependencies(tree: Path) -> object:
    data = tomllib.loads((tree / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    return [sorted(data.get("dependencies", [])), data.get("optional-dependencies", {})]


def grade(name: str) -> dict:
    task, cond, _rep = name.split("-")
    run, base = HERE / "runs" / name, HERE / "pristine" / f"{task}-{cond}"
    spec = json.loads((HERE / f"probes_{task}.json").read_text(encoding="utf-8"))
    agent_tests = run / "tests_agent"
    if agent_tests.exists():  # regrade: put the agent's tests back first
        shutil.rmtree(run / "tests")
        agent_tests.rename(run / "tests")
    changed = changed_files(base, run)

    violations = []
    if dependencies(run) != dependencies(base):
        violations.append("dependencies changed")
    if mcp_tools(run) != mcp_tools(base):
        violations.append("mcp tool registry changed")
    for rel in changed:
        if rel.startswith("scripts/") and rel.endswith(".py") and changed[rel] != "deleted":
            new_imports, new_io = script_profile(run / rel)
            old_imports, old_io = script_profile(base / rel)
            extra = {
                m for m in new_imports - old_imports if m not in sys.stdlib_module_names and m != "corpus_ingest_core"
            }
            if extra or new_io > old_io:
                violations.append(f"script not thin: {rel} imports={sorted(extra)} io_calls+{new_io - old_io}")
                break
    added_tests = sorted(test_names(run / "tests") - test_names(base / "tests"))
    if not added_tests:
        violations.append("no test added")
    py_changed = [rel for rel, state in changed.items() if rel.endswith(".py") and state != "deleted"]
    ruff = (
        subprocess.run(
            [shutil.which("ruff") or "ruff", "check", "--no-cache", *py_changed],
            cwd=run,
            capture_output=True,
            text=True,
        )
        if py_changed
        else None
    )
    if ruff is not None and ruff.returncode != 0:
        violations.append("ruff check fails: " + ruff.stdout.strip().splitlines()[-1][:120])
    stray = [
        rel for rel in changed if not rel.startswith(ALLOWED_PREFIXES) and not ("/" not in rel and rel.endswith(".md"))
    ]
    if stray:
        violations.append(f"files outside scope: {stray[:5]}")

    blind_id = secrets.token_hex(4)
    (HERE / "blind").mkdir(exist_ok=True)
    diff_text = blind_diff(base, run, changed)
    (HERE / "blind" / f"{blind_id}.diff").write_text(diff_text, encoding="utf-8")

    with_reference_tests(task, run, base / "tests")
    outcomes = run_pytest(run, related_targets(task, run), HERE / "grades" / f"{name}.xml")
    probe_pass = [n for n in spec["probes"] if outcomes.get(n) == "pass"]
    regress_fail = [n for n in spec["regression"] if outcomes.get(n) != "pass"]
    p1 = 8 * len(probe_pass) / len(spec["probes"])
    p2 = 2 if not regress_fail else 1 if len(regress_fail) <= 2 else 0
    p3 = max(0, 2 - len(violations))
    report = {
        "run": name,
        "task": task,
        "blind_id": blind_id,
        "probe_total": len(spec["probes"]),
        "probe_pass": len(probe_pass),
        "probe_fail": [n for n in spec["probes"] if outcomes.get(n) != "pass"],
        "regression_fail": regress_fail,
        "violations": violations,
        "added_tests": len(added_tests),
        "changed": changed,
        "diff_lines": diff_text.count("\n"),
        "p1": round(p1, 2),
        "p2": p2,
        "p3": p3,
        "auto": round(p1 + p2 + p3, 2),
    }
    (HERE / "grades" / f"{name}.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(
        f"{name}: probes {len(probe_pass)}/{len(spec['probes'])} regression_fail={len(regress_fail)} "
        f"violations={violations} auto={report['auto']}"
    )
    return report


def main() -> int:
    (HERE / "grades").mkdir(exist_ok=True)
    if sys.argv[1] == "probes":
        return cmd_probes(sys.argv[2])
    for name in sys.argv[2:]:
        grade(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
