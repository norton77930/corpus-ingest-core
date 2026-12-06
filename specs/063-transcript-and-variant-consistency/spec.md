# Feature Specification: Transcript and title-variant consistency

Date: 2026-12-05 | Status: Approved 2026-12-05; implemented; local verification complete | Branch: spec-063-data-correctness

## Context

A code audit found three places where one episode can be read from two different
states at once. None of them loses a file. Each lets a later step work on
content that does not belong together, without an error.

1. **Transcript write.** `transcriber._write_transcript_outputs` writes three
   `.part` files, then replaces the TXT, the SRT and the JSON one after another.
   Each replace is atomic; the set is not. When the second or third replace
   fails (on Windows, a file held open by another program for longer than the
   two-second retry), the new TXT sits beside the old SRT and JSON. Nothing is
   restored. The validator checks the TXT and SRT only for existence and
   non-emptiness, so the mixed set is `valid`, and the next run without `--force`
   answers "already exists". The extractive summarizer reads the TXT; everything
   else reads the JSON.
2. **Two transcript selectors.** `validate_transcript` picks the transcript by
   canonical identity (payload identity, then the episode seed).
   `storage.find_transcript_asset_paths` picks the first `{ref}__*.json` by sort
   order with no check. `cache.index_episode` and `summarizer` call both. When
   an episode has more than one title variant and the seed names one that is not
   first in sort order, or the first file fails the identity check, the cache
   row holds the status and counts of one file and the title, segments and paths
   of the other; the summarizer validates one file and summarizes the other.
3. **Stock lens counts every variant.** A mapping file is named
   `{ref}__{title}.industry-map.json`, and no writer removes the file of an
   earlier title. `generate_stock_lens_report` reads every mapping file of the
   podcast with no grouping by episode, so an episode whose title changed is
   counted once per variant in the evidence lists, the counts, the verification
   needs and the input lineage.

## User Scenarios & Testing

### US1 — A failed transcript write leaves the previous transcript (P1)

The operator re-transcribes an episode with `--force`. A replace fails part way.

- **Given** a complete transcript on disk, **when** any of the three replaces
  fails with `OSError`, **then** all three files hold their previous content,
  the `.part` files are removed, and the caller gets `TranscriptionFailedError`
  naming the original failure.
- **Given** no transcript on disk, **when** a replace fails, **then** no TXT,
  SRT or JSON target is left behind.
- **Given** a failure while restoring, **then** the error says the transcript
  may be inconsistent and names the files; it does not report success.

### US2 — A mixed transcript set is reported (P1)

The process died between replaces, so US1 could not run.

- **Given** a TXT whose content is not what the JSON segments produce, **when**
  the transcript is validated, **then** the result carries a warning that names
  the file and says the TXT does not match the JSON. The same holds for the SRT.
- The status is unchanged in this specification (see Resolved Decisions, D2).

### US3 — One episode, one transcript, everywhere in one call (P1)

- **Given** two identity-valid title variants and a seed that names the one that
  is not first in sort order, **when** the cache indexes the episode, **then**
  status, counts, title, segments and stored paths all come from the seeded
  file.
- **Given** a first file that fails the identity check and a second that passes,
  **then** the cache row and the extractive summary both use the second.
- **Given** no identity-valid file and more than one raw file, **then** the
  cache row has status `missing` and no transcript paths, title or segments from
  any of them.

### US4 — Stock lens counts an episode once (P1)

- **Given** two mapping files for one episode ref, one of which has the title of
  the episode's current canonical transcript, **when** the report is generated,
  **then** only that one contributes evidence, counts, verification needs and
  lineage, and a warning names each ignored file.
- **Given** two mapping files for one ref and no way to tell which is current
  (no canonical transcript, or neither title matches it), **then** none of them
  contributes, and a warning names the ref and the files. The report is still
  written for the other episodes.
- **Given** one mapping file per ref, **then** the report is byte-identical to
  today's apart from `generated_at`.

### Edge Cases

- A transcript written before this change whose TXT was produced by an older
  format: it gets the US2 warning, nothing else changes for it.
- `preserve_partial_artifacts()` set: `.part` files are kept as today; targets
  are still restored.
- An exception that is not `OSError` during the write: targets are restored the
  same way and the exception propagates unchanged.
- A single raw transcript file that fails the identity check: the canonical
  resolver already returns it; behaviour is unchanged.

### Safety and Data Boundaries

- No file of an earlier title is deleted or renamed by this work.
- No cache rebuild is triggered; after this change the operator is told the
  cache may be stale until rebuilt.
- No change to the JSON schema of transcripts, mappings, boundaries or reports.
- No investment advice; no new external data source.

## Requirements

### Functional Requirements

- **FR-001** The transcript writer restores the previous TXT, SRT and JSON
  content (or removes targets that did not exist) when any step after the first
  replace fails, and the JSON is replaced last.
- **FR-002** A failed restore raises an error that says the set may be
  inconsistent and lists the affected paths.
- **FR-003** `validate_transcript` adds a warning when the TXT or the SRT does
  not equal the content derived from the JSON segments by the transcriber's own
  rendering functions. Status, problems and counts are unchanged.
- **FR-004** `cache.index_episode` takes title, segments and stored transcript
  paths from the file the canonical resolver selected. It stores no transcript
  paths when the resolver selects none.
- **FR-005** `summarizer` reads the transcript the canonical resolver selected.
- **FR-006** `storage.find_transcript_asset_paths` has no production caller
  left; it is removed, or kept only if a test shows a caller that needs it.
- **FR-007** `generate_stock_lens_report` uses at most one mapping per episode
  ref, chosen by the title of the current canonical transcript identity, and
  warns about every mapping it ignores.
- **FR-008** With no duplicate variants on disk, the outputs of the cache
  rebuild, the summarizer and the stock lens report are unchanged.

### Key Entities

- **Transcript set**: the TXT, SRT and JSON of one episode title.
- **Title variant**: a second artifact of the same kind for one episode ref
  under a different title.
- **Canonical transcript identity**: the transcript the existing resolver in
  `canonical_transcript.py` selects for an episode.

## Success Criteria

- **SC-001** A test that makes the second replace fail, and one that makes the
  third fail, find all three targets byte-identical to their state before the
  call. Both tests fail on today's code.
- **SC-002** A test with the seed-selects-non-first state shows one file's data
  in every cache column; it fails on today's code. The same state through the
  summarizer summarizes the seeded file.
- **SC-003** A test with two mapping variants shows each count equal to the
  one-variant report; it fails on today's code.
- **SC-004** The full suite passes; reports and cache rows of fixtures with no
  duplicate variants are unchanged.

## Resolved Decisions (operator approved the proposals on 2026-12-05)

- **D1 — Restore, not a new layout.** Keep the three flat files and restore the
  previous bytes on failure, as `audit_report_pair` does for two files.
  Alternative not chosen: publish each transcript as a directory, which changes
  every path reader and needs a migration.
- **D2 — A mixed set is a warning for now.** Making it `partial` would make the
  transcriber refuse the episode until `--force`, and would also flag every
  older transcript whose TXT was written in a slightly different format. This
  specification adds the warning only. Whether to raise it to a status is
  decided after the warning has been counted on the real corpus.
- **D3 — Unknown current variant is skipped, not fatal.** In US4, when the
  current mapping cannot be told apart, the episode is left out with a warning
  rather than failing the whole report.
- **D4 — Stale variants stay on disk.** Removing them is a destructive step and
  is left to a later, operator-run, dry-run-first command if wanted.

## Out of Scope

- The same first-in-sort-order selection for mentions, summaries, mappings and
  boundaries in `cache.py` and `corpus_index.py` (they warn about duplicates
  today); a shared "current variant" helper for those kinds.
- The two-replace report writers without restore (`run_report_io` and seven
  modules of the same shape).
- Performance work and duplicate-logic consolidation from the same audit.

## Assumptions

- `@episode_writer_claimed` keeps a second writer away from the same episode, so
  the restore does not race another transcriber. To be confirmed in the plan.
- The transcriber's TXT and SRT rendering is deterministic for given segments.
