# Tasks: Operator unblock of a source whose last preparation failed

Date: 2026-12-04. Specification approved by the operator; implementation authorized on branch spec-062-source-preparation-unblock.

## Phase 1: Planning

- [x] T001 Known limit of SPEC061, worker failure paths and the admission rule researched (FR-003, FR-007).
- [x] T002 Spec, resolved decisions, plan and contract (FR-001–FR-010, SC-001–SC-005).

## Phase 2: Unblock

- [x] T003 RED: fixtures for each blocking reason with a free slot; refusal fixtures; byte-identical store on refusal and on preview (FR-001–FR-004, SC-001, SC-002).
- [x] T004 Ledger checks and the unblock write in one transaction (FR-003, FR-005, FR-006).
- [x] T005 Core preview and confirm, leftover partial file listing, previous reason in the output (FR-002, FR-005).
- [x] T006 Thin CLI `unblock` subcommand and its tests (FR-001).
- [x] T007 RED/GREEN: same-source preparation preview after unblock; partial artifacts still block; unblock then archive restores admission on a reduced-limit store (FR-007, SC-001, SC-004).
- [x] T008 GREEN: existing SPEC054 and SPEC061 tests unedited and passing; MCP registry unchanged (FR-008, SC-003, SC-005).

## Phase 3: Docs

- [x] T009 Operator procedure in `docs/`, the known limit replaced by a pointer, operator command sentences in api, MCP usage and the Skill (FR-009).
- [x] T010 SPEC061 amendments, registry and AGENTS entries, verification matrix, spec docs test (FR-009, SC-005).

## Phase 4: Closeout

- [x] T011 Fresh-context code review and architecture review, focused fixes (FR-010).
- [x] T012 Full pytest, ruff, mypy for both platforms, compileall; actual results recorded (FR-010, SC-003, SC-005). Windows workstation, on e000a75: full pytest 3162 passed, 28 skipped, 0 failed; ruff check, ruff format --check, mypy linux and win32, compileall clean. CI run 47365283765 on PR #17: seven checks pass.

Dependencies: Phase 2 and Phase 3 share no file and may run side by side. No confirmed run on real data.
