# Repository Agent Instructions

- Use TDD for new behavior and keep changes surgical.
- Never read, print or commit `.env`.
- Generated content must not give buy/sell/hold recommendations, target prices, guaranteed returns or personalized investment advice.

## Verification

Verify before claiming completion:

```powershell
python -m pytest
python -m compileall src scripts
```

## Agent skills

### Issue tracker

Specs and tickets live in GitHub Issues (`gh` CLI); `specs/` is a frozen record (ADR-0007). See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context; ADRs in `docs/architecture-decision-records/`. See `docs/agents/domain.md`.
