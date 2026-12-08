"""One shared key-like pattern behaves the same on all five secret-scan paths."""

from pathlib import Path

import pytest

from corpus_ingest_core import (
    corpus_latest_episode_deterministic_workflow_runner as runner,
)
from corpus_ingest_core import (
    report_safety,
    research_llm_smoke_review,
    stock_lens_synthesis,
    verified_research_report,
)

# (text, detected). The repository secret guard scans this file too, so the
# lower-case fixtures are its two allowlisted fake values and the inside-word
# case is assembled so no key-like literal appears in the source.
_CASES = [
    pytest.param("sk-test-secret尾", True, id="cjk-after"),
    pytest.param("前sk-test-secret-value", True, id="cjk-before"),
    pytest.param("SK-ABCDEFGH1", False, id="upper-case"),
    pytest.param("risk" + "-management", False, id="inside-word"),
    pytest.param("sk-abc", False, id="too-short"),
]


def _report_safety_detects(text: str) -> bool:
    return report_safety.contains_sensitive_text(f"note {text} end")


def _smoke_review_detects(text: str) -> bool:
    checks = research_llm_smoke_review._evaluate_markdown(f"note {text} end")
    secret_check = next(check for check in checks if check["name"] == "secret_leak")
    return secret_check["status"] == "fail"


def _stock_lens_detects(text: str) -> bool:
    context, warnings = stock_lens_synthesis._extract_semantic_context(f"note {text} end".encode(), Path("summary.md"))
    return "[redacted-secret]" in context and bool(warnings)


def _verified_report_detects(text: str) -> bool:
    safe = verified_research_report._safe_path(Path(f"/reports/{text}"))
    return safe == "value omitted by safety boundary"


def _runner_detects(text: str) -> bool:
    return runner._safe_text(f"note {text} end") == "value omitted by safety boundary"


_PATHS = [
    pytest.param(_report_safety_detects, id="report_safety"),
    pytest.param(_smoke_review_detects, id="research_llm_smoke_review"),
    pytest.param(_stock_lens_detects, id="stock_lens_synthesis"),
    pytest.param(_verified_report_detects, id="verified_research_report"),
    pytest.param(_runner_detects, id="deterministic_workflow_runner"),
]


@pytest.mark.parametrize("detects", _PATHS)
@pytest.mark.parametrize(("text", "expected"), _CASES)
def test_key_like_values_are_detected_the_same_way_on_every_path(detects, text, expected):
    assert detects(text) is expected


@pytest.mark.parametrize(
    ("module", "old_name"),
    [
        (research_llm_smoke_review, "_SECRET_PATTERN"),
        (stock_lens_synthesis, "_SECRET_LIKE_PATTERN"),
        (verified_research_report, "_SECRET_PATTERN"),
        (runner, "_API_KEY_LIKE_PATTERN"),
    ],
    ids=["research_llm_smoke_review", "stock_lens_synthesis", "verified_research_report", "runner"],
)
def test_other_modules_use_the_report_safety_pattern_object(module, old_name):
    assert module.API_KEY_LIKE_PATTERN is report_safety.API_KEY_LIKE_PATTERN
    assert not hasattr(module, old_name)
    assert "sk-[" not in Path(module.__file__).read_text(encoding="utf-8")


# Issue #44: only the lower-case prefix is a key. Upper-case SK- is a company
# name prefix (SK-Innovation, SK-Hynix). Realistic keys are assembled so no
# key-like literal appears in this source file.
_COMPANY_CASES = [
    pytest.param("SK-Innovation", id="innovation"),
    pytest.param("SK-Hynix", id="hynix"),
    pytest.param("SK-Hynix-America", id="hynix-long"),
    pytest.param("Sk-Telecom", id="mixed-case"),
    pytest.param("sK-Biopharmaceuticals", id="mixed-case-2"),
]
_REAL_KEY_CASES = [
    pytest.param("sk-" + "proj-" + "Ab3dEf6hIj9kLm2nOp5qRs8tUv1wXy4zA7bC0dE", id="proj-style"),
    pytest.param("sk-" + "ant-" + "api03-Zy9xWv8uTs7rQp6oNm5lKj4iHg3fEd2cBa1", id="ant-style"),
]


@pytest.mark.parametrize("detects", _PATHS)
@pytest.mark.parametrize("text", _COMPANY_CASES)
def test_upper_case_sk_company_names_are_not_keys_on_every_path(detects, text):
    assert detects(text) is False


@pytest.mark.parametrize("detects", _PATHS)
@pytest.mark.parametrize("text", _REAL_KEY_CASES)
def test_realistic_lower_case_keys_are_still_detected_on_every_path(detects, text):
    assert detects(text) is True


def test_upper_case_company_sentence_is_neither_flagged_nor_redacted():
    sentence = "SK-Innovation and SK-Hynix both reported results."

    assert not report_safety.API_KEY_LIKE_PATTERN.search(sentence)
    assert report_safety.safe_text(sentence) == sentence
    assert report_safety.API_KEY_LIKE_PATTERN.sub("[redacted-secret]", sentence) == sentence
