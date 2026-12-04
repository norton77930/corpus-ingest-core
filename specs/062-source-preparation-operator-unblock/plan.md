# Implementation Plan: Operator unblock of a source whose last preparation failed

Branch: spec-062-source-preparation-unblock | Date: 2026-12-04 | Spec: [spec.md](spec.md) | Status: Approved; implemented and merged; local verification complete; a confirmed unblock on real data is left to the operator

## Summary

Add one dry-run-first subcommand, `unblock <job_id>`, to the operator recovery command. It clears the `previous_outcome_unconfirmed` block left by a job that failed and freed its slot itself, by setting that job's reason to `operator_released`. Nothing becomes automatic. The MCP registry stays at 35 tools with unchanged signatures.

## Technical Context

Python>=3.11, standard library only. No added dependency. SQLite columns, `user_version`, payload key sets and the sets of status and reason values are unchanged. The change time is the existing `updated_at`.

## Constitution Check

II: Core owns the ledger write and every check; the script only parses arguments and prints JSON.
III: preview is zero-write; the change needs `--confirm` for one exact job id.
IV, VI, VII: no LLM, `.env`, investment advice or live market API.
VIII: no cache rebuild.
IX: focused RED/GREEN per requirement, regressions, full checks, fresh-context code and architecture review.

All gates pass at design; constitution unchanged.

## Design and Paths

See [contracts/operator.md](contracts/operator.md) for the exact interface and refusal reasons.

- `source_preparation_jobs.py`: add `unblock_refusal(job, newest)` (ledger-state reason in contract order, or None) and `operator_unblock(job_id)` (one write transaction: re-read the row and the newest row of its source, repeat every check, store the new reason and `updated_at`, return the job and its previous reason). `blocks_readmission`, admission, release and archive are not changed.
- `source_preparation_recovery.py`: `unblock(job_id, *, confirm=False)` returning the contract's dict; reuses the existing leftover partial file listing and refusal mapping.
- `scripts/recover_source_preparation.py`: the `unblock` subcommand.
- Tests: additions to `tests/test_source_preparation_recovery.py`. Existing tests stay unedited.
- Docs: `docs/source-preparation-recovery.md` (procedure; the known limit becomes a pointer to it), the SPEC061 contract and spec lines that state the limit (amended with a SPEC062 note), `docs/api.md`, `docs/mcp-usage.md`, `docs/verification-matrix.md`, `.agents/skills/source-preparation/SKILL.md` and `references/response-contract.md` where they name the operator commands, `specs/README.md`, `AGENTS.md`, and a docs test `tests/test_spec_062_operator_unblock_docs.py`.

## Compatibility

No stored value is new, so a store changed by `unblock` is readable by the SPEC061 build. Stores written before this feature need no migration.

## Verification and Delivery

Two slices that share no file: (1) ledger function, Core function, CLI and their tests; (2) docs and the docs test. Then `code-reviewer` (ledger consistency, refusal paths) and `architecture-reviewer` (the operator command surface and the SPEC061 amendment), then one full run: pytest, `ruff check`, `ruff format --check`, `mypy` for linux and win32, `compileall src scripts`. No confirmed run on real data is part of this feature's delivery; the operator runs it.
