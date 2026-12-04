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
positional argument. So ``<expr>.replace(...)`` with exactly one argument, either
positional or a lone ``target=`` keyword, is a path replace, as is
``Path.replace(a, b)`` called on the class (also through ``pathlib.Path`` or an
alias). Module aliases (``import os as _os``) and class aliases
(``from pathlib import Path as P``) are followed. No other ``rename`` method
exists in this codebase, so every ``.rename(...)`` counts. Known limits:
``getattr(...)`` lookups and a function stored in a variable are not detected.

``PENDING_CONVERSION`` lists the sites not converted yet, as per-file counts. The
counts must match exactly: a new direct call fails, and so does an entry a file
no longer needs, so the list cannot rot. It must end empty.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCANNED_DIRS = (ROOT / "src" / "corpus_ingest_core", ROOT / "scripts")
HELPER_MODULE = ROOT / "src" / "corpus_ingest_core" / "path_rename_retry.py"

PENDING_CONVERSION: dict[str, int] = {}

_MODULE_FUNCTIONS = {
    "os": {"replace", "rename", "renames"},
    "shutil": {"move"},
}


def _import_aliases(tree: ast.AST) -> tuple[dict[str, str], set[str]]:
    """Names bound to the os, shutil and pathlib modules, and to the ``Path`` class.

    The plain names are always included, so a bare snippet without imports is still
    judged. Known limits: ``getattr(os, "replace")(...)`` and a function stored in a
    variable and called later are not detected.
    """
    modules = {"os": "os", "shutil": "shutil", "pathlib": "pathlib"}
    path_classes = {"Path"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in modules:
                    modules[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module == "pathlib":
            for alias in node.names:
                if alias.name == "Path":
                    path_classes.add(alias.asname or alias.name)
    return modules, path_classes


def _is_path_class(node: ast.expr, modules: dict[str, str], path_classes: set[str]) -> bool:
    if isinstance(node, ast.Name):
        return node.id in path_classes
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "Path"
        and isinstance(node.value, ast.Name)
        and modules.get(node.value.id) == "pathlib"
    )


def _has_single_path_argument(call: ast.Call) -> bool:
    """One argument in total: positional, or a lone keyword named ``target``."""
    if any(isinstance(arg, ast.Starred) for arg in call.args):
        return False
    if len(call.args) == 1 and not call.keywords:
        return True
    return not call.args and len(call.keywords) == 1 and call.keywords[0].arg == "target"


def _is_direct_rename(call: ast.Call, modules: dict[str, str], path_classes: set[str]) -> bool:
    func = call.func
    if not isinstance(func, ast.Attribute):
        return False
    module = modules.get(func.value.id) if isinstance(func.value, ast.Name) else None
    if module in _MODULE_FUNCTIONS:
        return func.attr in _MODULE_FUNCTIONS[module]
    if func.attr == "rename":
        return True
    if func.attr == "replace":
        if _is_path_class(func.value, modules, path_classes):
            return True
        return _has_single_path_argument(call)
    return False


def _direct_renames(source: str) -> list[int]:
    tree = ast.parse(source)
    modules, path_classes = _import_aliases(tree)
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _is_direct_rename(node, modules, path_classes):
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


@pytest.mark.parametrize(
    "snippet",
    [
        "import os as _os\n_os.replace(a, b)",
        "import os as _os\n_os.rename(a, b)",
        "import os as _os\n_os.renames(a, b)",
        "import shutil as sh\nsh.move(a, b)",
        "import pathlib\npathlib.Path.replace(a, b)",
        "import pathlib\npathlib.Path.rename(a, b)",
        "import pathlib as pl\npl.Path.replace(a, b)",
        "from pathlib import Path as P\nP.replace(a, b)",
        "from pathlib import Path as P\nP.rename(a, b)",
        "part.replace(target=path)",
        "part.rename(target=path)",
    ],
)
def test_detector_flags_aliased_and_keyword_shapes(snippet):
    assert _direct_renames(snippet), snippet


@pytest.mark.parametrize(
    "snippet",
    [
        "text.replace('a', 'b')",
        "text.replace(old='a', new='b')",
        "stamp.replace(tzinfo=None)",
        "stamp.replace(hour=1, minute=2)",
        "import dataclasses\ndataclasses.replace(obj, x=1)",
    ],
)
def test_detector_still_ignores_non_path_replace_calls(snippet):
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
