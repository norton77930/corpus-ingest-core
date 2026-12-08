<p align="center">
  <img src="docs/logo.svg" width="64" height="64" alt="Corpus Ingestion Core logo">
</p>

<h1 align="center">Corpus Ingestion Core</h1>

<h3 align="center">Every answer cites the second it was said.</h3>

<p align="center">
  Turn podcasts and videos into a local, timestamped knowledge base your coding agent can<br>
  search and cite. An MCP server plus agent skills.
</p>

<p align="center">
  <img src="docs/media/readme-hero-en.gif" width="100%"
    alt="An agent is asked where the show talked about harbour; it calls the search_transcripts tool, gets three hits with episode refs and timestamps, answers with SAMPLE-001 at 00:06:31, and the matching subtitle line for 00:06:31 appears beside it">
</p>

<p align="center"><sub>An animation built from real output, not a screen recording: the tool call and its result were captured from the bundled sample corpus (<a href="docs/media/build_gifs.py">how it is rebuilt</a>); the question and the agent's wording are scripted from those fields.</sub></p>

<table align="center">
  <tr>
    <td align="center" width="220"><h2>35</h2>MCP tools<br><sub>search, evidence, workflows; anything that writes previews first</sub></td>
    <td align="center" width="220"><h2>0</h2>bytes of audio leave your machine<br><sub>transcribed locally with faster-whisper</sub></td>
    <td align="center" width="220"><h2>3,500+</h2>tests<br><sub>CI on Ubuntu and Windows, Python 3.11 and 3.12</sub></td>
  </tr>
</table>

<p align="center">
  <a href="https://github.com/norton77930/corpus-ingest-core/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/norton77930/corpus-ingest-core/tests.yml?branch=main&style=flat-square&labelColor=16181d&label=CI" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2ea44f?style=flat-square&labelColor=16181d" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-2ea44f?style=flat-square&labelColor=16181d" alt="Python 3.11 or newer">
  <img src="https://img.shields.io/badge/works%20with-Claude%20Code-2ea44f?style=flat-square&labelColor=16181d" alt="Works with Claude Code">
</p>

<p align="center">
  <a href="#install"><b>Install</b></a> · <a href="#how-it-works">How it works</a> · <a href="#why-not-paste-a-transcript-into-an-llm">Compare</a> · <a href="#evidence">Evidence</a> · <a href="README.zh-TW.md">繁體中文</a>
</p>

## Every claim points back to the second

<p align="center">
  <img src="docs/media/readme-trace-en.gif" width="100%"
    alt="An agent is asked where GPU was mentioned; search_mentions returns industry mentions with an evidence timestamp, and the subtitle block starting at 00:00:56 appears beside it with the sentence that was said">
</p>

A podcast claim you half-remember from three months ago is normally
unrecoverable. Here every extracted mention, summary quote and search hit keeps
the **segment id, the timestamp and the sentence that was actually said**, so an
answer resolves to a second of audio instead of a paraphrase. The timestamp is a
field in the data, not something a model has to get right.

## Runs on your machine

Transcription is local: [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
on CPU, or on a CUDA GPU if you have one. Audio, transcripts, summaries and the
SQLite index live under `data/` on your disk, which the repository ignores. The
MCP server speaks stdio, or Streamable HTTP bound to `127.0.0.1` only.

Nothing leaves the machine unless you opt in to an LLM step, and then it is
transcript text, never audio, behind an explicit confirmation and an exact cost
acknowledgement (see [Evidence first, LLM second](#evidence-first-llm-second)).
Your own agent still sees what a tool returns, so its provider's privacy terms
apply to the search results it reads.

## Evidence first, LLM second

The deterministic path is the default: rule-based extraction straight from the
transcript segments, no network, no key, the same output every time. LLM
interpretation is a separate, opt-in layer. It writes a different file
(`.semantic.md`), is labelled as an LLM intermediate rather than podcast
evidence, passes a deterministic review gate before anything downstream may use
it, and never overwrites the deterministic result. When a research artifact
cites an episode you can tell whether the claim came from the audio or from a
model's reading of it. [How the two paths differ](#how-it-works).

## Your agent drives the pipeline

<p align="center">
  <img src="docs/media/readme-agent-en.gif" width="100%"
    alt="An agent asked to summarise SAMPLE-001 calls summarize_episode_extractive and receives a preview with dry_run true and next_step confirm=true, so nothing is written; asked to use the LLM instead, semantic_summarize_episode returns a preview that requires an exact acknowledgement, and the agent stops there">
</p>

The MCP server exposes the same core functions the CLI uses, and 13 skills under
[`.agents/skills/`](.agents/skills) carry the protocol for turning one plain
request into one authorised run: preview, explain the risks, ask once, act once,
stop. Every tool that writes, downloads or spends money defaults to
`confirm=false` and returns an action plan instead of acting; tools that would
send transcript text to a provider also need an exact acknowledgement string.
No tool rebuilds the search index behind your back. An agent without the skills
can still call every tool, it just has to ask you twice.
[`docs/usage.md`](docs/usage.md) pairs each task with its CLI command, what to
say to an agent, and the skill that applies.

## Why not paste a transcript into an LLM?

Pasting a transcript into a chat is fine for one short, one-off question. It
stops working when you want to cite, repeat, search across many episodes, or
keep the content private.

| When… | Paste a transcript into an LLM | Corpus Ingestion Core |
| :--- | :--- | :--- |
| you need a citation to the second | the answer is only as precise as the pasted text and the model's recall of it | each hit carries `episode_ref`, `segment_id`, `timestamp` and the stored `text` as data fields |
| you ask the same question twice | a model can answer differently each time | search is SQLite FTS5 over the files on disk: the same query returns the same hits |
| you ask a second, third, tenth question | the transcript is sent again each time, and you pay for it again | queries run locally against the index at no per-question cost; an LLM is used only when you opt in |
| the content is private | the transcript goes to the provider on every paste | nothing leaves the machine unless you opt in to an LLM step |
| you want to quote what was said | a model can paraphrase or invent a quote | the quote is the stored segment text, so you can check it against the source |
| the answer spans many episodes | a long archive does not fit in one context | one index searches every episode you have ingested |

Your agent can still misquote a result when it writes its reply, so the
timestamp is there to be checked. The point is that the check exists.

## Try it in 30 seconds

A synthetic corpus ships already transcribed and indexed, so the search and
evidence tools answer before you have downloaded anything. It is fiction: no
real show, transcript or audio ([details](examples/README.md)). After the
[install](#install) below, from the repository root in PowerShell:

```powershell
$env:CORPUS_INGEST_DATA_DIR = "examples/sample-corpus/data"
$env:CORPUS_INGEST_CONFIG   = "examples/sample-corpus/podcasts.yaml"
python scripts/search_transcripts.py --podcast sample --query harbour --limit 3
python scripts/search_mentions.py --podcast sample --query GPU --mention-type industry --limit 2
python scripts/validate_transcript.py --podcast sample --episode SAMPLE-001
```

The first command prints three hits across both episodes; the first one is
(output trimmed):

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

The second prints two `industry` mentions of GPU, each with its
`evidence_timestamp` and `evidence_text`; the third reports
`"status": "valid"` with 22 segments. Unset both variables
(`Remove-Item Env:CORPUS_INGEST_DATA_DIR, Env:CORPUS_INGEST_CONFIG`) before
running the real pipeline. Bash and zsh equivalents are in
[`examples/README.md`](examples/README.md).

## Install

Requires Python 3.11 or newer. Examples use PowerShell; any shell works.

```powershell
git clone https://github.com/norton77930/corpus-ingest-core.git
cd corpus-ingest-core
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .[dev]
```

Then run the real pipeline on a podcast of your own. Add its profile to
`config/podcasts.yaml` (the core never hard-codes a show), then:

```powershell
python scripts/list_episodes.py --podcast gooaye --limit 5
python scripts/download_episode.py --podcast gooaye --episode latest
python scripts/transcribe_episode.py --podcast gooaye --episode latest --model tiny --device cpu --compute-type int8
python scripts/summarize_episode.py --podcast gooaye --episode latest --mode extractive
python scripts/rebuild_cache.py --podcast gooaye --force
python scripts/search_transcripts.py --podcast gooaye --query TSMC --limit 10
```

Start with `--model tiny` to verify the pipeline end to end; a full episode on
CPU is slow. Switch to `--model small --device cuda --compute-type float16` once
you know it works. GPU setup and moving the project to another machine are in
[`docs/install-and-porting.md`](docs/install-and-porting.md).

## Connect your agent

The MCP server installs as a command, so an agent can reach it in one line, with
no clone:

```powershell
claude mcp add corpus-ingest-core -- uvx --from git+https://github.com/norton77930/corpus-ingest-core.git@v0.2.0 corpus-ingest-mcp
```

[`examples/`](examples/) carries ready-to-copy configs for Claude Desktop, Claude
Code and Codex, a set of prompts to try, and the sample corpus. To check the
wiring from a clone:

```powershell
python scripts/validate_mcp_setup.py
python scripts/run_mcp_server.py
```

The LLM-backed tools are opt-in, and over MCP their settings come from the
environment the server is launched with, not from the caller: the key is always
read from `API_KEY`, and the endpoint from `BASE_URL` (or `OPENAI_BASE_URL`).
This applies to `main` and the next release; the `v0.2.0` tag above predates it.
See [`CHANGELOG.md`](CHANGELOG.md) (Unreleased) and the environment section of
[`docs/api.md`](docs/api.md). Per-client setup:
[`docs/claude-mcp-setup.md`](docs/claude-mcp-setup.md),
[`docs/codex-mcp-setup.md`](docs/codex-mcp-setup.md),
[`docs/mcp-troubleshooting.md`](docs/mcp-troubleshooting.md).

## What it produces

One episode yields transcripts (`.txt`, `.srt`, `.json`), a summary, a mention
index and a row in the SQLite index, all under `data/`. The claim above is the
shape of the data: every extracted mention carries the segments it came from.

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

So "the show discussed AI infrastructure costs" is never something you take on
trust: it resolves to a segment id, a timestamp and the sentence that was said,
and from there to that second of audio. The deterministic summary is built the
same way, quoting segments rather than paraphrasing them:

```text
  ## Timeline Summary

  ### 00:00:00 - 00:05:00

  - Representative segment:
    > Today we are talking about Harbour Robotics, a fictional company that
    > builds picking arms for fictional warehouses.
```

Both samples are real output from [`examples/sample-corpus/`](examples/sample-corpus).
Beyond that, the pipeline writes deterministic research artifacts (episode
intelligence, industry chain mapping, an external data boundary, a stock lens)
and verified research report bundles versioned by content digest.

## How it works

```mermaid
flowchart TD
    RSS[RSS feed] --> DL
    VID[X / YouTube video] --> DL[Audio download]
    DL --> ASR[faster-whisper<br/>local transcription]
    ASR --> VAL{Transcript<br/>validation}
    VAL -->|complete| DET[Deterministic<br/>extractive summary]
    VAL -->|complete| MEN[Mention extraction<br/>rule-based]
    VAL -->|opt-in| LLM[LLM semantic summary<br/>OpenAI-compatible]
    DET --> IDX[(SQLite index<br/>FTS5 + LIKE fallback)]
    MEN --> IDX
    LLM --> REV[Deterministic<br/>review gate]
    REV --> IDX
    IDX --> MCP[FastMCP server<br/>stdio + loopback HTTP]
    MCP --> AGENT[AI agents<br/>Codex / Claude]
```

Every stage reads artifacts the previous stage wrote to `data/` and writes its
own. There is no hidden state: delete the SQLite cache and it rebuilds from the
files, which are the source of truth. The MCP server and the CLI call the same
core, so there is one registry, one set of guards and two transports. Depth:
[`docs/architecture.md`](docs/architecture.md).

**Two summary paths, kept apart on purpose.** When a research artifact cites an
episode you need to know whether the claim came from the audio or from a model's
reading of it, and merging the paths would destroy that distinction for good.

| | Deterministic path | LLM path |
| --- | --- | --- |
| Entry point | `summarize_episode_extractive` (MCP), `summarize_episode` (CLI and core) | `semantic_summarize_episode` |
| Method | rule-based extraction from transcript segments | OpenAI-compatible API over transcript chunks |
| Network | none | sends transcript text off the machine |
| Credentials | none | API key read from `API_KEY`, plus an exact cost acknowledgement |
| Reproducibility | same input, same output, forever | not reproducible |
| Output file | `.md` | `.semantic.md` |

Anything the deterministic path produces can be re-derived offline from the
transcript alone. Anything the LLM path produces cannot, so it is labelled as an
LLM intermediate artifact and passes a deterministic review gate first. Mention
extraction follows the same rule: it scans for companies, tickers, industries,
macro topics, crypto and places with deterministic rules, and each mention keeps
timestamp evidence. It is not semantic understanding and does not claim to be.

## Evidence

- **3,500+ tests**, run on every push and pull request on Ubuntu and Windows,
  Python 3.11 and 3.12 ([workflow](.github/workflows/tests.yml)). The same
  workflow runs ruff (lint and format) and mypy on Linux and Windows views, and
  fails the run if the tests leave anything behind in the working tree.
- **The tool registry is pinned.** The 35 tools and their order are asserted by
  contract tests, and a test fails if a document's tool count drifts from the
  live registry.
- **The sample corpus is checked too.** Its tests read the committed files
  through the same entry points the commands in
  [Try it in 30 seconds](#try-it-in-30-seconds) use, so the corpus cannot go
  stale silently.
- **The animations above are rebuilt from real output**, not drawn by hand:
  [`docs/media/`](docs/media) holds the capture script and the captured JSON.
- Evaluation suites for checking that an agent stays within the tools'
  declared boundaries: [`docs/mcp-tool-use-eval.md`](docs/mcp-tool-use-eval.md),
  [`docs/mcp-eval-prompts.md`](docs/mcp-eval-prompts.md),
  [`docs/mcp-eval-report-template.md`](docs/mcp-eval-report-template.md),
  [`docs/research-safety-eval.md`](docs/research-safety-eval.md),
  [`docs/research-eval-prompts.md`](docs/research-eval-prompts.md),
  [`docs/research-llm-smoke.md`](docs/research-llm-smoke.md). The guard-test
  matrix is in [`docs/verification-matrix.md`](docs/verification-matrix.md).

## Known limitations

- No web UI, no scheduling, no embeddings or vector search. Search is keyword
  search (SQLite FTS5 with a LIKE fallback), not semantic.
- Mention extraction is rule-based against fixed vocabularies. It misses what
  its rules do not name and does not understand context.
- External market data is deliberately bounded to local fixtures. There is no
  live market API, and adding one would be an explicit, reviewed decision.
- Transcription quality and speed depend on the model and hardware. A full
  episode on CPU is slow; a CUDA GPU needs the matching cuBLAS and cuDNN
  libraries.
- LLM summaries are not reproducible, can be confidently wrong, and (when you
  opt in) send transcript text to the provider you configure.
- Sources are RSS feeds plus single X and YouTube videos; each source type
  supports a different set of entry points ([`docs/usage.md`](docs/usage.md)).
- The sample corpus is synthetic and English-only, and its profile is not an RSS
  feed, so `list_episodes`, `get_episode` and `download_audio` refuse it.
- Not published to PyPI yet; install from git as above. The code is written to
  be portable and CI covers Ubuntu and Windows, but it was developed on Windows
  first and macOS is not covered by CI.

## Docs

Start with the usage guide if you know what you want to do but not which command
or tool does it; the rest is reference.

- [`docs/usage.md`](docs/usage.md): task-first guide with the CLI command, the
  agent phrasing and the skill for each common task
- [`examples/`](examples/): agent configs, prompts to try, and the synthetic
  sample corpus
- [`docs/api.md`](docs/api.md): function reference, output paths, CLI reference
  and the MCP tool registry, including the learning-workflow tools, the
  [workflow derivation lineage contract](docs/api.md#workflow-derivation-lineage-tool-28)
  and `query_source_content`
- [`.agents/skills/source-content-qa`](.agents/skills/source-content-qa/SKILL.md):
  answers from one prepared RSS, YouTube or X transcript without SQLite, with
  timed evidence and complete or partial notes (host AI privacy and billing
  apply); [quickstart](specs/056-source-content-query/quickstart.md)
- [`docs/architecture.md`](docs/architecture.md): architecture in depth
- [`docs/install-and-porting.md`](docs/install-and-porting.md): clean install and
  moving the project to another machine
- [`docs/mcp-usage.md`](docs/mcp-usage.md): tool-by-tool MCP notes
- [`docs/agent-handoff.md`](docs/agent-handoff.md): project status, spec
  history and the entry point for anyone picking up development, including the
  [2026-08-19 session handoff](docs/agent-handoff.md#handoff--corpus-ingest-core-2026-08-19)
- [`docs/releasing.md`](docs/releasing.md): cutting a release and the one-time
  PyPI setup it depends on
- [`docs/ai-development-framework.md`](docs/ai-development-framework.md),
  [`docs/architecture-decision-records/README.md`](docs/architecture-decision-records/README.md),
  [`AGENTS.md`](AGENTS.md): change classification and decision records
- [`CHANGELOG.md`](CHANGELOG.md): what each release changed

## Contributing

Issues and pull requests are welcome. Read [`CONTRIBUTING.md`](CONTRIBUTING.md)
for setup, how to verify a change, the product boundaries a change must not
cross and the hash-pinned files that must not be edited, and
[`SECURITY.md`](SECURITY.md) to report a vulnerability privately. New behaviour
is developed test-first, and scripts stay thin: they parse arguments and call
`corpus_ingest_core`. `.env` is local-only and must never be committed.

```powershell
python -m pytest
python -m compileall src scripts
```

There is no `--ignore` list: the whole suite runs and is expected to be green.

## Disclaimer

This project organizes podcast and video content for research and does **not**
provide investment advice. It produces no buy, sell or hold recommendations, no
target prices, no guaranteed returns, and nothing personalized to your situation.
Summaries and extracted mentions can be incomplete or wrong, and LLM-generated
content can be confidently mistaken. Verify anything that matters against the
original audio and a primary source.

## License

MIT, see [LICENSE](LICENSE). No third-party source is vendored on `main`; an
archived tag still carries one MIT-licensed snapshot, noted in
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
