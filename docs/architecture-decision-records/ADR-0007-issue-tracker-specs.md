# ADR-0007: Spec 放 issue tracker，`specs/` 凍結

## Status

Accepted（2026-12-06）。取代 [ADR-0006](ADR-0006-spec-kit-governance.md)。

## Context

ADR-0006 要求新功能走 full Spec Kit flow，產出放 `specs/<feature>`。到 SPEC062 為止累積 54 個 package、483 個檔、約 2.25 MB，另有約 20 個測試檔只檢查這些文件含有特定字串。

2026-12 的 instruction ablation（[`evals/instruction-ablation/REPORT.md`](../../evals/instruction-ablation/REPORT.md)）量了這些文字對 coding agent 的效益：兩個需求明確的任務、每個條件三次執行，repo 內有無 `specs/` 與 Spec Kit 流程文字，分數沒有可量測的差異；18 次執行中 `specs/` 只被查看兩次。

這個實驗只量 agent 完成任務的結果，沒有量 `specs/` 作為開發紀錄對人的價值。所以它支持「不再用這個流程產生新文件」，不支持「刪除既有紀錄」。

## Decision

- 新功能的 spec 與 tickets 放 issue tracker，不放 repo。流程是先對齊需求、寫 spec、拆 tickets，再逐一以 TDD 實作。
- `specs/` 凍結為歷史紀錄：保留、不新增 package、不再用測試鎖定其字串。
- 移除 Spec Kit 工具：`.specify/` 的 templates 與 scripts、`.agents/skills/speckit-*`。
- 需要長期遵守的規則寫成測試或 lint；`AGENTS.md` 只留無法機械檢查的判斷。
- 架構決策繼續寫在本目錄。

## Consequences

- `docs/roadmap.md`、`docs/architecture.md`、`docs/agent-handoff.md` 中提到 Spec Kit 流程與 `$speckit-*` 指令的段落是歷史敘述，不是現行指引。
- `.specify/memory/constitution.md` 的「Spec Kit Development Workflow」段落改寫為「Development Workflow」（v1.1.0）；v1.2.0 再刪除原則 IX 中「文件階段必須有 docs test 鎖定指引」的要求。
- 舊 spec 的內容仍可在 `specs/` 查閱，但不保證與現行程式碼一致。

## Guardrails & Tests

- `tests/test_guard_*.py` — 原本只存在於文字的工程規則。
- `tests/test_docs_registry_count_consistency.py` — 文件中的工具數量宣告必須符合 live registry 或標示為歷史。
