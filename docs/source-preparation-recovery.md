# Source preparation operator recovery

Operator procedure from [SPEC061](../specs/061-source-preparation-operator-recovery/spec.md). The exact interface is in its [contract](../specs/061-source-preparation-operator-recovery/contracts/operator.md).

Run every command in a terminal on the machine that owns the data directory, from the repository root, with the same data directory (`CORPUS_INGEST_DATA_DIR`) the MCP host uses. One operator acts at a time.

Nothing here is automatic. There is no MCP tool and no Skill that can release a slot or archive jobs. `inspect_source_preparation_job` stays read-only: it never frees a slot, even when its status is stale. An agent or Skill must not run these commands.

## When this applies

Use it when the one preparation slot stays occupied, or the store stops accepting jobs, and you have confirmed that no worker is running. Typical signs:

- `busy`: another job holds the slot.
- `worker_unconfirmed`: the job heartbeat is older than 120 seconds.
- A previous outcome is unconfirmed (`outcome_unconfirmed`, `previous_outcome_unconfirmed`): the launch result was never confirmed.
- A queued job that never started, because its worker died before it claimed the job.
- `capacity_exceeded`: the store holds the limit of 1024 jobs.

For the first four, use [release](#release-a-slot). For `capacity_exceeded`, use [archive](#archive-finished-jobs).

Release helps `previous_outcome_unconfirmed` only when the blocking job still holds the slot. A source whose last job failed with another reason and already released its slot is not unblocked by release (`slot_not_held`) or by archive (a row that still blocks its source is kept). This is a known limit that SPEC061 does not change.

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

## Archive finished jobs

Archive moves old finished rows out of the ledger so a full store admits jobs again.

Candidates are rows whose slot is released, except the newest row of a source when that row still blocks the source with `previous_outcome_unconfirmed` (status `failed` or `attention_required`, reason neither `launch_failed` nor `operator_released`). So archive never unblocks a source, and the last job of a finished source can be archived too. Rows that hold the slot are never candidates. If any row in the ledger fails validation, the command refuses with `store_unavailable` and changes nothing.

### 1. Preview

```powershell
python scripts/recover_source_preparation.py archive
```

Fields: `candidates` (rows that would move), `retained` (rows that would stay), `job_limit` (1024), `archive_directory` (relative to the data directory) and `would_change`. Nothing is written.

`retained` is the slot holder plus the rows that still block their source. If it equals `job_limit`, archive cannot make room: those sources stay blocked, which SPEC061 does not change.

### 2. Confirm

Run a confirmed archive only when no preparation job is active. It holds the ledger write lock while it writes and verifies the file, and a worker write that waits more than 1 second fails. A job that had already started writing files then ends `attention_required` (or stays stale if its final write also fails) and needs a release. A job that had not yet started writing files ends `failed` and frees the slot itself. Its source then stays blocked, and no operator command clears it. This is the known limit described in [When this applies](#when-this-applies).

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

A build older than this feature cannot read a row with reason `operator_released`. It reports `store_unavailable` for that row. Downgrade is not supported after a release.
