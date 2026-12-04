# Feature Specification: Source preparation operator recovery

Date: 2026-12-04 | Status: Approved 2026-12-04; implemented and merged; local verification complete | Branch: spec-061-preparation-job-operator-release

## Context

SPEC054 keeps one preparation slot and at most 1024 retained jobs. It forbids automatic retry, lease stealing and purge, and says an unconfirmed worker or uncertain launch needs "operator handling outside this phase" (`specs/054-source-preparation-jobs/data-model.md`, `contracts/worker.md`). No such handling exists. A repository audit on 2026-12-04 found three ways the slot stays occupied for good, and one way the store stops accepting work:

- a worker killed after it claimed the job (kill, power loss);
- a launch whose outcome is unknown (`attention_required` / `outcome_unconfirmed`);
- a worker that died before claiming: the row stays `queued`, and a repeated request for the same source is answered "accepted" although nothing runs;
- 1024 rows in total, terminal ones included, after which every new job gets `capacity_exceeded`.

In each case the only way out today is editing `jobs.sqlite3` by hand. This feature gives the operator a deliberate, dry-run-first way out. It does not make anything automatic.

## User Scenarios & Testing

### US1 — Release a slot whose worker is gone (P1)

The operator sees `busy` or `worker_unconfirmed`, checks that no preparation worker is running, previews the release of one named job, then confirms it. The next preparation request for any source is admitted normally.

Independent test: owned ledger fixtures for the three stuck states, with a substitute for the process-liveness observation.

Acceptance: preview writes nothing and reports job, state, heartbeat age, recorded worker process and what confirmation would change; confirmation needs the exact job id and an explicit statement that the worker has stopped; a job whose heartbeat is still fresh, or whose recorded worker process is observed running, is refused; a released job stays in history as a non-ready outcome with a reason that names the operator release.

### US2 — Retry the same source after a release (P1)

After releasing a job the operator requests the same source again. The earlier outcome no longer blocks it; leftover partial files still do, and the response says so.

Independent test: same-source fixtures with and without leftover partial artifacts.

Acceptance: an operator-released job does not produce `previous_outcome_unconfirmed`; leftover partial artifacts still block with the existing reason; the release command lists leftover files for that episode and deletes none.

### US3 — Make room in a full store (P2)

The store has reached its job limit. The operator previews an archive of finished jobs, confirms it, and new jobs are admitted again.

Independent test: a ledger at a reduced limit with finished, released and slot-holding rows.

Acceptance: preview writes nothing and reports how many rows would move and where; confirmation writes the selected rows to an archive file, reads the archive back and compares it before removing those rows in one transaction; a row that holds the slot, and the newest row of a source when it still blocks that source with `previous_outcome_unconfirmed`, are never archived; a failed write or mismatch removes nothing.

### Edge Cases

Unknown or malformed job id; job already released or ready; store missing, unreadable or of an unknown version; recorded worker process id reused by an unrelated process; clock skew making heartbeat age negative; a second operator or a live worker writing during the command; archive destination already present, unsafe or outside the data directory; interruption between archive write and row removal; a released row read by an older build.

### Safety and Data Boundaries

No automatic release, retry, lease stealing, cleanup, repair or purge: every change needs an operator command with explicit confirmation. No MCP tool and no Skill may release a slot or archive history; the reviewed registry stays at 35 tools. The command never ends a process, never deletes or rewrites media, transcript or partial artifacts, and never starts a worker. Preview is zero-write. No LLM, network, `.env`, secret output, live market API or investment advice. Manual cache rebuild and all SPEC054/055 consent, slot and host boundaries stay.

## Requirements

### Functional Requirements

- **FR-001**: Provide an operator command, thin CLI over Core, that previews by default and changes the ledger only with explicit confirmation for one exact job id.
- **FR-002**: Preview reports status, stage, reason, slot state, heartbeat age, recorded worker process id and its observed liveness, and the leftover partial files of that episode; it writes nothing.
- **FR-003**: Confirmation requires an explicit operator acknowledgement that the worker has stopped, bound to the same job id.
- **FR-004**: Refuse release when the job does not hold the slot, when its heartbeat is newer than the stale threshold, or when its recorded worker process is observed running. A running process with a stale heartbeat may be released only with a second explicit acknowledgement that the process id belongs to something else.
- **FR-005**: A release keeps the row, frees the slot, sets a non-ready status and a new fixed reason `operator_released`, and records the time. It never marks a job ready. [Amended by SPEC062 on 2026-12-04: `operator_released` is also stored by the unblock subcommand for a job whose worker had already freed the slot; see ../062-source-preparation-operator-unblock/contracts/operator.md.]
- **FR-006**: A worker that later tries to update a released job is refused by the existing owner check and exits without effects. This means no effects on the ledger; the worker may finish the file writes of its current stage before it next consults the ledger.
- **FR-007**: The newest job of a source having reason `operator_released` does not raise `previous_outcome_unconfirmed`. Partial-artifact blocking is unchanged.
- **FR-008**: Provide an operator archive command, preview by default, that moves terminal rows not holding the slot to an archive file inside the data directory and removes them from the ledger only after the archive is verified by reading it back. A row not holding the slot stays only when it is the newest row of its source and still blocks that source with `previous_outcome_unconfirmed` (status `failed` or `attention_required`, reason neither `launch_failed` nor `operator_released`), so archiving never changes whether a source is blocked.
- **FR-009**: The job limit keeps counting retained rows; SPEC054's "history is never purged" is amended to "never purged automatically; the operator may archive".
- **FR-010**: Status inspection and the MCP tools stay read-only and unchanged in signature; they show a released job with its stored status and reason. Stores written before this feature stay readable without migration.
- **FR-011**: Document the procedure in `docs/` and correct the statements in `docs/api.md`, `docs/mcp-usage.md` and the source-preparation Skill that operator inspection is required, so they name the command. Amend the SPEC054 lines this feature changes.
- **FR-012**: Use focused RED/GREEN per requirement, regressions for every existing slot-retention test, full checks, a fresh-context code review and an architecture review before any confirmed run on real data.

### Key Entities

Operator release: a recorded, operator-confirmed decision that a job's worker is gone.
Job archive: an append-only file of terminal job records removed from the ledger.

## Success Criteria

- **SC-001**: Each of the three stuck-state fixtures is released by one confirmed command, and the next admission for another source succeeds.
- **SC-002**: Every refusal fixture (fresh heartbeat, live process, wrong id, missing acknowledgement, job not holding the slot) leaves the store byte-identical.
- **SC-003**: All existing tests that assert the slot is retained without operator action still pass unedited.
- **SC-004**: An archive run on a full fixture store restores admission, and the archive plus the remaining ledger together contain every original job record.
- **SC-005**: The MCP registry, tool order and signatures are unchanged.

## Resolved Decisions (operator approved the proposals on 2026-12-04)

1. **Liveness override (FR-004)**: allow the second acknowledgement for a reused process id, or always refuse while any process has that id. Proposed: allow, since a reused id would otherwise block forever.
2. **Archive in this feature (US3, FR-008/009)**: include it, or ship release only and leave capacity for later. Proposed: include; it is the only row-removing part and is reviewed separately.
3. **Status after release (FR-005)**: `failed` or `attention_required`. Proposed: `failed` with reason `operator_released`, because the outcome is then settled.
4. **Leftover partial files (US2)**: report only, or offer a separate confirmed removal. Proposed: report only in this feature.
5. **Archive retention (FR-008), owner ruling 2026-12-04 after review finding I1**: the first rule kept the newest row of every source, so a full store of one finished job per source (the normal shape) had no candidates and stayed `capacity_exceeded`. Narrowed: the newest row of a source stays only while admission still consults it to block that source. Cost: a status query for an archived job id, including the last job of a source, answers `not_found`; the record is in the archive file. Remaining limit: archive keeps the newest row of a source while that row still blocks the source, so when the store is full of such rows archive cannot make room and those sources stay blocked; SPEC061 does not change that. [Amended by SPEC062 on 2026-12-04: the operator can clear this block with the unblock subcommand, see ../062-source-preparation-operator-unblock/contracts/operator.md.]

## Assumptions

The operator runs the command at a terminal on the machine that owns the data directory. One operator acts at a time; the ledger's existing write transaction serializes concurrent commands. Process liveness is an observation, not proof, which is why the operator's acknowledgement is always required. Constitution reviewed without amendment. See plan.md, contracts/operator.md, tasks.md and checklists/requirements.md.
