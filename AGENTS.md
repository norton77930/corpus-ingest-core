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
