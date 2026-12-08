"""Rebuild the README animations from real sample-corpus output.

One command, from the repository root:

    python docs/media/build_gifs.py

What it does, in order:

1. CAPTURE. Calls the real MCP tool functions in-process (the same registry a
   client reaches, via ``mcp.call_tool``) against ``examples/sample-corpus`` and
   saves every response under ``docs/media/captured/``. It also copies the
   matching subtitle blocks out of the sample corpus's own ``.srt`` files. Only
   read-only tools and ``confirm=false`` previews are called, so nothing under
   ``examples/`` is written. (``rebuild_cache`` is deliberately never called: it
   rewrites the committed SQLite file.)
2. RENDER. Builds HTML frames from those captured files only. Every query, tool
   name, episode ref, timestamp and transcript line on screen is read from a
   captured file; the only invented text is the interface chrome (labels,
   the user's question, the agent's templated reply), which is localised.
3. ASSEMBLE. Screenshots each frame with a headless Chromium browser (Edge or
   Chrome, already installed on most machines) and joins them into GIFs with
   ffmpeg.

Dev-only and outside the package: it needs no Python dependency beyond the
standard library and the project itself, and it adds nothing to pyproject.toml.
External programs: a Chromium-based browser and ffmpeg. Point at them with the
``BROWSER`` and ``FFMPEG`` environment variables if they are not on PATH or in
the usual places.

    python docs/media/build_gifs.py --skip-capture   # re-render from captured/
"""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MEDIA = ROOT / "docs" / "media"
CAPTURED = MEDIA / "captured"
CORPUS = "examples/sample-corpus"
WIDTH = 960
HEIGHTS = {"hero": 560, "trace": 520, "agent": 620}

# (output name, scenario builder name) -- one GIF per scenario and language.
SCENARIOS = ("hero", "trace", "agent")
LANGUAGES = ("en", "zh-TW")

# ---------------------------------------------------------------- capture


def _srt_blocks(episode_ref: str) -> list[dict[str, str]]:
    folder = ROOT / CORPUS / "data" / "transcripts" / "sample"
    path = next(folder.glob(f"{episode_ref}__*.srt"))
    blocks = []
    for raw in path.read_text(encoding="utf-8").strip().split("\n\n"):
        index, timing, *text = raw.strip().splitlines()
        blocks.append(
            {
                "file": path.relative_to(ROOT).as_posix(),
                "index": index,
                "timing": timing,
                "text": " ".join(text),
            }
        )
    return blocks


def capture() -> None:
    os.chdir(ROOT)
    os.environ["CORPUS_INGEST_DATA_DIR"] = f"{CORPUS}/data"
    os.environ["CORPUS_INGEST_CONFIG"] = f"{CORPUS}/podcasts.yaml"
    sys.path.insert(0, str(ROOT / "src"))
    from corpus_ingest_core import mcp_server  # noqa: PLC0415 - env vars must be set first

    calls = [
        ("search_transcripts", {"query": "harbour", "podcast_id": "sample", "limit": 3}),
        (
            "search_mentions",
            {"query": "GPU", "podcast_id": "sample", "mention_type": "industry", "limit": 2},
        ),
        ("summarize_episode_extractive", {"podcast_id": "sample", "episode_ref": "SAMPLE-001"}),
        ("semantic_summarize_episode", {"podcast_id": "sample", "episode_ref": "SAMPLE-001"}),
    ]

    async def run() -> None:
        CAPTURED.mkdir(parents=True, exist_ok=True)
        tools = await mcp_server.mcp.list_tools()
        write_json(CAPTURED / "list_tools.json", {"count": len(tools), "names": [t.name for t in tools]})
        for name, arguments in calls:
            content, _structured = await mcp_server.mcp.call_tool(name, arguments)
            response = json.loads(content[0].text)
            write_json(CAPTURED / f"{name}.json", {"tool": name, "arguments": arguments, "response": response})

    asyncio.run(run())
    blocks = {ref: _srt_blocks(ref) for ref in ("SAMPLE-001", "SAMPLE-002")}
    write_json(CAPTURED / "srt_blocks.json", blocks)
    # The captured files are committed: they must not carry a local path.
    for path in CAPTURED.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        if re.search(r"[A-Za-z]:[\\/]|/Users/|/home/", text):
            raise SystemExit(f"{path.name} contains an absolute local path; refusing to keep it")


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load(name: str) -> dict:
    return json.loads((CAPTURED / name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- strings

T = {
    "en": {
        "title": "agent  ·  corpus-ingest-core MCP server  ·  sample corpus",
        "you": "you",
        "agent": "agent",
        "call": "MCP tool call",
        "result": "result",
        "hits": "hits",
        "q_hero": "Where did the show talk about harbour?",
        "hero_a1": "“harbour” comes up in {n} places across {e} episodes:",
        "hero_a2": "Strongest match: {ref} at {ts}. The line is shown below.",
        "at": "at",
        "srt_title": "subtitle file, same second",
        "q_trace": "Where exactly was GPU mentioned?",
        "trace_a1": "{ref}, from {ts}. That is second {sec} of the audio.",
        "trace_a2": "The sentence below is what was actually said.",
        "evidence": "evidence",
        "q_sum": "Summarise SAMPLE-001.",
        "sum_a1": "Preview only, nothing has been written yet.",
        "sum_a2": "It would write one file and say it does not call an external LLM. Run it?",
        "q_llm": "Use the LLM instead.",
        "llm_a1": "That sends transcript text off this machine and may cost money.",
        "llm_a2": "I have not sent anything. I need your exact acknowledgement first.",
        "preview": "preview",
    },
    "zh-TW": {
        "title": "agent  ·  corpus-ingest-core MCP server  ·  範例語料",
        "you": "你",
        "agent": "agent",
        "call": "MCP 工具呼叫",
        "result": "結果",
        "hits": "筆命中",
        "q_hero": "這個節目哪裡談到 harbour？",
        "hero_a1": "「harbour」在 {e} 集裡共出現 {n} 處：",
        "hero_a2": "最相關的是 {ref} 的 {ts}。原文在下方。",
        "at": "於",
        "srt_title": "字幕檔，同一秒",
        "q_trace": "GPU 到底是在哪一秒被提到的？",
        "trace_a1": "{ref}，從 {ts} 開始，也就是音檔的第 {sec} 秒。",
        "trace_a2": "下面那一句，就是當時實際說出口的話。",
        "evidence": "證據",
        "q_sum": "幫我摘要 SAMPLE-001。",
        "sum_a1": "這只是預覽，還沒有寫入任何東西。",
        "sum_a2": "它會寫出一個檔案，並聲明不呼叫外部 LLM。要執行嗎？",
        "q_llm": "改用 LLM 來摘要。",
        "llm_a1": "這會把逐字稿送出這台機器，而且可能要花錢。",
        "llm_a2": "我還沒有送出任何東西，需要你先給出完全一致的確認字串。",
        "preview": "預覽",
    },
}

# ---------------------------------------------------------------- helpers


def esc(text: str) -> str:
    return html.escape(str(text), quote=False)


def mark(text: str) -> str:
    """Escape ``text`` and turn the tool's own ``[[match]]`` markers into <mark>."""
    return re.sub(r"\[\[(.+?)\]\]", r"<mark>\1</mark>", esc(text))


def clock(timestamp: str) -> tuple[str, int]:
    """'[00:06:31 - 00:07:14]' -> ('00:06:31', 391)."""
    start = timestamp.strip("[]").split(" - ")[0]
    h, m, s = (int(part) for part in start.split(":"))
    return start, h * 3600 + m * 60 + s


def srt_block(episode_ref: str, start_clock: str) -> dict[str, str]:
    for block in load("srt_blocks.json")[episode_ref]:
        if block["timing"].startswith(start_clock + ","):
            return block
    raise SystemExit(f"no subtitle block for {episode_ref} at {start_clock}")


def call_text(capture_name: str) -> str:
    data = load(capture_name)
    args = ", ".join(f"{k}={json.dumps(v)}" for k, v in data["arguments"].items())
    return f"{data['tool']}({args})"


# ---------------------------------------------------------------- scenarios
# A scenario is a list of screens. A screen is {"blocks": [...], "side": {...}|None}.
# A block is {"kind": user|tool|result|agent, "html": str, "dur": seconds}.


def block(kind: str, body: str, dur: float, label: str = "") -> dict:
    return {"kind": kind, "html": body, "dur": dur, "label": label}


def hero(lang: str) -> list[dict]:
    t = T[lang]
    cap = load("search_transcripts.json")
    hits = cap["response"]["data"]
    rows = "".join(
        f'<div class="row"><b>{esc(h["episode_ref"])}</b> <span class="ts">{esc(h["timestamp"])}</span>'
        f'<div class="txt">{mark(h["highlighted_text"])}</div></div>'
        for h in hits
    )
    top = hits[0]
    top_clock, _ = clock(top["timestamp"])
    srt = srt_block(top["episode_ref"], top_clock)
    episodes = len({h["episode_ref"] for h in hits})
    answer = (
        f"<div>{esc(t['hero_a1'].format(n=len(hits), e=episodes))}</div>"
        + "".join(
            f'<div class="bul">{esc(h["episode_ref"])} {esc(t["at"])} {esc(clock(h["timestamp"])[0])}</div>'
            for h in hits
        )
        + f'<div class="sp">{esc(t["hero_a2"].format(ref=top["episode_ref"], ts=top_clock))}</div>'
    )
    side = {
        "title": t["srt_title"],
        "path": srt["file"],
        "html": (
            f'<div class="srt"><div class="idx">{esc(srt["index"])}</div>'
            f'<div class="tm">{esc(srt["timing"])}</div>'
            f'<div class="line">{esc(srt["text"])}</div></div>'
        ),
    }
    return [
        {
            "side": side,
            "side_at": 3,
            "blocks": [
                block("user", esc(t["q_hero"]), 1.6),
                block("tool", esc(call_text("search_transcripts.json")), 1.6, t["call"]),
                block(
                    "result",
                    rows,
                    2.6,
                    f"{t['result']} · ok: {str(cap['response']['ok']).lower()} · {len(hits)} {t['hits']}",
                ),
                block("agent", answer, 4.2),
            ],
        }
    ]


def trace(lang: str) -> list[dict]:
    t = T[lang]
    cap = load("search_mentions.json")
    hits = cap["response"]["data"]
    rows = "".join(
        f'<div class="row"><b>{esc(h["mention_type"])} · {esc(h["text"])}</b> '
        f'<span class="ts">{esc(h["episode_ref"])} · {esc(h["evidence_timestamp"])}</span>'
        f'<div class="txt">{mark(h["highlighted_text"])}</div></div>'
        for h in hits
    )
    top = hits[0]
    start, sec = clock(top["evidence_timestamp"])
    srt = srt_block(top["episode_ref"], start)
    answer = (
        f"<div>{esc(t['trace_a1'].format(ref=top['episode_ref'], ts=start, sec=sec))}</div>"
        f'<div class="sp">{esc(t["trace_a2"])}</div>'
    )
    side = {
        "title": t["srt_title"],
        "path": srt["file"],
        "html": (
            f'<div class="srt"><div class="idx">{esc(srt["index"])}</div>'
            f'<div class="tm">{esc(srt["timing"])}</div>'
            f'<div class="line">{esc(srt["text"])}</div></div>'
        ),
    }
    return [
        {
            "side": side,
            "side_at": 3,
            "blocks": [
                block("user", esc(t["q_trace"]), 1.6),
                block("tool", esc(call_text("search_mentions.json")), 1.6, t["call"]),
                block(
                    "result",
                    rows,
                    2.8,
                    f"{t['result']} · ok: {str(cap['response']['ok']).lower()} · {len(hits)} {t['hits']}",
                ),
                block("agent", answer, 4.2),
            ],
        }
    ]


def _fields(cap: dict, keys: list[str]) -> str:
    resp = cap["response"]
    rows = []
    for key in keys:
        value = resp[key] if key in resp else resp["inputs"][key]
        if isinstance(value, list):
            shown = "".join(f'<div class="li">- {esc(v)}</div>' for v in value)
        else:
            shown = esc(json.dumps(value, ensure_ascii=False))
        rows.append(f'<div class="kv"><span class="k">{esc(key)}</span> {shown}</div>')
    return "".join(rows)


def agent_screens(lang: str) -> list[dict]:
    t = T[lang]
    plan = load("summarize_episode_extractive.json")
    llm = load("semantic_summarize_episode.json")
    label = lambda cap: f"{t['result']} · ok: {str(cap['response']['ok']).lower()} · {t['preview']}"  # noqa: E731
    return [
        {
            "side": None,
            "side_at": 99,
            "blocks": [
                block("user", esc(t["q_sum"]), 1.4),
                block("tool", esc(call_text("summarize_episode_extractive.json")), 1.6, t["call"]),
                block(
                    "result",
                    _fields(plan, ["dry_run", "requires_confirmation", "writes", "risks", "next_step"]),
                    4.0,
                    label(plan),
                ),
                block("agent", f'<div>{esc(t["sum_a1"])}</div><div class="sp">{esc(t["sum_a2"])}</div>', 3.4),
            ],
        },
        {
            "side": None,
            "side_at": 99,
            "blocks": [
                block("user", esc(t["q_llm"]), 1.4),
                block("tool", esc(call_text("semantic_summarize_episode.json")), 1.6, t["call"]),
                block(
                    "result",
                    _fields(
                        llm,
                        [
                            "dry_run",
                            "requires_api_cost_ack",
                            "api_key_env",
                            "base_url_configured",
                            "required_acknowledgement",
                        ],
                    )
                    + '<div class="kv"><span class="k">risks</span>'
                    + "".join(
                        f'<div class="li">- {esc(r)}</div>'
                        for r in llm["response"]["risks"]
                        if r in ("May incur API costs", "Sends transcript text outside this machine")
                    )
                    + "</div>",
                    4.6,
                    label(llm),
                ),
                block("agent", f'<div>{esc(t["llm_a1"])}</div><div class="sp">{esc(t["llm_a2"])}</div>', 4.2),
            ],
        },
    ]


BUILDERS = {"hero": hero, "trace": trace, "agent": agent_screens}

# ---------------------------------------------------------------- html

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:%(w)dpx;height:%(h)dpx;background:#0d1117;overflow:hidden}
body{font-family:"Segoe UI","Noto Sans TC","Microsoft JhengHei",sans-serif;color:#e6edf3;font-size:18px}
.bar{height:38px;background:#161b22;border-bottom:1px solid #30363d;display:flex;align-items:center;padding:0 16px;
  font-size:14px;color:#8b949e;gap:8px}
.dot{width:12px;height:12px;border-radius:50%%;display:inline-block}
.main{display:flex;gap:18px;padding:16px 20px;height:calc(100%% - 38px)}
.chat{flex:1;min-width:0;display:flex;flex-direction:column;gap:10px}
.chat.narrow{flex:0 0 %(chat)dpx}
.msg{padding:9px 14px;border-radius:10px;line-height:1.38}
.user{background:#1f6feb33;border:1px solid #1f6feb77;align-self:flex-end}
.agent{background:#2ea04326;border:1px solid #2ea04380}
.who{display:block;font-size:12px;letter-spacing:.04em;color:#8b949e;margin-bottom:2px}
.tool{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:8px 14px}
.tag{display:block;font-size:12px;letter-spacing:.02em;color:#d29922;margin-bottom:3px}
code,.tool .c{font-family:Consolas,"Cascadia Mono",monospace;font-size:15.5px;color:#79c0ff;word-break:break-word}
.res{background:#0b0f14;border:1px solid #30363d;border-left:3px solid #3fb950;border-radius:8px;padding:8px 14px;
  font-size:16px;line-height:1.34}
.res .tag{color:#3fb950}
.row{margin-top:6px}.row:first-of-type{margin-top:0}
.row b{font-family:Consolas,monospace;font-size:15px;color:#e6edf3}
.ts{font-family:Consolas,monospace;font-size:14.5px;color:#a371f7;margin-left:6px}
.txt{color:#c9d1d9;font-size:15.5px}
mark{background:#9e6a03;color:#fff;border-radius:3px;padding:0 2px}
.bul{margin-left:12px}.bul:before{content:"• ";color:#3fb950}
.sp{margin-top:6px;color:#c9d1d9}
.kv{font-family:Consolas,monospace;font-size:14.5px;color:#c9d1d9;line-height:1.38;word-break:break-word}
.k{color:#ff7b72}.li{margin-left:18px}
.side{flex:1;min-width:0;display:flex;flex-direction:column;gap:8px}
.side .title{font-size:13px;color:#8b949e;margin-top:6px}
.side .path{font-family:Consolas,monospace;font-size:11.5px;color:#8b949e;overflow-wrap:anywhere}
.srt{background:#0b0f14;border:2px solid #a371f7;border-radius:8px;padding:12px 14px;font-family:Consolas,monospace}
.idx{color:#8b949e;font-size:15px}.tm{color:#a371f7;font-size:16px;font-weight:bold;margin:2px 0 6px}
.line{font-size:16px;color:#e6edf3;line-height:1.38}
"""


def frame_html(lang: str, scenario: str, screen: dict, shown: int, typed: float | None) -> str:
    t = T[lang]
    has_side = screen["side"] is not None
    parts = []
    right = []
    for i in range(min(shown, len(screen["blocks"]))):
        b = screen["blocks"][i]
        body = b["html"]
        if i == shown - 1 and typed is not None and b["kind"] == "user":
            plain = html.unescape(re.sub(r"<[^>]+>", "", body))
            body = esc(plain[: max(1, int(len(plain) * typed))]) + '<span style="color:#58a6ff">▌</span>'
        if b["kind"] == "user":
            parts.append(f'<div class="msg user"><span class="who">{esc(t["you"])}</span>{body}</div>')
        elif b["kind"] == "tool":
            parts.append(f'<div class="tool"><span class="tag">{esc(b["label"])}</span><code>{body}</code></div>')
        elif b["kind"] == "result":
            parts.append(f'<div class="res"><span class="tag">{esc(b["label"])}</span>{body}</div>')
        else:
            (right if has_side else parts).append(
                f'<div class="msg agent"><span class="who">{esc(t["agent"])}</span>{body}</div>'
            )
    side = ""
    if has_side:
        if shown > len(screen["blocks"]):
            sd = screen["side"]
            right.append(
                f'<div class="title">{esc(sd["title"])}</div>'
                f'<div class="path">{esc(sd["path"]).replace("/", "/<wbr>")}</div>{sd["html"]}'
            )
        side = f'<div class="side">{"".join(right)}</div>'
    css = CSS % {"w": WIDTH, "h": HEIGHTS[scenario], "chat": 540}
    chat_cls = "chat narrow" if has_side else "chat"
    return (
        f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><style>{css}</style></head><body>'
        '<div class="bar"><span class="dot" style="background:#ff5f56"></span>'
        '<span class="dot" style="background:#ffbd2e"></span><span class="dot" style="background:#27c93f"></span>'
        f'<span style="margin-left:10px">{esc(t["title"])}</span></div>'
        f'<div class="main"><div class="{chat_cls}">{"".join(parts)}</div>{side}</div></body></html>'
    )


def frames_for(lang: str, scenario: str) -> list[tuple[str, float]]:
    out: list[tuple[str, float]] = []
    for screen in BUILDERS[scenario](lang):
        count = len(screen["blocks"])
        for i in range(count):
            b = screen["blocks"][i]
            if b["kind"] == "user":
                out.append((frame_html(lang, scenario, screen, i + 1, 0.55), 0.5))
            hold = b["dur"] + (1.8 if i == count - 1 else 0)
            out.append((frame_html(lang, scenario, screen, i + 1, None), hold))
        if screen["side"] is not None:
            out.append((frame_html(lang, scenario, screen, count + 1, None), 5.5))
    return out


# ---------------------------------------------------------------- assemble


def find_tool(env: str, names: list[str], extra: list[str]) -> str:
    if os.environ.get(env):
        return os.environ[env]
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    for candidate in extra:
        if Path(candidate).exists():
            return candidate
    raise SystemExit(f"cannot find {env.lower()}; set the {env} environment variable to its path")


def render(lang: str, scenario: str, browser: str, ffmpeg: str) -> Path:
    frames = frames_for(lang, scenario)
    height = HEIGHTS[scenario]
    out = MEDIA / f"readme-{scenario}-{lang}.gif"
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)

        def shoot(n: int) -> None:
            page = tmp / f"f{n:02d}.html"
            png = tmp / f"f{n:02d}.png"
            page.write_text(frames[n][0], encoding="utf-8")
            subprocess.run(
                [
                    browser,
                    "--headless=new",
                    "--disable-gpu",
                    "--hide-scrollbars",
                    "--no-first-run",
                    "--disable-sync",
                    "--disable-extensions",
                    "--disable-background-networking",
                    "--force-device-scale-factor=1",
                    f"--window-size={WIDTH},{height}",
                    f"--user-data-dir={tmp / f'profile{n}'}",
                    f"--screenshot={png}",
                    page.as_uri(),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=180,
            )

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(shoot, range(len(frames))))
        lines = [
            f"file '{(tmp / f'f{n:02d}.png').as_posix()}'\nduration {hold}\n" for n, (_doc, hold) in enumerate(frames)
        ]
        lines.append(f"file '{(tmp / f'f{len(frames) - 1:02d}.png').as_posix()}'\n")
        (tmp / "list.txt").write_text("".join(lines), encoding="utf-8")
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(tmp / "list.txt"),
                "-vf",
                f"crop={WIDTH}:{height}:0:0,split[a][b];[a]palettegen=max_colors=96:stats_mode=full[p];"
                "[b][p]paletteuse=dither=none",
                "-fps_mode",
                "vfr",
                "-loop",
                "0",
                str(out),
            ],
            check=True,
        )
        if os.environ.get("FRAMES_DIR"):  # debugging aid: keep the PNG frames somewhere outside the repo
            keep = Path(os.environ["FRAMES_DIR"]) / f"{scenario}-{lang}"
            keep.mkdir(parents=True, exist_ok=True)
            for png in tmp.glob("*.png"):
                shutil.copy(png, keep / png.name)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skip-capture", action="store_true", help="re-render from docs/media/captured/")
    parser.add_argument("--only", choices=SCENARIOS, help="build one scenario only")
    args = parser.parse_args()
    if not args.skip_capture:
        capture()
    browser = find_tool(
        "BROWSER",
        ["msedge", "chrome", "chromium", "google-chrome"],
        [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            "/usr/bin/google-chrome",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ],
    )
    ffmpeg = find_tool("FFMPEG", ["ffmpeg"], [])
    for scenario in SCENARIOS:
        if args.only and scenario != args.only:
            continue
        for lang in LANGUAGES:
            out = render(lang, scenario, browser, ffmpeg)
            print(f"{out.relative_to(ROOT)}  {out.stat().st_size / 1024:.0f} KiB")


if __name__ == "__main__":
    main()
