# Source preparation operator recovery

Operator procedure from [SPEC061](../specs/061-source-preparation-operator-recovery/spec.md). The exact interface is in its [contract](../specs/061-source-preparation-operator-recovery/contracts/operator.md).

[SPEC062](../specs/062-source-preparation-operator-unblock/spec.md) adds the `unblock` subcommand for a source whose last job failed. Its interface is in its [contract](../specs/062-source-preparation-operator-unblock/contracts/operator.md).

Run every command in a terminal on the machine that owns the data directory, from the repository root, with the same data directory (`CORPUS_INGEST_DATA_DIR`) the MCP host uses. One operator acts at a time.

Nothing here is automatic. There is no MCP tool and no Skill that can release a slot, unblock a source or archive jobs. `inspect_source_preparation_job` stays read-only: it never frees a slot, even when its status is stale. An agent or Skill must not run these commands.

## When this applies

Use it when the one preparation slot stays occupied, or the store stops accepting jobs, and you have confirmed that no worker is running. Typical signs:

- `busy`: another job holds the slot.
- `worker_unconfirmed`: the job heartbeat is older than 120 seconds.
- A previous outcome is unconfirmed (`outcome_unconfirmed`, `previous_outcome_unconfirmed`): the launch result was never confirmed.
- A queued job that never started, because its worker died before it claimed the job.
- A source answers `previous_outcome_unconfirmed` and its last job is `failed` with the slot already free.
- `capacity_exceeded`: the store holds the limit of 1024 jobs.

For the first four, use [release](#release-a-slot). For a source whose last job is `failed` with the slot already free, use [unblock](#unblock-a-source). For `capacity_exceeded`, use [archive](#archive-finished-jobs).

Release helps `previous_outcome_unconfirmed` only when the blocking job still holds the slot. It does not help a source whose last job already released its slot (`slot_not_held`). Use unblock for that case.

## Check that no preparation worker is running

The worker script is `scripts/run_source_preparation_worker.py`. List processes that run it. An empty list is what you want.

PowerShell:

```powershell
Get-CimInstance Win32_Process |
  Where-Object { $_.CommandLine -like '*run_source_preparation_worker.py*' } |
  Select-Object ProcessId, CreationDate, CommandLine
```

POSIX:

```sh
pgrep -af run_source_preparation_worker.py
```

If a worker is running, let it finish or stop it yourself. The recovery command never ends a process.

Process observation is local to the host and process-id namespace where the command runs. A worker that runs in WSL or a container looks `not_running` from Windows PowerShell, so run the check and the recovery command where the worker ran. On POSIX, a killed worker that its parent has not yet reaped (a zombie) still reads as `running`.

## Release a slot

Release frees the slot of one named job. Use the `job_id` from the status result: 32 lowercase hex characters.

### 1. Preview

Without `--confirm` the command writes nothing.

```powershell
python scripts/recover_source_preparation.py release <job_id>
```

Output is one JSON object. Exit code 0 means a preview or a completed change. Exit code 1 means a refusal or an unavailable store.

| Field | How to read it |
| --- | --- |
| `job_id` | The job this preview is about. |
| `status`, `stage`, `reason` | The stored outcome and where the job stopped. |
| `slot_state` | `reserved` or `active` means the job holds the slot. `released` means it does not. |
| `heartbeat_age_seconds` | Seconds since the worker last wrote. Release needs more than 120. |
| `worker_pid` | The process id the worker recorded. It can be empty. |
| `worker_process` | `not_recorded`, `not_running`, `running` or `unknown`. This is an observation, not proof. `unknown` is treated like `running`. |
| `leftover_partial_files` | File names for this episode that contain `.part`, `.old` or `.wfderive.`. They are only listed. |
| `releasable` | `true` only if no refusal applies. |
| `refusal` | `null`, or one fixed reason from the next table. |
| `would_change` | What a confirmed run would store. |

### 2. Refusal reasons

Checks run in this order. The first one that applies is reported. A refusal changes nothing.

| Reason | What it means and what to do |
| --- | --- |
| `invalid_request` | The job id is not 32 lowercase hex characters, or an acknowledgement does not match. Copy the id exactly. |
| `not_found` | No such job. Check the id. |
| `store_unavailable` | The ledger cannot be read, or the row is invalid. Do not edit the store by hand. Report it. |
| `slot_not_held` | The slot of this job is already released. Nothing to do. |
| `clock_ambiguous` | A stored time of the job is in the future. Check the machine clock. Do not release until the clock is right. |
| `heartbeat_fresh` | The heartbeat is not older than 120 seconds. The worker may still be alive. Wait, then preview again. |
| `worker_running` | The recorded process is `running` or `unknown`. Check it with the commands above. If it is a real preparation worker, wait or stop it yourself. If it is an unrelated process that reused the id, repeat with `--pid-reused-ack <pid>` (see step 3). |
| `acknowledgement_required` | You used `--confirm` without `--worker-stopped-ack` equal to the job id. |

### 3. Confirm

Confirmation needs the exact job id twice. The second one states that you checked and the worker has stopped.

```powershell
python scripts/recover_source_preparation.py release <job_id> --confirm --worker-stopped-ack <job_id>
```

If the recorded process id now belongs to something else, and only then, add the id you verified:

```powershell
python scripts/recover_source_preparation.py release <job_id> --confirm --worker-stopped-ack <job_id> --pid-reused-ack <pid>
```

POSIX shells use the same arguments.

The command re-reads the row and repeats every check inside one ledger write transaction.

### What changes

- The row stays in history with `status=failed`, `reason=operator_released`, `slot_state=released` and a new `updated_at`.
- Every other field stays as it was, including `heartbeat_at`, `worker_pid`, `stage` and the plan.
- A late update or claim by the old worker is refused with `owner_unavailable`.
- The slot is free, so the next preparation request for any source is no longer refused as `busy`. It can still be refused for other reasons, for example `capacity_exceeded` or leftover partial files (`partial_artifacts`).
- A worker that is in fact still alive does not stop at once. It checks the ledger only at stage boundaries, so it finishes its current stage (download, transcription or run report) and keeps writing files until then, while another job may already be admitted. This is why the acknowledgement must be true.
- A new request for the same source is no longer blocked by `previous_outcome_unconfirmed` because of this job.

### What never changes

- No process is ended.
- No file is deleted. Media, transcripts and partial files stay.
- No worker is started.
- A released job is never marked ready.

### Leftover partial files

`leftover_partial_files` only lists files. Partial artifacts still block a new attempt for the same source. Look at the listed files and handle them yourself before you retry that source. The command does not remove them.

## Unblock a source

Unblock clears the block on one source whose last preparation job failed and already freed its slot. Use the `job_id` from the status result: 32 lowercase hex characters.

Use it when a new preparation of the source is refused with `previous_outcome_unconfirmed`, the last job of that source is `failed`, and [release](#release-a-slot) answers `slot_not_held`. Causes are ordinary: a missing transcription runtime, a plan that changed before the worker started, or a ledger write that waited too long.

No worker check is needed. A job that recorded `failed` with a released slot wrote that outcome as its worker's last ledger action. There is no acknowledgement flag.

### 1. Preview

Without `--confirm` the command writes nothing.

```powershell
python scripts/recover_source_preparation.py unblock <job_id>
```

Output is one JSON object. Exit code 0 means a preview or a completed change. Exit code 1 means a refusal or an unavailable store.

| Field | How to read it |
| --- | --- |
| `job_id` | The job this preview is about. |
| `status`, `reason` | The stored outcome. After a confirmed run `reason` is `operator_released`. |
| `slot_state` | `released` is required. `reserved` or `active` means the job holds the slot. |
| `updated_at` | When the row was last written. |
| `newest_of_source` | `true` if this is the newest job of its source, `false` if a newer one exists, `null` if the job is unknown. |
| `leftover_partial_files` | File names for this episode that contain `.part`, `.old` or `.wfderive.`. They are only listed, as in release. |
| `unblockable` | `true` only if no refusal applies. |
| `refusal` | `null`, or one fixed reason from the table below. |
| `would_change` | `true` or `false`: whether a confirmed run would change the job. In a preview it equals `unblockable`. |
| `changed` | `true` only after a completed confirmed run. |
| `previous_reason` | `null` in a preview. After a confirmed run, the reason the job had before the change. |

A job is unblockable when all of these hold:

1. its slot is released;
2. its status is `failed`;
3. it is the newest job of its source;
4. its reason is neither `launch_failed` nor `operator_released`, so it blocks its source.

#### Refusal reasons

Checks run in this order. The first one that applies is reported. A refusal changes nothing, and fields that cannot be read are `null`.

| Reason | What it means and what to do |
| --- | --- |
| `invalid_request` | The job id is not 32 lowercase hex characters. Copy the id exactly. |
| `not_found` | No such job, or no store. Check the id and the data directory. |
| `store_unavailable` | The ledger cannot be read, or the row is invalid. Do not edit the store by hand. Report it. |
| `slot_held` | The job still holds the slot. Use [release](#release-a-slot). |
| `not_newest` | A newer job of the same source exists, and that job decides whether the source is blocked. Look at the newest job of that source. |
| `not_blocking` | The status is not `failed`, or the reason is `launch_failed` or `operator_released`. The job does not block its source. There is nothing to unblock. |

A job with status `attention_required` and a released slot can exist only in a hand-edited store. Unblock answers `not_blocking` for it and release answers `slot_not_held`, and no operator command clears that row.

### 2. Confirm

```powershell
python scripts/recover_source_preparation.py unblock <job_id> --confirm
```

The command re-reads the row and repeats every check inside one ledger write transaction.

Note `previous_reason` from the output before you do anything else. The stored row no longer shows the original failure reason, so the output is the only place it is shown afterwards.

What changes:

- The row stays in history with `reason=operator_released` and a new `updated_at`.
- `status` stays `failed` and `slot_state` stays `released`. Every other field stays as it was, including `stage`, `heartbeat_at`, `worker_pid` and the plan.
- Admission no longer answers `previous_outcome_unconfirmed` for that source because of this job.
- [Archive](#archive-finished-jobs) can now move the row like any other finished row that does not block its source.

What never changes:

- No process is ended and no worker is started. Request the preparation of the source again afterwards.
- No file is deleted. Leftover partial files still block a new attempt for the same source. `leftover_partial_files` tells you what still blocks. Handle those files yourself before you retry, as described under [Leftover partial files](#leftover-partial-files).
- The slot is never touched.

## Archive finished jobs

Archive moves old finished rows out of the ledger so a full store admits jobs again.

Candidates are rows whose slot is released, except the newest row of a source when that row still blocks the source with `previous_outcome_unconfirmed` (status `failed` or `attention_required`, reason neither `launch_failed` nor `operator_released`). So archive never unblocks a source, and the last job of a finished source can be archived too. Rows that hold the slot are never candidates. If any row in the ledger fails validation, the command refuses with `store_unavailable` and changes nothing.

### 1. Preview

```powershell
python scripts/recover_source_preparation.py archive
```

Fields: `candidates` (rows that would move), `retained` (rows that would stay), `job_limit` (1024), `archive_directory` (relative to the data directory) and `would_change`. Nothing is written.

`retained` is the slot holder plus the rows that still block their source. If it equals `job_limit`, archive cannot make room until those sources are cleared. A source blocked by a job that is `failed` with its slot already free can be cleared with [unblock](#unblock-a-source). After that, archive can move the row.

### 2. Confirm

Run a confirmed archive only when no preparation job is active. It holds the ledger write lock while it writes and verifies the file, and a worker write that waits more than 1 second fails. A job that had already started writing files then ends `attention_required` (or stays stale if its final write also fails) and needs a release. A job that had not yet started writing files ends `failed` and frees the slot itself. Its source then stays blocked until the operator clears it with [unblock](#unblock-a-source), as described in [When this applies](#when-this-applies).

```powershell
python scripts/recover_source_preparation.py archive --confirm
```

In one ledger write transaction the command:

1. creates a new file `preparation-jobs/archive/jobs-archive-<UTC yyyymmddTHHMMSSZ>-<8 hex>.jsonl` under the data directory, one JSON line per candidate row;
2. flushes and syncs it, reopens it and compares every line with the selected rows;
3. deletes exactly those rows;
4. commits.

Output: `archived`, `retained`, `archive_file` (relative) and `archive_sha256`. Keep the file. Archive files are never rewritten, merged or read by any other feature. After the archive, a status query for an archived job id answers `not_found`; the record is in the archive file.

Both outputs carry a `refusal` field, null on success. The command exits 1 when it is set:

| Refusal | Meaning | What to do |
|---|---|---|
| `store_unavailable` | The ledger cannot be read, a row is invalid, or the delete or commit failed. | Nothing was removed. If `archive_file` is set, that verified file was kept; run the command again. |
| `unsafe_path` | `preparation-jobs/archive` is not a plain directory inside the data directory. | Inspect that path yourself. |
| `archive_write_failed` | The file could not be written or did not read back identical. | Nothing was removed. Check disk space and permissions, then run it again. |

If the write or comparison fails, no row is removed. If the delete or commit fails, the ledger rolls back and the archive file stays, so no record exists only in a deleted state. A run interrupted after the file was written leaves that file and an unchanged ledger; the next run writes a second file with the same rows.

An archive file holds the complete stored records of the archived jobs, including their plans and internal owner tokens. The command output never shows these. Treat the file like the ledger itself: keep it inside the data directory and do not share it.

The job limit still counts retained rows. Archiving does not raise it.

## Compatibility

A build older than this feature cannot read a row with reason `operator_released`. It reports `store_unavailable` for that row. Downgrade is not supported after a release or an unblock, which store the same reason.
