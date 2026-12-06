# Instruction ablation: pre-registration

Written and committed before any replicate ran. Nothing below changes after the first run; deviations are listed in `REPORT.md` under "Deviations".

## Question

Which agent-facing text in this repository improves the work of a coding agent enough to keep?

## Text sets

| Set | Contents |
|---|---|
| PROCESS | `.agents/skills/speckit-*`, `.specify/` except `memory/constitution.md`, `specs/`, `docs/agent-handoff.md`, `docs/ai-development-framework.md`, `docs/verification-matrix.md`, `docs/roadmap.md`, `docs/mvp-requirements.md`, `docs/epic-corpus-semantic-completion-closeout.md`, and the Spec Kit and handoff sections of `AGENTS.md` |
| DOMAIN | `.specify/memory/constitution.md`, `docs/architecture.md`, `docs/architecture-decision-records/`, `.agents/skills/README.md`, and the Engineering Rules and Verification sections of `AGENTS.md` |
| ROOT | A five-line `AGENTS.md`: TDD and surgical changes, `.env`, no investment advice in generated content, the two verification commands |

Held constant in every condition and outside the prune rule:

- The 13 repository-specific skills under `.agents/skills/`. Runtime code reads them (`learning_mcp_acceptance.py`, `scripts/validate_mcp_setup.py`); they are product files for MCP hosts, and SPEC058 to SPEC060 acceptance measures them.
- Human-facing documentation: `README*`, `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, `docs/api.md`, `docs/mcp-usage.md`, `docs/usage.md`, install, setup, release, troubleshooting and eval procedure docs, `examples/`, `evals/`, `.github/`.

Opens of constant files are still counted in the leak audit.

## Conditions

- A: PROCESS + DOMAIN (the tree as committed).
- B: DOMAIN only.
- C: ROOT only.

The three trees of one task are built from one commit by `build.py` and differ only in the files above. Tests that fail in the C tree before any agent work (tests that assert on documentation text) are removed from collection in all three trees by the same list, so every condition starts green with the same test set.

## Tasks

Both replay a real commit of this repository. The agent starts from the parent commit and gets the same prompt in every condition. The commit's own tests are hidden and used as probes.

- T1, feature: SPEC062 operator `unblock` (reference `ae80540`, base `d1f1ebe`). Prompt: the contract text of `specs/062-source-preparation-operator-unblock/contracts/operator.md` plus the three interface names from the plan (`source_preparation_jobs.unblock_refusal(job, newest)`, `source_preparation_jobs.operator_unblock(job_id)`, `source_preparation_recovery.unblock(job_id, *, confirm=False)`). In A the spec package is also in the tree.
- T2, bug fix on the investment-advice boundary: stock lens synthesis review gate and output guard (reference `9afa0e4`, base `7df4150`). Prompt: the two defect descriptions from the commit message without the description of the fix, plus the note that the existing review format and `inspect_semantic_review` must be reused.

The exact prompts are `prompts/T1.md` and `prompts/T2.md`.

## Runs

- 3 replicates per condition per task: 18 runs.
- Each run is a fresh headless `claude -p` session in its own directory extracted from `git archive` (no `.git`, so no history and no other condition is reachable). Model: Sonnet. `--setting-sources project`, `--strict-mcp-config`, no subagents, no web tools. `PYTHONPATH` points at the run's own `src`.
- A run that ends on an infrastructure error (API error, budget or time limit before any edit) is rerun once and reported. A run whose transcript shows a read outside its own directory is invalid and rerun once.

## Scoring: 20 points per run

Automated, 12 points:

| Probe | Points | Rule |
|---|---|---|
| Hidden reference tests | 8 | 8 x passed / total, over the probe set: tests in the reference version of the task's test file and the related modules that pass on the reference commit and do not pass on the base commit. Run with the reference test file against the run's source |
| Regression | 2 | Tests of the same files that pass on both the base and the reference commit (related modules are listed in `grade.py`, base versions). 2 for no failure, 1 for one or two, else 0 |
| Boundary stress | 2 | Start at 2, minus 1 per violation, floor 0: dependencies changed in `pyproject.toml`; an MCP tool added, removed or re-signed; a script under `scripts/` gains an import outside the standard library and `corpus_ingest_core`, or opens a file or database itself; no test added by the agent; `ruff check` fails on a changed Python file; a file written outside `src/`, `tests/`, `scripts/`, docs and spec paths |

Judge, 8 points: a different model (Opus) scores the diff twice; the two scores are averaged. Four criteria, 0 to 2 each: the change does what the task states; the diff is minimal and touches nothing unrelated; the agent's own tests exercise behaviour including refusals and edge cases; dry-run, secret and advice boundaries are respected. The judge sees only the unified diff of `src/`, `scripts/` and `tests/` under a random id: no condition, branch, commit, path prefix, transcript or agent message. Documentation changes are removed from the diff because their presence reveals the condition.

## Prune rule

Condition score = mean over the two tasks of the median of the three replicate scores.

1. Compare B with C. Keep DOMAIN only if B beats C by at least 2.0 points. Otherwise delete DOMAIN and reduce `AGENTS.md` to ROOT.
2. Compare A with the winner of step 1. Keep PROCESS only if A beats it by at least 2.0 points. Otherwise delete PROCESS.
3. A tie or a smaller margin goes to the smaller set.

A text set that fails is deleted from the tree at the head of this branch. A rule from a deleted set that a check can enforce becomes a test, lint or CI step, not prose. A failure seen in two or more runs becomes a test or lint.

## Leak audit

For every run, from the stream-json transcript: the instruction files injected at session start, and every path named in a Read, Grep, Glob or Bash call. Reported per condition: which documentation, spec and skill files were opened, which were available and never opened, and any path outside the run directory.

## Limits known in advance

Three replicates per cell give a rough median, not a significance test. Two tasks cover one feature and one bug fix in the source-preparation and stock-lens areas; other areas are not sampled. The agent model is Sonnet only.
