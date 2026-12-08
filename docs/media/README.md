# README media

The animations in the repository README (`readme-<scene>-<lang>.gif`, three
scenes in English and Traditional Chinese) are not screen recordings. They are
built from real output of the bundled, fictional
[sample corpus](../../examples/README.md).

Rebuild all of them with one command from the repository root:

```powershell
python docs/media/build_gifs.py
```

What it does:

1. **Capture.** Calls the real MCP tool functions in-process (`search_transcripts`,
   `search_mentions`, and the `confirm=false` previews of
   `summarize_episode_extractive` and `semantic_summarize_episode`) against
   `examples/sample-corpus`, and saves each response under
   [`captured/`](captured). It also copies the matching subtitle blocks from the
   corpus's own `.srt` files. Only read-only tools and previews are called, so
   nothing under `examples/` changes; `rebuild_cache` is deliberately never
   called because it rewrites the committed SQLite file.
2. **Render.** Builds HTML frames from the captured files. Every query, tool
   name, episode ref, timestamp and transcript line on screen comes from a
   captured file. Only the interface chrome, the user's question and the agent's
   templated reply are written by hand, and they are localised.
3. **Assemble.** Screenshots each frame with a headless Chromium browser and
   joins them with ffmpeg.

The script needs only the standard library and this project, plus a
Chromium-based browser (Edge or Chrome) and `ffmpeg` on the machine. Set the
`BROWSER` or `FFMPEG` environment variable if they are not found. It adds
nothing to `pyproject.toml`. `--skip-capture` re-renders from the files already
in `captured/`; `--only hero|trace|agent` builds one scene.

Result panels show selected fields of each captured response (for example only
two of the risks of the LLM preview); the full responses are in `captured/`.
