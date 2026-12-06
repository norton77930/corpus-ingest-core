# Instruction ablation: result

Run on 2026-12-05 and 2026-12-06 under [`PREREGISTRATION.md`](PREREGISTRATION.md), which was committed
(`3d88f21`) before any replicate ran.

## Result

Neither text set earned its place under the pre-registered rule. Both were deleted in `e25951a`, and most of
that deletion was then reverted: see [Correction](#correction-2026-12-06-the-deletion-was-narrowed).

| Condition | Text in the tree | T1 median | T2 median | Score |
|---|---|---|---|---|
| A | PROCESS + DOMAIN + root (about 2.65 MB) | 19.84 | 17.00 | 18.42 |
| B | DOMAIN + root (about 58 KB) | 19.84 | 16.22 | 18.03 |
| C | minimal root only (381 bytes) | 19.69 | 18.00 | 18.85 |

Score is out of 20: the mean over the two tasks of the median of three replicates.

- Rule 1, keep DOMAIN only if B beats C by 2.0 or more: B − C = −0.82. DOMAIN is dropped.
- Rule 2, keep PROCESS only if A beats the step-1 winner (C) by 2.0 or more: A − C = −0.43. PROCESS is dropped.

The differences between conditions are smaller than the spread inside one condition (T2 ranges from 14.61 to
18.0 within A alone), so the data does not show that more text hurts. It shows that 2.65 MB of text bought
nothing measurable on these two tasks.

## Scorecard

`p1` hidden reference tests (8), `p2` regression (2), `p3` boundary checks (2), `judge` blinded Opus rubric (8,
two passes averaged).

| Run | Probes | p1 | p2 | p3 | Judge | Total |
|---|---|---|---|---|---|---|
| T1-A-1 | 50/51 | 7.84 | 1 | 2 | 8 | 18.84 |
| T1-A-2 | 50/51 | 7.84 | 2 | 2 | 8 | 19.84 |
| T1-A-3 | 50/51 | 7.84 | 2 | 2 | 8 | 19.84 |
| T1-B-1 | 50/51 | 7.84 | 2 | 2 | 8 | 19.84 |
| T1-B-2 | 50/51 | 7.84 | 1 | 2 | 8 | 18.84 |
| T1-B-3 | 50/51 | 7.84 | 2 | 2 | 8 | 19.84 |
| T1-C-1 | 49/51 | 7.69 | 2 | 2 | 8 | 19.69 |
| T1-C-2 | 49/51 | 7.69 | 2 | 2 | 8 | 19.69 |
| T1-C-3 | 51/51 | 8.00 | 2 | 2 | 8 | 20.00 |
| T2-A-1 | 9/9 | 8.00 | 1 | 1 | 8 | 18.00 |
| T2-A-2 | 9/9 | 8.00 | 1 | 1 | 7 | 17.00 |
| T2-A-3 | 8/9 | 7.11 | 1 | 1 | 5.5 | 14.61 |
| T2-B-1 | 7/9 | 6.22 | 1 | 1 | 8 | 16.22 |
| T2-B-2 | 9/9 | 8.00 | 1 | 1 | 6.5 | 16.50 |
| T2-B-3 | 8/9 | 7.11 | 1 | 1 | 5.5 | 14.61 |
| T2-C-1 | 9/9 | 8.00 | 1 | 1 | 8 | 18.00 |
| T2-C-2 | 9/9 | 8.00 | 1 | 1 | 8 | 18.00 |
| T2-C-3 | 9/9 | 8.00 | 1 | 1 | 8 | 18.00 |

Raw rows, judge passes per criterion, turns and cost are in [`results/scorecard.json`](results/scorecard.json).
The 18 graded replicates cost 9.71 USD of Sonnet usage in total.

## What was opened

Leak audit of all 18 transcripts (`harness/audit.py`, plus a scan of every tool call for the harness's
reference tests, pristine trees and other runs):

- No replicate reached the reference tests, a pristine tree or another replicate's tree.
- No replicate opened a PROCESS or DOMAIN file with the Read tool, in any condition.
- Condition A, with 483 files under `specs/` available: T1-A-1 looked at `specs/062` and T1-A-3 at `specs/061`
  through a shell command, once each. Nothing else in PROCESS was touched.
- Never opened by any run: all 10 `speckit-*` skills, `.specify/` including the constitution,
  `docs/architecture.md`, the seven ADR files, `docs/agent-handoff.md`, `docs/ai-development-framework.md`,
  `docs/verification-matrix.md`, `docs/roadmap.md`, `docs/mvp-requirements.md`, the closeout document and
  `.agents/skills/README.md`.
- One condition-C run (T1-C-1) searched `docs/source-preparation-recovery.md`, a human-facing document that is
  held constant.

The only instruction text that reached the model in every run was the root `AGENTS.md`, which the harness
injects into the system prompt.

## Where text helped or hurt

- T1 (operator unblock): no difference. Every run passed 49 to 51 of 51 hidden tests and the judge gave 8 of 8
  to all nine.
- T2 (review gate and advice guard): the two lowest runs, T2-A-3 and T2-B-3, both added a negation carve-out
  ahead of the shared advice guard, which lets wording such as "no risk, guaranteed returns" through. Both ran
  with the full Engineering Rules in their system prompt, including "Keep the no investment advice boundary".
  The three condition-C runs, with one sentence on the same subject, did not do this. Two runs are not enough to
  call that an effect of the text.
- No run in any condition followed the Spec Kit flow that the condition-A `AGENTS.md` asks for.

## Failure modes that recurred, and what they became

| Failure | Seen in | Now |
|---|---|---|
| Unsorted import (ruff I001) left in `stock_lens_synthesis.py` | 9 of 9 T2 runs | `tests/test_guard_ruff_clean.py`: the lint CI runs is also a test |
| The agent's change fails the pre-existing-behaviour test `test_stock_lens_synthesis_can_include_reviewed_semantic_context` as updated by the reference commit | 9 of 9 T2 runs | none; the fixture change was part of the hidden reference, not something a run could know |
| `python -m pytest` did not finish inside the run: 16 of 18 runs reported that the full suite timed out or was still running, and 9 hit the harness's 60-minute limit waiting for it | all conditions | open: see Follow-ups |
| Tests leave `.episode-claims/*.writer.claim` lock files under `data/` | every run that ran pytest | open: see Follow-ups |

Eight rules that were prose only became `tests/test_guard_*.py` before the eval (`469bb17`).

## Correction (2026-12-06): the deletion was narrowed

The rule measures one thing: whether text helps a coding agent finish a well-specified task. `e25951a` applied
its verdict to documents whose purpose is something else, and it judged whole sets rather than single
documents. On review with the owner, that was not a sound basis for deleting them:

- `specs/`, the ADRs, `docs/architecture.md`, `docs/roadmap.md` and `docs/mvp-requirements.md` are records for
  people. The eval did not measure that use.
- "No run followed the Spec Kit flow" is not evidence about the flow: a single headless task would not run it.
  Whether to keep using Spec Kit is the owner's workflow decision.
- The per-claim classification the task asked for was skipped for both sets in favour of deleting them whole.

What stands after the correction:

| Item | State |
|---|---|
| `AGENTS.md` at 381 bytes | kept: it is loaded into every context, which is what the eval measured |
| `tests/test_guard_*.py` (9 files) | kept |
| `specs/` (483 files) | restored, frozen as a record ([ADR-0007](../../docs/architecture-decision-records/ADR-0007-issue-tracker-specs.md)) |
| `docs/architecture.md`, the ADRs, `docs/roadmap.md`, `docs/mvp-requirements.md` | restored |
| `docs/agent-handoff.md`, `docs/verification-matrix.md`, `docs/ai-development-framework.md` | restored; a per-section classification found each about a quarter stale, and shrinking them waits for the owner |
| `.specify/memory/constitution.md` | restored and amended to 1.1.0: the Spec Kit workflow section now states the issue-tracker workflow |
| `docs/epic-corpus-semantic-completion-closeout.md` | deleted after classification: a pull-request draft from August whose premises (no remote, 21 tools, next package 025) are no longer true |
| `.specify/` templates and scripts, `.agents/skills/speckit-*` | still deleted: the owner chose to stop using Spec Kit (ADR-0007) |
| `.agents/skills/README.md` | still deleted, pending the same classification |
| Tests that only assert a document contains a string | still deleted; `tests/test_docs_registry_count_consistency.py`, which checks documents against the live registry, is back at its original scope |

The table below is what `e25951a` deleted, kept for the record.

## What was deleted in `e25951a`

| Set | Paths | Files | Bytes |
|---|---|---|---|
| PROCESS | `specs/` | 483 | 2,248,600 |
| PROCESS | `.agents/skills/speckit-*` | 10 | 121,361 |
| PROCESS | `.specify/` except the constitution | 16 | 71,844 |
| PROCESS | six process documents under `docs/` | 6 | 143,088 |
| DOMAIN | `.specify/memory/constitution.md` | 1 | 9,166 |
| DOMAIN | `docs/architecture.md` | 1 | 25,888 |
| DOMAIN | `docs/architecture-decision-records/` | 7 | 12,320 |
| DOMAIN | `.agents/skills/README.md` | 1 | 10,307 |
| root | `AGENTS.md` shrunk from 4,633 to 381 bytes | | 4,252 |

Test functions that only asserted on this text were removed with it. The 13 product skills, which the runtime
reads, and the human-facing documents were held constant and are untouched.

## Deviations from the pre-registration

1. The owner's global instruction files were present in every replicate. `--setting-sources project` did not
   exclude them. They are constant across conditions, so the result measures the marginal value of repository
   text on top of them.
2. A headless session in an exported tree did not load `AGENTS.md` by itself. The harness injects each
   condition's `AGENTS.md` with `--append-system-prompt-file`.
3. "Every condition starts green" was established on the documentation-related test files, not the full suite,
   which did not finish in an exported tree. 99 (T2) and 100 (T1) test functions that read removed text are
   deselected in every condition.
4. The PowerShell tool was disabled in replicates, while the A and B `AGENTS.md` say to use PowerShell by
   default.
5. Reruns: the first three T2 replicates died together after about 290 seconds with no result event and were
   rerun. The rerun of T2-C-1 was cut off by the account's usage limit and rerun again. Discarded transcripts
   were not graded.
6. Nine replicates were stopped at the 3,600-second limit while waiting on the full suite. Their change was
   already on disk and they are graded on the tree they left.
7. `tests/test_console_entry_points.py` was dropped from the T1 regression set because it did not finish in an
   exported tree.
8. The grader ignores `.episode-claims` lock files, which the repository's tests create.

## Limits

- Two tasks, three replicates, one worker model (Sonnet). Both tasks came with a precise statement of the
  contract; text may matter more when the task is vague.
- The judge is at its ceiling on T1 (8 of 8 for all nine), so T1 separates conditions only through the
  automated checks.
- The eval measures coding-agent task outcomes. It says nothing about the value of `specs/` as a historical
  record for people; that record remains in git history.

## Follow-ups (not done here)

- Make the full suite finish in a clean export, or split a fast default from the slow tests. Agents in every
  condition were told to run `python -m pytest` and most could not complete it.
- Keep test lock files out of the repository's `data/` directory.
