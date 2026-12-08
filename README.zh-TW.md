<p align="center">
  <img src="docs/logo.svg" width="64" height="64" alt="Corpus Ingestion Core logo">
</p>

<h1 align="center">Corpus Ingestion Core</h1>

<h3 align="center">每個答案，都註明是哪一秒說的。</h3>

<p align="center">
  把 podcast 與影片變成本機、帶時間戳的知識庫，讓你的 coding agent<br>
  能搜尋、能引用。MCP server 加上 agent skills。
</p>

<p align="center">
  <img src="docs/media/readme-hero-zh-TW.gif" width="100%"
    alt="有人問 agent 節目哪裡談到 harbour；agent 呼叫 search_transcripts 工具，拿到三筆附有集數與時間戳的命中結果，回答 SAMPLE-001 的 00:06:31，旁邊同時出現 00:06:31 對應的那一行字幕">
</p>

<p align="center"><sub>這是用真實輸出做成的動畫，不是螢幕錄影：工具呼叫與回傳結果都是從內附的範例語料實際擷取（<a href="docs/media/build_gifs.py">重建方式</a>）；提問與 agent 的措辭是依這些欄位寫好的腳本。</sub></p>

<table align="center">
  <tr>
    <td align="center" width="220"><h2>35</h2>個 MCP 工具<br><sub>搜尋、證據、工作流程；會寫入的一律先預覽</sub></td>
    <td align="center" width="220"><h2>0</h2>bytes 音訊離開你的機器<br><sub>用 faster-whisper 在本機轉錄</sub></td>
    <td align="center" width="220"><h2>3,500+</h2>個測試<br><sub>CI 跑在 Ubuntu 與 Windows，Python 3.11 與 3.12</sub></td>
  </tr>
</table>

<p align="center">
  <a href="https://github.com/norton77930/corpus-ingest-core/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/norton77930/corpus-ingest-core/tests.yml?branch=main&style=flat-square&labelColor=16181d&label=CI" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2ea44f?style=flat-square&labelColor=16181d" alt="MIT 授權"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-2ea44f?style=flat-square&labelColor=16181d" alt="Python 3.11 以上">
  <img src="https://img.shields.io/badge/works%20with-Claude%20Code-2ea44f?style=flat-square&labelColor=16181d" alt="支援 Claude Code">
</p>

<p align="center">
  <a href="#安裝"><b>安裝</b></a> · <a href="#運作方式">運作方式</a> · <a href="#為什麼不直接把逐字稿貼給-llm">比較</a> · <a href="#佐證">佐證</a> · <a href="README.md">English</a>
</p>

## 每個說法都能回到那一秒

<p align="center">
  <img src="docs/media/readme-trace-zh-TW.gif" width="100%"
    alt="有人問 agent GPU 是在哪裡被提到的；search_mentions 回傳附有證據時間戳的 industry mention，旁邊出現從 00:00:56 開始的字幕區塊，以及當時實際說出口的那句話">
</p>

三個月前聽到、只記得一半的 podcast 說法，通常就找不回來了。在這裡，每一筆抽出的
mention、摘要引文與搜尋結果，都保留**segment id、時間戳，以及當時真正說出口的那句話**，
所以答案能對應到音檔的某一秒，而不是一段轉述。時間戳是資料裡的欄位，不是要靠模型自己記對的東西。

## 在你的機器上執行

轉錄在本機進行：用 [faster-whisper](https://github.com/SYSTRAN/faster-whisper) 跑 CPU，
有 CUDA GPU 的話也能用 GPU。音檔、逐字稿、摘要與 SQLite 索引都放在你磁碟上的 `data/`
底下，而這個目錄已被 repository 忽略。MCP server 走 stdio，或只綁定 `127.0.0.1` 的
Streamable HTTP。

除非你明確啟用 LLM 步驟，否則什麼都不會離開這台機器；就算啟用，送出的也只是逐字稿文字，
絕不是音檔，而且要先經過明確確認與一字不差的成本確認字串
（見[證據優先，LLM 其次](#證據優先llm-其次)）。你自己的 agent 仍然看得到工具回傳的內容，
所以它所屬供應商的隱私條款，適用於它讀到的搜尋結果。

## 證據優先，LLM 其次

Deterministic 路徑是預設：直接從逐字稿 segments 做規則式抽取，不用網路、不用金鑰，
每次結果都一樣。LLM 詮釋是獨立、需要明確 opt-in 的一層：它寫入另一個檔案（`.semantic.md`），
被標記為 LLM 中間產物而不是 podcast 證據，必須先通過 deterministic review gate 才能被下游使用，
而且永遠不會覆蓋 deterministic 的結果。當一份研究 artifact 引用某一集時，
你分得出那個說法來自音檔，還是來自模型對音檔的解讀。
[兩條路徑的差異](#運作方式)。

## 讓你的 agent 驅動整條 pipeline

<p align="center">
  <img src="docs/media/readme-agent-zh-TW.gif" width="100%"
    alt="有人請 agent 摘要 SAMPLE-001，agent 呼叫 summarize_episode_extractive，拿到 dry_run 為 true、next_step 要求 confirm=true 的預覽，所以沒有寫入任何東西；接著改要 LLM 摘要，semantic_summarize_episode 回傳一份需要一字不差確認字串的預覽，agent 就停在那裡">
</p>

MCP server 提供與 CLI 相同的 core functions，而 [`.agents/skills/`](.agents/skills) 底下的
13 個 skill，負責把「你一句明確的要求」轉成「一次獲得授權的執行」：預覽、說明風險、問一次、
做一次、停下來。每個會寫檔、下載或花錢的 tool 都預設 `confirm=false`，只回傳 action plan
而不執行；會把逐字稿送給外部 provider 的 tool，還要求一段精確的 acknowledgement 字串。
沒有任何 tool 會在你不知情的狀況下重建搜尋索引。沒有 skill 的 agent 一樣叫得動每個 tool，
只是得多問你一次。[`docs/usage.md`](docs/usage.md) 把每個任務對應到它的 CLI 指令、
該怎麼跟 agent 說，以及適用的 skill。

## 為什麼不直接把逐字稿貼給 LLM？

把逐字稿貼進聊天視窗，拿來問一個簡短的一次性問題沒有問題。但當你要引用、要重複查、
要跨很多集搜尋，或需要保護內容隱私時，這個做法就不夠用了。

| 當你… | 把逐字稿貼給 LLM | Corpus Ingestion Core |
| :--- | :--- | :--- |
| 需要精確到秒的引用 | 答案的精確度，取決於貼上的文字與模型對它的記憶 | 每筆命中都以資料欄位帶著 `episode_ref`、`segment_id`、`timestamp` 與儲存下來的 `text` |
| 同一個問題問兩次 | 模型每次的回答可能不同 | 搜尋是對磁碟上檔案做的 SQLite FTS5：同一個查詢得到同樣的命中 |
| 問第二題、第三題、第十題 | 每次都要重新送出逐字稿，也要重新付費 | 查詢在本機對索引執行，沒有逐題成本；只有你 opt in 時才會用到 LLM |
| 內容需要保密 | 每次貼上，逐字稿都會送到供應商 | 除非你啟用 LLM 步驟，否則什麼都不會離開這台機器 |
| 想引用當時說的話 | 模型可能改寫，甚至編造一句引文 | 引文就是儲存下來的 segment 文字，可以回頭對照原始來源 |
| 答案橫跨很多集 | 很長的歷史資料放不進單一 context | 一份索引搜尋你已擷取的每一集 |

你的 agent 在寫回覆時仍可能引錯結果，所以才留著時間戳讓你核對。重點是：這個核對是做得到的。

## 30 秒試用

專案內附一份已經轉錄並建好索引的合成語料，不必先下載任何東西，搜尋與證據類工具立刻就會回答。
它是虛構的：沒有真實節目、逐字稿或音檔（[詳情](examples/README.md)）。
完成下方的[安裝](#安裝)後，在 repository 根目錄用 PowerShell 執行：

```powershell
$env:CORPUS_INGEST_DATA_DIR = "examples/sample-corpus/data"
$env:CORPUS_INGEST_CONFIG   = "examples/sample-corpus/podcasts.yaml"
python scripts/search_transcripts.py --podcast sample --query harbour --limit 3
python scripts/search_mentions.py --podcast sample --query GPU --mention-type industry --limit 2
python scripts/validate_transcript.py --podcast sample --episode SAMPLE-001
```

第一個指令會印出橫跨兩集的三筆命中，第一筆是（輸出已精簡）：

```json
{
  "podcast_id": "sample",
  "episode_ref": "SAMPLE-001",
  "title": "Harbour Robotics and the GPU hour",
  "segment_id": "16",
  "start": 391.5,
  "end": 434.0,
  "timestamp": "[00:06:31 - 00:07:14]",
  "text": "For Harbour Robotics that matters, because in this story their charging fleet runs overnight.",
  "highlighted_text": "For [[Harbour]] Robotics that matters, because in this story their charging fleet runs overnight."
}
```

第二個指令會印出兩筆 GPU 的 `industry` mention，各自帶著 `evidence_timestamp` 與
`evidence_text`；第三個指令回報 `"status": "valid"`，共 22 個 segments。
跑真實 pipeline 之前，記得取消這兩個變數
（`Remove-Item Env:CORPUS_INGEST_DATA_DIR, Env:CORPUS_INGEST_CONFIG`）。
bash 與 zsh 的寫法見 [`examples/README.md`](examples/README.md)。

## 安裝

需要 Python 3.11 以上。範例使用 PowerShell，其他 shell 同樣適用。

```powershell
git clone https://github.com/norton77930/corpus-ingest-core.git
cd corpus-ingest-core
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .[dev]
```

接著用你自己的 podcast 跑真實 pipeline。先在 `config/podcasts.yaml` 加入它的 profile
（核心程式不會寫死任何特定節目），然後：

```powershell
python scripts/list_episodes.py --podcast gooaye --limit 5
python scripts/download_episode.py --podcast gooaye --episode latest
python scripts/transcribe_episode.py --podcast gooaye --episode latest --model tiny --device cpu --compute-type int8
python scripts/summarize_episode.py --podcast gooaye --episode latest --mode extractive
python scripts/rebuild_cache.py --podcast gooaye --force
python scripts/search_transcripts.py --podcast gooaye --query 台積電 --limit 10
```

先用 `--model tiny` 把整條流程跑通；完整一集在 CPU 上很慢。確認沒問題後再換成
`--model small --device cuda --compute-type float16`。GPU 設定與移機方式見
[`docs/install-and-porting.md`](docs/install-and-porting.md)。

## 連接你的 agent

MCP server 會安裝成一個指令，所以 agent 一行就能接上，不必 clone：

```powershell
claude mcp add corpus-ingest-core -- uvx --from git+https://github.com/norton77930/corpus-ingest-core.git@v0.2.0 corpus-ingest-mcp
```

[`examples/`](examples/) 放了 Claude Desktop、Claude Code 與 Codex 可直接複製的設定、
一組可以試的 prompt，以及範例語料。從 clone 出來的專案確認接線是否正常：

```powershell
python scripts/validate_mcp_setup.py
python scripts/run_mcp_server.py
```

使用 LLM 的工具都是 opt-in，而透過 MCP 呼叫時，它們的設定來自 server 啟動時的環境，
不是由呼叫端決定：金鑰一律從 `API_KEY` 讀取，endpoint 則來自 `BASE_URL`
（或 `OPENAI_BASE_URL`）。這適用於 `main` 與下一個版本；上面的 `v0.2.0` tag 早於這項變更。
詳見 [`CHANGELOG.md`](CHANGELOG.md)（Unreleased）與 [`docs/api.md`](docs/api.md)
的環境變數一節。各 client 的設定：
[`docs/claude-mcp-setup.md`](docs/claude-mcp-setup.md)、
[`docs/codex-mcp-setup.md`](docs/codex-mcp-setup.md)、
[`docs/mcp-troubleshooting.md`](docs/mcp-troubleshooting.md)。

## 它產出什麼

一集會產出逐字稿（`.txt`、`.srt`、`.json`）、摘要、mention 索引，以及 SQLite 索引裡的一筆資料，
全都放在 `data/` 底下。上面那句話不是標語，而是資料本身的形狀：每一個抽出的 mention
都帶著它的來源段落。

```json
{
  "type": "industry",
  "text": "AI",
  "evidence": [
    {
      "segment_id": 9,
      "timestamp": "[00:02:30 - 00:02:58]",
      "text": "The interesting part is not the bill. It is that they moved the AI workload off rented capacity and onto hardware they own."
    }
  ]
}
```

所以「這集討論了 AI 基礎設施成本」永遠不需要你選擇相信：它可以還原成一個 segment id、
一個時間戳、以及當下真正說出口的那句話，再從那裡回到音檔的那一秒。
Deterministic 摘要也是同樣做法，引用段落而不是改寫它：

```text
  ## Timeline Summary

  ### 00:00:00 - 00:05:00

  - Representative segment:
    > Today we are talking about Harbour Robotics, a fictional company that
    > builds picking arms for fictional warehouses.
```

以上兩段都是真實輸出，取自 [`examples/sample-corpus/`](examples/sample-corpus)。
除此之外，pipeline 還會寫出 deterministic 研究 artifacts（episode intelligence、
產業鏈 mapping、external data boundary、stock lens），以及以 content digest 版本化的
verified research report bundle。

## 運作方式

```mermaid
flowchart TD
    RSS[RSS feed] --> DL
    VID[X / YouTube 影片] --> DL[音檔下載]
    DL --> ASR[faster-whisper<br/>本機轉錄]
    ASR --> VAL{逐字稿驗證}
    VAL -->|complete| DET[Deterministic<br/>抽取式摘要]
    VAL -->|complete| MEN[Mention 抽取<br/>規則式]
    VAL -->|opt-in| LLM[LLM 語意摘要<br/>OpenAI-compatible]
    DET --> IDX[(SQLite 索引<br/>FTS5 + LIKE fallback)]
    MEN --> IDX
    LLM --> REV[Deterministic<br/>review gate]
    REV --> IDX
    IDX --> MCP[FastMCP server<br/>stdio + loopback HTTP]
    MCP --> AGENT[AI agents<br/>Codex / Claude]
```

每個階段都讀取上一階段寫進 `data/` 的 artifacts，再寫出自己的。沒有隱藏狀態：
刪掉 SQLite cache，它可以從檔案完全重建，而這些檔案才是 source of truth。
MCP server 與 CLI 呼叫的是同一個 core，所以是同一份 registry、同一組守衛、兩種 transport。
更深入的說明見 [`docs/architecture.md`](docs/architecture.md)。

**兩條摘要路徑，是刻意分開的。** 當一份研究 artifact 引用某一集時，你必須知道那個說法
來自音檔本身，還是來自模型對音檔的解讀；把兩條路徑合併，會永久摧毀這個區分。

| | Deterministic 路徑 | LLM 路徑 |
| --- | --- | --- |
| 進入點 | `summarize_episode_extractive`（MCP）、`summarize_episode`（CLI 與 core） | `semantic_summarize_episode` |
| 方法 | 從 transcript segments 規則式抽取 | 對 transcript chunks 呼叫 OpenAI-compatible API |
| 網路 | 不需要 | 會把逐字稿文字送出這台機器 |
| 憑證 | 不需要 | API key（從 `API_KEY` 讀取），以及一段精確的成本確認字串 |
| 可重現性 | 同樣輸入永遠得到同樣輸出 | 不可重現 |
| 輸出檔 | `.md` | `.semantic.md` |

Deterministic 路徑的產出，可以離線只憑逐字稿重新推導出來；LLM 路徑的產出不行，
因此它被標記為 LLM 中間產物，而且要先通過 deterministic review gate。Mention 抽取遵循同樣的原則：
用 deterministic rules 掃描公司、ticker、產業、總經主題、crypto 與地點，
每筆 mention 都保留 timestamp evidence。它不是語意理解，也不宣稱自己是。

## 佐證

- **3,500+ 個測試**，每次 push 與 pull request 都在 Ubuntu 與 Windows、
  Python 3.11 與 3.12 上執行（[workflow](.github/workflows/tests.yml)）。同一個 workflow 還會跑
  ruff（lint 與 format）以及 Linux、Windows 兩種視角的 mypy，
  而且測試如果在 working tree 留下任何東西，整個 run 就會失敗。
- **Tool registry 是被釘住的。** 這 35 個工具與它們的順序由 contract test 斷言，
  文件中的工具數量一旦和實際 registry 不符，測試就會失敗。
- **範例語料也受測試把關。** 它的測試透過
  [30 秒試用](#30-秒試用)所用的同一批進入點讀取已提交的檔案，所以語料不會悄悄過期。
- **上面的動畫是用真實輸出重建的**，不是手工繪製：
  [`docs/media/`](docs/media) 放著擷取腳本與擷取下來的 JSON。
- 評測套件，用來確認 agent 在工具宣告的邊界內運作：
  [`docs/mcp-tool-use-eval.md`](docs/mcp-tool-use-eval.md)、
  [`docs/mcp-eval-prompts.md`](docs/mcp-eval-prompts.md)、
  [`docs/mcp-eval-report-template.md`](docs/mcp-eval-report-template.md)、
  [`docs/research-safety-eval.md`](docs/research-safety-eval.md)、
  [`docs/research-eval-prompts.md`](docs/research-eval-prompts.md)、
  [`docs/research-llm-smoke.md`](docs/research-llm-smoke.md)。guard test 對照表在
  [`docs/verification-matrix.md`](docs/verification-matrix.md)。

## 已知限制

- 沒有 Web UI、沒有排程、沒有 embedding 或 vector search。搜尋是關鍵字搜尋
  （SQLite FTS5 加 LIKE fallback），不是語意搜尋。
- Mention 抽取是依固定詞表做規則式比對。規則沒列到的它抓不到，也不理解上下文。
- 外部市場資料刻意限制在本機 fixture。沒有 live market API，要加入的話必須是一次明確且經過審查的決定。
- 轉錄的品質與速度取決於模型與硬體。完整一集在 CPU 上很慢；CUDA GPU 需要對應版本的
  cuBLAS 與 cuDNN 函式庫。
- LLM 摘要不可重現、可能錯得很有自信，而且（在你 opt in 時）會把逐字稿文字送給你設定的供應商。
- 來源是 RSS feed，加上單支 X 與 YouTube 影片；每種來源類型支援的進入點不同
  （見 [`docs/usage.md`](docs/usage.md)）。
- 範例語料是合成的、只有英文，而且它的 profile 不是 RSS feed，所以
  `list_episodes`、`get_episode` 與 `download_audio` 會拒絕它。
- 尚未發佈到 PyPI，請如上從 git 安裝。程式碼是以可攜為目標寫的，CI 涵蓋 Ubuntu 與 Windows，
  但最初是在 Windows 上開發，macOS 不在 CI 範圍內。

## 文件

如果你知道想做什麼、但不知道哪個指令或 tool 能做到，先看使用指南；其餘是參考資料。

- [`docs/usage.md`](docs/usage.md)：以任務為主的指南，列出每個常見任務的 CLI 指令、
  該怎麼跟 agent 說，以及對應的 skill
- [`examples/`](examples/)：agent 設定、可試的 prompt，以及合成的範例語料
- [`docs/api.md`](docs/api.md)：函式參考、輸出路徑、CLI 參考與 MCP tool registry，
  包含學習工作流程類工具、
  [workflow derivation lineage 契約](docs/api.md#workflow-derivation-lineage-tool-28)
  與 `query_source_content`
- [`.agents/skills/source-content-qa`](.agents/skills/source-content-qa/SKILL.md)：
  不經 SQLite，直接針對一份已備妥的 RSS、YouTube 或 X 逐字稿回答問題，附帶時間戳證據，
  並註明內容完整或僅部分（適用 host AI 的隱私與計費規則）；
  [quickstart](specs/056-source-content-query/quickstart.md)
- [`docs/architecture.md`](docs/architecture.md)：架構細節
- [`docs/install-and-porting.md`](docs/install-and-porting.md)：乾淨安裝與移機
- [`docs/mcp-usage.md`](docs/mcp-usage.md)：逐一 tool 的 MCP 說明
- [`docs/agent-handoff.md`](docs/agent-handoff.md)：專案狀態、spec 歷史，以及接手開發者的入口，
  包含
  [2026-08-19 session handoff](docs/agent-handoff.md#handoff--corpus-ingest-core-2026-08-19)
- [`docs/releasing.md`](docs/releasing.md)：如何發佈版本，以及它依賴的一次性 PyPI 設定
- [`docs/ai-development-framework.md`](docs/ai-development-framework.md)、
  [`docs/architecture-decision-records/README.md`](docs/architecture-decision-records/README.md)、
  [`AGENTS.md`](AGENTS.md)：變更分類與決策記錄
- [`CHANGELOG.md`](CHANGELOG.md)：每個版本改了什麼

## 參與貢獻

歡迎提 issue 與 pull request。請先讀 [`CONTRIBUTING.md`](CONTRIBUTING.md)，了解環境設定、
如何驗證一個變更、變更不可跨越的產品邊界，以及被雜湊釘選、不可編輯的檔案；
要私下通報漏洞，請看 [`SECURITY.md`](SECURITY.md)。新行為採 test-first 開發，
scripts 維持 thin：只負責解析參數並呼叫 `corpus_ingest_core`。`.env` 只存在本機，絕不可 commit。

```powershell
python -m pytest
python -m compileall src scripts
```

沒有 `--ignore` 清單：整套測試都會執行，而且應該全綠。

## 免責聲明

本專案整理 podcast 與影片內容供研究使用，**不構成投資建議**。它不提供買進、賣出或持有建議，
不提供目標價，不保證報酬，也不提供任何針對個人狀況的建議。摘要與抽出的 mention
可能不完整或有誤，LLM 產生的內容也可能在錯誤的同時看起來很有把握。
任何重要的事情，請回到原始音檔與第一手資料查證。

## 授權

MIT，見 [LICENSE](LICENSE)。`main` 上沒有 vendored 任何第三方原始碼；有一份
MIT 授權的快照仍保留在封存 tag 中，說明見
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。
