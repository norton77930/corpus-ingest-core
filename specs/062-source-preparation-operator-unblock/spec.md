# Feature Specification: Operator unblock of a source whose last preparation failed

Date: 2026-12-04 | Status: Approved 2026-12-04; implemented and merged; local verification complete; a confirmed unblock on real data is left to the operator | Branch: spec-062-source-preparation-unblock

## Context

SPEC054 refuses a new preparation of a source with `previous_outcome_unconfirmed` while the newest job of that source is `failed` or `attention_required`. SPEC061 exempted two reasons (`launch_failed`, `operator_released`) and gave the operator a `release` command for a job that still holds the slot.

One case has no way out. A worker that fails before it starts writing files records `failed` and frees the slot itself (`source_preparation_worker.py`, the `started_effects` false path). Its reason is one that admission treats as blocking: `execution_failed`, `plan_changed` or `transcription_runtime_unavailable` (and `validation_failed` if it is ever recorded before files are written). From then on:

- a new preparation of that source is refused with `previous_outcome_unconfirmed`;
- `release` answers `slot_not_held`, because the slot is already free;
- `archive` keeps the row, because it still blocks its source.

The source stays blocked for good, and the only remedy today is editing `jobs.sqlite3` by hand. Causes seen in practice are ordinary: a missing transcription runtime, a plan that changed between admission and start, or a ledger write that waited too long (for example behind a confirmed archive). `docs/source-preparation-recovery.md` and the SPEC061 contract record this as a known limit.

This feature gives the operator a deliberate, dry-run-first way to clear that block. Nothing becomes automatic.

## User Scenarios & Testing

### US1 — Unblock a source whose last job failed and freed its slot (P1)

The operator sees `previous_outcome_unconfirmed` for a source, finds the job id of its last job, previews the unblock of that job, reads why it failed, then confirms. The next preparation request for that source is admitted normally, unless leftover partial files still block it.

Independent test: owned ledger fixtures with a newest `failed` row, slot free, for each blocking reason.

Acceptance: preview writes nothing and reports the job, its status, reason, slot state, the time of the failure, whether it is the newest job of its source, the leftover partial files of that episode, and what confirmation would change; confirmation needs the exact job id; after confirmation the row is kept, its reason is `operator_released`, and a preview of a new preparation for that source no longer answers `previous_outcome_unconfirmed`.

### US2 — Refuse everything that is not this case (P1)

The command refuses, and changes nothing, for a job that still holds the slot (the operator is pointed to `release`), a job that is not the newest of its source, a job that does not block its source (ready, `launch_failed`, already `operator_released`), an unknown job id, and an unreadable store.

Independent test: one fixture per refusal; the store is byte-identical afterwards.

### US3 — Make room after unblocking (P2)

After an unblock the row no longer blocks its source, so a later `archive` may move it out like any other finished row. A store that was full of blocking rows can be freed by unblocking and then archiving.

Independent test: a ledger at a reduced limit filled with blocking rows; unblock, then archive, then a new job is admitted.

### Edge Cases

Unknown or malformed job id; the job is `attention_required` with the slot held (belongs to `release`); a newer job of the same source exists; the newest job is running or queued; a second operator or a live worker writing during the command; clock skew; store missing, unreadable or of an unknown version; leftover partial files present although the worker reported no effects; a row read by an older build after the change.

### Safety and Data Boundaries

No automatic unblock, retry or cleanup: every change needs an operator command with explicit confirmation for one exact job id. No MCP tool and no Skill may unblock a source; the reviewed registry stays at 35 tools. The command never starts a worker, never ends a process and never deletes or rewrites media, transcript or partial artifacts. Preview is zero-write. Partial-artifact blocking is unchanged. The admission rule itself is unchanged: a failed job still blocks its source until an operator acts. No LLM, network, `.env`, secret output, live market API or investment advice. All SPEC054, SPEC055 and SPEC061 consent, slot and host boundaries stay.

## Requirements

### Functional Requirements

- **FR-001**: Add an `unblock <job_id>` operation to the operator recovery command (`scripts/recover_source_preparation.py`, thin CLI over Core). It previews by default and changes the ledger only with `--confirm` for one exact job id.
- **FR-002**: Preview reports status, reason, slot state, the job's last update time, whether it is the newest job of its source, the leftover partial files of that episode, and whether confirmation would change anything; it writes nothing.
- **FR-003**: Unblock applies only when all of these hold: the job does not hold the slot; its status is `failed`; it is the newest job of its source; and it blocks that source under the shared rule `blocks_readmission`. Every other case is refused with a fixed reason and no change.
- **FR-004**: A job that holds the slot is refused with a reason that names `release` as the command to use. Unblock never frees a slot.
- **FR-005**: A confirmed unblock keeps the row, keeps status `failed` and the free slot, sets the reason to `operator_released` and records the time, in one write transaction that re-reads the row and repeats every check. The output reports the reason the job had before the change.
- **FR-006**: No stored field, status value or reason value is added, so stores stay readable by the SPEC061 build and need no migration.
- **FR-007**: After an unblock the row is an ordinary non-blocking finished row: admission no longer answers `previous_outcome_unconfirmed` for its source, and `archive` may select it. `blocks_readmission` stays the one definition used by admission and archive and is not changed.
- **FR-008**: Status inspection and the MCP tools stay read-only and unchanged in signature; they show the job with its stored status and reason.
- **FR-009**: Update `docs/source-preparation-recovery.md` (remove the known limit, add the procedure), the SPEC061 contract and spec lines that state the limit, and the `docs/api.md`, `docs/mcp-usage.md` and source-preparation Skill sentences that name the operator commands.
- **FR-010**: Use focused RED/GREEN per requirement, the existing SPEC061 tests unedited, full checks, a fresh-context code review and an architecture review before any confirmed run on real data.

### Key Entities

Operator unblock: a recorded, operator-confirmed decision that a failed job, whose worker already ended and freed the slot, no longer blocks its source.

## Success Criteria

- **SC-001**: For each blocking failure reason, one confirmed command on the fixture makes the next preparation preview of that source stop answering `previous_outcome_unconfirmed`.
- **SC-002**: Every refusal fixture leaves the store byte-identical.
- **SC-003**: All existing SPEC054 and SPEC061 tests pass unedited, except docs tests that pin the wording of the removed known limit.
- **SC-004**: A reduced-limit store full of blocking rows admits a new job after unblock and archive, and the archive plus the remaining ledger contain every original job record.
- **SC-005**: The MCP registry, tool order and signatures are unchanged.

## Resolved Decisions (operator approved the proposals on 2026-12-04)

1. **Command shape**: a new `unblock` operation beside `release` and `archive`, or widening `release` so it also accepts a job with a free slot. Proposed: a separate `unblock`. `release` asks the operator to confirm that a worker has stopped and checks process liveness; here the worker has already ended and recorded its own outcome, so those questions do not apply, and one command with two meanings is easier to misuse.
2. **What is recorded**: reuse the reason `operator_released`, or add a new reason such as `operator_unblocked`. Proposed: reuse. A new reason value would be rejected as an invalid row by the SPEC061 build, and the admission and archive rules already treat `operator_released` as non-blocking. Cost: the ledger row no longer shows why the job failed; the command output shows it at the time of the change, and the row keeps its status `failed`.
3. **Acknowledgement**: `--confirm` alone, or a second explicit flag as `release` has. Proposed: `--confirm` alone, because no worker or slot is involved and the change only allows a new attempt, which SPEC054's own preview and partial-artifact checks still guard.
4. **Scope of eligible jobs**: only `failed` rows with a free slot, or also `attention_required` rows. Proposed: only `failed` with a free slot. An `attention_required` row holds the slot and belongs to `release`, which already clears the block.
5. **Leftover partial files**: report only, as SPEC061 does, or offer removal. Proposed: report only.

## Assumptions

The operator runs the command at a terminal on the machine that owns the data directory. One operator acts at a time; the ledger's write transaction serializes concurrent commands. A job that recorded `failed` with a free slot has no running worker: the worker writes that outcome as its last ledger action. Constitution reviewed without amendment. See plan.md, contracts/operator.md and tasks.md.
