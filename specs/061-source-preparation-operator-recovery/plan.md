# Implementation Plan: Source preparation operator recovery

Branch: spec-061-preparation-job-operator-release | Date: 2026-12-04 | Spec: [spec.md](spec.md) | Status: Approved; implemented and merged; local verification complete

## Summary

Add an operator-only CLI with two dry-run-first subcommands: release the slot of one named job whose worker is gone, and archive finished jobs so a full store admits work again. Nothing becomes automatic. The MCP registry stays at 35 tools with unchanged signatures.

## Technical Context

Python>=3.11, standard library only (sqlite3, ctypes on Windows, os). No added dependency. SQLite columns and `user_version` are unchanged; job payload key sets are unchanged, so the release time is the existing `updated_at`. One new fixed reason, `operator_released`.

## Constitution Check

II: Core owns every ledger write and every check; the script only parses arguments and prints JSON.
III: preview is zero-write; each change needs explicit confirmation bound to the job id.
IV, VI, VII: no LLM, `.env`, investment advice or live market API.
VIII: no cache rebuild.
IX: focused RED/GREEN per requirement, regressions, full checks, fresh-context code and architecture review.

All gates pass at design; constitution unchanged.

## Design and Paths

See [contracts/operator.md](contracts/operator.md) for the exact interface and refusal reasons.

- `source_preparation_jobs.py`: add `operator_released` to `REASONS`; add the ledger writes for release and for archive selection and removal, each inside the existing write transaction and lock. No other behaviour changes.
- `source_preparation_recovery.py` (new): process observation, release preview and confirm, archive preview and confirm, leftover partial file listing. Returns plain dicts.
- `source_preparation.py`: the previous-outcome check also exempts reason `operator_released`.
- `storage.py`: archive directory path under the preparation jobs directory, if a helper is needed.
- `scripts/recover_source_preparation.py` (new): thin CLI.
- Tests: `tests/test_source_preparation_recovery.py` (new) and additions to existing preparation tests. Every existing slot-retention test stays unedited.
- Docs: `docs/source-preparation-recovery.md` (new operator procedure), `docs/api.md`, `docs/mcp-usage.md`, `docs/verification-matrix.md`, `.agents/skills/source-preparation/SKILL.md` and `references/response-contract.md`, amendments to `specs/054-source-preparation-jobs/data-model.md` and `contracts/worker.md`, `specs/README.md`, `AGENTS.md`, and `tests/test_spec_061_operator_recovery_docs.py`.

## Compatibility

Stores written before this feature are read without migration. A released row is readable only by builds that know `operator_released`. The test in `tests/test_source_preparation_jobs.py` that pins capacity refusal with a retained failed row keeps passing: the limit still counts retained rows.

## Verification and Delivery

Slices, serialized where they share files: (1) release, (2) archive, (3) docs, which can run beside (1). Then `code-reviewer` (ledger lifecycle, removal safety) and `architecture-reviewer` (new operator surface and the SPEC054 amendment), then one full run: pytest, `ruff check`, `ruff format --check`, `mypy` for linux and win32, `compileall src scripts`. No confirmed run on real data is part of this feature's delivery; the operator runs it.
