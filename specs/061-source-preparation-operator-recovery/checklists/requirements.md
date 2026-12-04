# Requirements Checklist: Source preparation operator recovery

- [x] Every functional requirement is testable and has at least one task.
- [x] Every success criterion is measurable on owned fixtures.
- [x] No requirement makes a release, retry, cleanup or purge automatic.
- [x] No MCP tool or Skill gains a way to release a slot or archive history.
- [x] Preview is zero-write for both subcommands.
- [x] Confirmation is bound to an exact job id and an explicit acknowledgement.
- [x] Row removal happens only after a verified archive write, in one transaction.
- [x] Existing slot-retention and capacity tests are named as unedited regressions.
- [x] The SPEC054 statements this feature amends are listed.
- [x] Open decisions are resolved and recorded with the approval date.
- [x] No LLM, network, `.env`, investment advice or live market API is involved.
