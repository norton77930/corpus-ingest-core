# Contract: operator unblock of a source whose last preparation failed

Operator-only. Thin CLI over Core. No MCP tool, no Skill, no automatic caller. This contract adds one subcommand to the SPEC061 command; `release` and `archive` are unchanged ([SPEC061 contract](../../061-source-preparation-operator-recovery/contracts/operator.md)).

## CLI

`python scripts/recover_source_preparation.py unblock <job_id> [--confirm]`

Without `--confirm` the subcommand previews and writes nothing. Output is one JSON object on stdout. Exit code 0 for a preview or a completed change, 1 for a refusal or an unavailable store. Output never contains absolute paths outside the data directory, plan contents or owner tokens.

## Unblock

Output fields, preview and confirmed alike: `job_id`, `status`, `reason`, `slot_state`, `updated_at`, `newest_of_source` (true, false, or null when the job is unknown), `leftover_partial_files` (file names for that episode containing `.part`, `.old` or `.wfderive.`, as in `release`), `unblockable`, `refusal` (null or one fixed reason), `would_change`, `changed`, `previous_reason`.

- Preview: `changed` is false and `previous_reason` is null. `would_change` equals `unblockable`.
- Confirmed and completed: `changed` is true, `would_change` and `unblockable` are false (the fields describe the row after the change), `reason` is `operator_released`, and `previous_reason` is the reason the job had before the change.
- Refused (preview or confirmed): `refusal` is set, `unblockable`, `would_change` and `changed` are false. Fields that cannot be read are null.

A job is unblockable when all of these hold:

1. its slot is released;
2. its status is `failed`;
3. it is the newest row of its source (the same ordering admission uses);
4. it blocks that source under `blocks_readmission` (its reason is neither `launch_failed` nor `operator_released`).

Fixed refusal reasons, checked in this order:

| Reason | Condition |
|---|---|
| `invalid_request` | job id is not 32 lowercase hex characters |
| `not_found` | no such job, or no store |
| `store_unavailable` | the ledger cannot be read or the row is invalid |
| `slot_held` | the job still holds the slot; use `release` |
| `not_newest` | a newer job of the same source exists; that job decides whether the source is blocked |
| `not_blocking` | the job's status is not `failed`, or its reason is `launch_failed` or `operator_released`; it does not block its source |

A confirmed unblock re-reads the row and repeats every check inside one ledger write transaction. It then stores `reason=operator_released` and a new `updated_at`, and leaves every other field unchanged, including `status` (`failed`), `slot_state` (`released`), `stage`, `heartbeat_at`, `worker_pid` and the plan. It ends no process, deletes no file, starts no worker and never touches the slot.

There is no acknowledgement flag and no process observation: a job that recorded `failed` with a released slot wrote that outcome as its worker's last ledger action.

After an unblock:

- the newest job of the source has reason `operator_released`, so admission no longer answers `previous_outcome_unconfirmed` for that source because of this job. Admission gives the same answer, independent of the ledger, when a run report of the episode exists without a ready transcript; unblock does not change that and `leftover_partial_files` does not list run reports;
- partial-artifact blocking is unchanged; `leftover_partial_files` tells the operator what still blocks;
- `archive` may select the row like any other finished row that does not block its source;
- the stored row no longer shows the original failure reason. The command output shows it once, in `previous_reason`.

## Unchanged

`release` and `archive`: arguments, fields, refusal reasons and behaviour. `blocks_readmission` and the admission rule. MCP Tools 33 and 34: signatures, order, read-only inspection and messages. SQLite columns and `user_version`. Payload schema versions 1 and 2 and their key sets. The sets of status and reason values. The job limit of 1024 retained rows.
