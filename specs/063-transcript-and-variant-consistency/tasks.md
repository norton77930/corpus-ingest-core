# Tasks: Transcript and title-variant consistency

Date: 2026-12-05. Specification approved by the operator; implementation authorized on branch spec-063-data-correctness.

## Phase 1: Planning

- [x] T001 Transcript write order, the two transcript selectors and stock lens variant counting researched (FR-001–FR-007).
- [x] T002 Spec, resolved decisions and plan (FR-001–FR-008, SC-001–SC-004).

## Phase 2: One selection per episode

- [x] T003 RED/GREEN: cache row for a seeded non-first variant, an identity-invalid first file, and no identity-valid file (FR-004, SC-002).
- [x] T004 RED/GREEN: extractive summary reads the canonical selection (FR-005, SC-002).
- [x] T005 `find_transcript_asset_paths` has no production caller and is removed (FR-006).
- [x] T006 RED/GREEN: stock lens uses one mapping per episode ref, warns about ignored files, leaves out a group it cannot decide (FR-007, SC-003).

## Phase 3: Transcript set

- [x] T007 RED/GREEN: a failed second or third replace leaves the previous three files; first-run failure leaves no target; restore failure is reported (FR-001, FR-002, SC-001).
- [x] T008 RED/GREEN: validator warning for a TXT or SRT that does not match the JSON; status unchanged (FR-003).

## Phase 4: Closeout

- [x] T009 Registry and AGENTS entries, verification matrix.
- [x] T010 Fresh-context code review, focused fixes. Round 1 found two Important items, both fixed: `validate_transcript` raised on a NaN or Infinity timestamp through the new SRT render, and the cache, the summarizer and the stock lens resolved the selection a second time after validating. Round 2 found one more of the first kind (a finite timestamp that overflows in milliseconds), fixed by skipping the SRT comparison when the SRT cannot be rendered. Also taken: the warning names the file instead of the absolute path, and a shorter restore stage name.
- [x] T011 Full pytest, ruff, mypy for both platforms, compileall; actual results recorded (FR-008, SC-004). On the final tree, 2026-12-05: `3257 passed, 28 skipped in 1202.82s`; `ruff check .` and `ruff format --check .` clean (323 files); mypy `--platform win32` and `--platform linux` no issues in 109 source files; `compileall -q src scripts` and `git diff --check` exit 0.

Follow-ups left open by the review: a TXT or SRT that is not valid UTF-8 still makes `validate_transcript` raise (`_text_length`); `cache._format_clock` overflows on an Infinity timestamp; `entity_extractor`, `episode_intelligence`, `research_workflow` and `semantic_summarizer` validate and then resolve the selection again; no test for `preserve_partial_artifacts()` during a restore, for a failed first replace, or for a stock-lens group that is undecidable on the first look.

Dependencies: T003–T005 and T006 share no file and may run side by side. Phase 3 follows Phase 2. No count of the new warning on the real corpus and no cache rebuild.
