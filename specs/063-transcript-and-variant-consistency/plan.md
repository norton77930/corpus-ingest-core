# Implementation Plan: Transcript and title-variant consistency

Branch: spec-063-data-correctness | Date: 2026-12-05 | Spec: [spec.md](spec.md) | Status: Implemented; local verification complete

## Summary

Three fixes so one episode is read from one state: the transcript writer restores the previous TXT, SRT and JSON when a replace fails; the validator warns when the TXT or SRT does not match the JSON; the cache indexer, the extractive summarizer and the stock lens report each use one transcript or one mapping per episode, chosen by the existing canonical transcript resolver. No file is deleted, no schema changes, no cache rebuild is triggered.

## Technical Context

Python>=3.11, standard library only. No added dependency. Transcript, mapping, boundary, report and SQLite formats are unchanged. MCP tool names and signatures are unchanged.

## Constitution Check

II: all logic stays in Core; no script changes.
III: no new side effect; the transcript writer's failure path writes back only what was there before.
IV, VI, VII: no LLM, `.env`, investment advice or live market API.
VIII: no cache rebuild; a rebuilt cache may differ for episodes with title variants, and the operator decides when to rebuild.
IX: focused RED/GREEN per requirement, regressions, full checks, fresh-context code review.

All gates pass at design; constitution unchanged.

## Design and Paths

- `transcriber.py` `_write_transcript_outputs` (FR-001, FR-002): before the first replace, read the previous bytes of the three targets (absent is recorded as absent). Replace TXT, SRT, then JSON. On any exception after the first replace started, put the previous bytes back through a staged file and replace (remove a target that was absent), then re-raise: `OSError` as `TranscriptionFailedError` with the original failure, other exceptions unchanged. A failure while restoring raises `TranscriptionFailedError` that says the set may be inconsistent and lists the paths. `.part` handling under `preserve_partial_artifacts()` is unchanged.
- `validator.py` `validate_transcript` (FR-003): for a status of `valid`, `partial` or `empty`, compare the TXT and the SRT with what the transcriber's rendering produces from the JSON segments; add one warning per file that differs. The rendering functions move to a module both can import if a direct import would be circular. Status, problems and counts are unchanged.
- `cache.py` `index_episode` (FR-004): title, segments and stored paths come from the canonical resolver's selection, the same one `validate_transcript` used; no paths are stored when it selects none.
- `summarizer.py` (FR-005): reads the canonical resolver's selection.
- `storage.py` (FR-006): `find_transcript_asset_paths` removed once it has no production caller; tests that used it are updated to the canonical resolver.
- `stock_lens.py` `generate_stock_lens_report` (FR-007): mapping files are grouped by the `episode_ref` in their payload. A group of one is used as today. In a larger group, the file whose title equals the current canonical transcript identity's title is used and every other file gets a warning; when no file can be chosen, the whole group is left out with a warning.
- Tests: `tests/test_transcriber.py`, `tests/test_validator.py`, `tests/test_cache.py`, `tests/test_summarizer.py`, `tests/test_stock_lens_report.py`.
- Docs: `specs/README.md`, `AGENTS.md`, `docs/verification-matrix.md`.

## Compatibility

Existing transcripts need no migration. An older transcript whose TXT or SRT was rendered differently gets a new validator warning and nothing else. Corpora with one title per episode produce the same cache rows, summaries and stock lens reports as before.

## Verification and Delivery

Three slices. Slices 2 (cache, summarizer, storage) and 3 (stock lens) share no file and run side by side. Slice 1 (transcriber, validator) runs after them, because its new warning can reach the fixtures of other tests through `validate_transcript`. Then `code-reviewer` (restore on failure, selection consistency), then one full run: pytest, `ruff check`, `ruff format --check`, `mypy` for linux and win32, `compileall src scripts`. No count of the new warning on the real corpus and no cache rebuild is part of this delivery; the operator runs them.
