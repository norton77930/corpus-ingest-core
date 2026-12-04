"""Boundary guard: production code renames and replaces files through the retry helper.

On Windows a file that was just written can be held briefly by another process,
so a direct rename onto it fails with WinError 5 or 32. ``path_rename_retry``
retries exactly those refusals within a bound; every other module under
``src/corpus_ingest_core`` and ``scripts`` must go through it instead of calling
``Path.replace``, ``Path.rename``, ``os.replace``, ``os.rename``, ``os.renames``
or ``shutil.move`` (which renames under the hood) directly.

How a path ``.replace(`` is told from ``str.replace(``: ``str``/``bytes``
``replace`` always takes at least two positional arguments and
``datetime.replace`` takes keywords, while ``Path.replace`` takes exactly one
positional argument. So ``<expr>.replace(<one positional>)`` with no keywords is
a path replace, as is ``Path.replace(a, b)`` called on the class. No other
``rename`` method exists in this codebase, so every ``.rename(...)`` counts.

``PENDING_CONVERSION`` lists the sites not converted yet, as per-file counts. The
counts must match exactly: a new direct call fails, and so does an entry a file
no longer needs, so the list cannot rot. It must end empty.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCANNED_DIRS = (ROOT / "src" / "corpus_ingest_core", ROOT / "scripts")
HELPER_MODULE = ROOT / "src" / "corpus_ingest_core" / "path_rename_retry.py"

PENDING_CONVERSION: dict[str, int] = {
    "src/corpus_ingest_core/audit_report_pair.py": 3,
    "src/corpus_ingest_core/corpus_episode_intake.py": 1,
    "src/corpus_ingest_core/corpus_index.py": 2,
    "src/corpus_ingest_core/corpus_remediation_plan.py": 2,
    "src/corpus_ingest_core/downloader.py": 1,
    "src/corpus_ingest_core/entity_extractor.py": 2,
    "src/corpus_ingest_core/episode_intelligence.py": 2,
    "src/corpus_ingest_core/external_data_boundary.py": 2,
    "src/corpus_ingest_core/external_data_verification.py": 3,
    "src/corpus_ingest_core/industry_mapping.py": 2,
    "src/corpus_ingest_core/latest_episode_verified_research_report_workflow_runner.py": 4,
    "src/corpus_ingest_core/run_report_io.py": 3,
    "src/corpus_ingest_core/semantic_summarizer.py": 1,
    "src/corpus_ingest_core/semantic_summary_smoke_review.py": 2,
    "src/corpus_ingest_core/stock_lens.py": 2,
    "src/corpus_ingest_core/stock_lens_synthesis.py": 2,
    "src/corpus_ingest_core/study_guide_bundle.py": 3,
    "src/corpus_ingest_core/summarizer.py": 1,
    "src/corpus_ingest_core/transcriber.py": 1,
    "src/corpus_ingest_core/verified_research_report.py": 1,
    "src/corpus_ingest_core/video_acquire.py": 1,
    "src/corpus_ingest_core/workflow_derivation.py": 3,
    "src/corpus_ingest_core/x_video_ingest.py": 2,
    "src/corpus_ingest_core/youtube_video_ingest.py": 2,
}

_MODULE_FUNCTIONS = {
    "os": {"replace", "rename", "renames"},
    "shutil": {"move"},
}


def _is_direct_rename(call: ast.Call) -> bool:
    func = call.func
    if not isinstance(func, ast.Attribute):
        return False
    owner = func.value.id if isinstance(func.value, ast.Name) else None
    if owner in _MODULE_FUNCTIONS:
        return func.attr in _MODULE_FUNCTIONS[owner]
    if func.attr == "rename":
        return True
    if func.attr == "replace":
        if owner == "Path":
            return True
        return len(call.args) == 1 and not call.keywords and not isinstance(call.args[0], ast.Starred)
    return False


def _direct_renames(source: str) -> list[int]:
    lines = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and _is_direct_rename(node):
            lines.append(node.lineno)
        elif isinstance(node, ast.ImportFrom) and node.module in _MODULE_FUNCTIONS:
            if any(alias.name in _MODULE_FUNCTIONS[node.module] for alias in node.names):
                lines.append(node.lineno)
    return sorted(lines)


def _scan() -> dict[str, list[int]]:
    found: dict[str, list[int]] = {}
    for directory in SCANNED_DIRS:
        for path in sorted(directory.rglob("*.py")):
            if path == HELPER_MODULE:
                continue
            lines = _direct_renames(path.read_text(encoding="utf-8"))
            if lines:
                found[path.relative_to(ROOT).as_posix()] = lines
    return found


def test_detector_recognizes_every_direct_rename_shape():
    flagged = [
        "part.replace(path)",
        "Path.replace(part, path)",
        "part.rename(path)",
        "Path(a).rename(b)",
        "os.replace(a, b)",
        "os.rename(a, b)",
        "os.renames(a, b)",
        "shutil.move(a, b)",
        "from os import replace",
        "from shutil import move as relocate",
        "x = (\n    part\n).replace(\n    path\n)",
    ]
    for snippet in flagged:
        assert _direct_renames(snippet), snippet


def test_detector_ignores_string_and_datetime_replace():
    ignored = [
        "text.replace('a', 'b')",
        "text.replace('a', 'b', 1)",
        "now.replace(microsecond=0)",
        "replace_with_retry(part, path)",
        "rename_with_retry(part, path)",
        "from os import fspath",
    ]
    for snippet in ignored:
        assert not _direct_renames(snippet), snippet


def test_direct_renames_appear_only_in_the_pending_conversion_list():
    scanned = _scan()
    found = {name: len(lines) for name, lines in scanned.items()}
    unexpected = {name: lines for name, lines in scanned.items() if name not in PENDING_CONVERSION}
    assert not unexpected, (
        "rename or replace files through corpus_ingest_core.path_rename_retry "
        f"(replace_with_retry / rename_with_retry), not directly: {unexpected}"
    )
    stale = {
        name: (count, found.get(name, 0)) for name, count in PENDING_CONVERSION.items() if found.get(name, 0) != count
    }
    assert not stale, f"PENDING_CONVERSION counts are out of date (listed, found): {stale}"
