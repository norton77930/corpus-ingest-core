# Tasks: Source preparation operator recovery

Date: 2026-12-04. Specification approved by the operator; implementation authorized on branch spec-061-preparation-job-operator-release.

## Phase 1: Planning

- [x] T001 Audit finding, SPEC054 intent and pinning tests researched (FR-009, FR-012).
- [x] T002 Spec, resolved decisions, plan, contract and checklist (FR-001–FR-012, SC-001–SC-005).

## Phase 2: Release

- [x] T003 RED: three stuck-state fixtures, refusal fixtures and byte-identical store on refusal (FR-001–FR-004, SC-001, SC-002).
- [x] T004 Process observation for Windows and POSIX with a substitutable seam (FR-002, FR-004).
- [x] T005 Ledger release write and `operator_released` reason (FR-003, FR-005, FR-006).
- [x] T006 Release preview and confirm in Core, leftover partial file listing (FR-001, FR-002).
- [x] T007 RED/GREEN: same-source retry after release; partial artifacts still block (FR-007, SC-001).
- [x] T008 Thin CLI `release` subcommand and its tests (FR-001, FR-003).
- [x] T009 GREEN: existing slot-retention tests unedited and passing (FR-010, SC-003, SC-005).

## Phase 3: Archive

- [x] T010 RED: full reduced-limit store, slot-holding rows and newest rows that still block their source retained (rule narrowed 2026-12-04, see spec Resolved Decisions), failure paths remove nothing (FR-008, FR-009, SC-004).
- [x] T011 Archive selection, exclusive file write, read-back comparison and transactional removal (FR-008).
- [x] T012 Thin CLI `archive` subcommand and its tests (FR-001, FR-008).
- [x] T013 GREEN: capacity refusal test unedited; admission restored after archive (FR-009, SC-004).

## Phase 4: Docs

- [x] T014 Operator procedure in `docs/`, corrected statements in api, MCP usage and the Skill (FR-011).
- [x] T015 SPEC054 amendments, registry and AGENTS entries, verification matrix, spec docs test (FR-009, FR-011, SC-005).

## Phase 5: Closeout

- [x] T016 Fresh-context code review and architecture review, focused fixes (FR-012).
- [x] T017 Full pytest, ruff, mypy for both platforms, compileall; actual results recorded (FR-012, SC-003, SC-005). Windows workstation, on main d5a9e93 (before the review follow-ups): full pytest 3079 passed, 28 skipped, 0 failed; ruff check, ruff format --check, mypy linux and win32, compileall clean. CI run 47322500337 on main: seven checks pass.

Dependencies: release → archive; docs may run beside release. Serialize writers that share files. No confirmed run on real data.
