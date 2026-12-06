# Contract: operator recovery of source preparation jobs

Operator-only. Thin CLI over Core. No MCP tool, no Skill, no automatic caller.

## CLI

`python scripts/recover_source_preparation.py release <job_id> [--confirm --worker-stopped-ack <job_id>] [--pid-reused-ack <pid>]`

`python scripts/recover_source_preparation.py archive [--confirm]`

Without `--confirm` both subcommands preview and write nothing. Output is one JSON object on stdout. Exit code 0 for a preview or a completed change, 1 for a refusal or an unavailable store. Output never contains absolute paths outside the data directory, plan contents or owner tokens.

## Release

Preview fields: `job_id`, `status`, `stage`, `reason`, `slot_state`, `heartbeat_age_seconds`, `worker_pid`, `worker_process` (`not_recorded`, `not_running`, `running`, `unknown`), `leftover_partial_files` (file names for that episode containing `.part`, `.old` or `.wfderive.`), `releasable`, `refusal` (null or one fixed reason), `would_change`.

Fixed refusal reasons, checked in this order:

| Reason | Condition |
|---|---|
| `invalid_request` | job id is not 32 lowercase hex characters, or an acknowledgement does not match |
| `not_found` | no such job |
| `store_unavailable` | the ledger cannot be read or the row is invalid |
| `slot_not_held` | the job's slot is already released |
| `clock_ambiguous` | a stored timestamp of the job is in the future |
| `heartbeat_fresh` | heartbeat age is not greater than the stale threshold (120 s) |
| `worker_running` | the recorded process is observed `running` or `unknown` and `--pid-reused-ack` is absent or names another pid |
| `acknowledgement_required` | `--confirm` without `--worker-stopped-ack` equal to the job id |

A confirmed release re-reads the row and repeats every check inside one ledger write transaction. It then stores `status=failed`, `reason=operator_released`, `slot_state=released`, a new `updated_at`, and leaves every other field, including `heartbeat_at`, `worker_pid`, `stage` and the plan, unchanged. It ends no process, deletes no file and starts no worker. A worker that is still alive consults the ledger only at stage boundaries, so it finishes its current stage (download, transcription or run report) and keeps writing files until then, while another job can be admitted.

Process observation: on Windows, open the process with query-limited access and read its exit code; on POSIX, signal 0. A permission error counts as `running`. Any other failure is `unknown`. No new dependency. Observation is local to the host and process-id namespace of the command: a worker in WSL or a container reads `not_running` from Windows, and on POSIX an unreaped zombie reads `running`.

After a release:

- a late `update` or `claim` by the old worker is refused with `owner_unavailable`;
- the newest job of a source with reason `operator_released` does not raise `previous_outcome_unconfirmed`; a source whose last job failed with another reason and already released its slot is not unblocked by release or archive (known limit); [Amended by SPEC062 on 2026-12-04: the operator can clear this block with the unblock subcommand, see ../../062-source-preparation-operator-unblock/contracts/operator.md.]
- partial-artifact blocking is unchanged.

A build older than this feature cannot decode a row with reason `operator_released` and reports `store_unavailable` for it. Downgrade is not supported.

## Archive

Candidates: rows whose slot is released, excluding the newest row of a source when it still blocks that source with `previous_outcome_unconfirmed` (status `failed` or `attention_required`, reason neither `launch_failed` nor `operator_released`; the same rule admission applies). Archiving therefore never changes whether a source is blocked. Rows holding the slot are never candidates. `retained` counts the slot holder and the kept blocking rows; when it equals `job_limit`, archive cannot make room. If any row in the ledger fails validation the command refuses with `store_unavailable` and changes nothing. [Amended by SPEC062 on 2026-12-04: after the unblock subcommand clears a blocking row, archive can select it, see ../../062-source-preparation-operator-unblock/contracts/operator.md.]

Preview fields: `candidates`, `retained`, `job_limit`, `archive_directory` (relative to the data directory), `would_change`.

A confirmed archive, inside one ledger write transaction:

1. creates a new file `preparation-jobs/archive/jobs-archive-<UTC yyyymmddTHHMMSSZ>-<8 hex>.jsonl` with exclusive creation; each line is a JSON object with the stored columns `job_id`, `source_key`, `plan_id`, `context_digest`, `payload` of one candidate, in rowid order;
2. flushes and syncs the file, reopens it, and compares every line with the selected rows;
3. deletes exactly those rows, checking the affected-row count;
4. commits.

Run it only when no preparation job is active: it holds the ledger write lock throughout, and a worker write that waits more than 1 second fails. After the archive, a status query for an archived job id answers `not_found`.

A failure in step 1 or 2 removes nothing; a file created by the failed run is deleted if it can be. A failure in step 3 or 4 rolls the ledger back and leaves the archive file, so no record exists only in a deleted state. Archive files are never rewritten, merged or read by any other feature.

Confirmed output: `archived`, `retained`, `archive_file` (relative), `archive_sha256`.

Both archive outputs carry `refusal`, null on success. Fixed archive refusal reasons: `store_unavailable` (ledger unreadable, an invalid row, or a failed delete or commit; `archive_file` then names the verified file that was kept), `unsafe_path` (the archive directory is not a plain directory inside the data directory), `archive_write_failed` (step 1 or 2 failed). With no candidates a confirmed run writes nothing and reports `archived` 0.

An archive file holds the complete stored records, including plans and owner tokens of finished jobs. Command output never includes them.

## Unchanged

MCP Tools 33 and 34: signatures, order, read-only inspection and messages. SQLite columns and `user_version`. Payload schema versions 1 and 2 and their key sets. The job limit of 1024 retained rows. Slot retention without an operator command.
