# youtube-short-clipper

An AI agent skill + fast Python CLI that turns any YouTube URL into **one crisp 30–60s vertical (`9:16`, `1080×1920`) Short/Reel/TikTok** with safe bottom-center burned-in captions, audio normalization, and post copy.

## Features
- **AI picks the best moment** — `info` saves the full deduped `transcript.txt` and prints YouTube **Most Replayed** heatmap peaks as hints so the agent chooses a genuine standalone hook/payoff (not a random slice or `0–50s`).
- **Fast section downloads** — downloads only `[start-3, end+5]` at up to **4K (`≤2160p`)** with 3x retry and a `source.json` offset sidecar (caption-only re-cuts reuse `source.mp4` safely).
- **Single-pass sharp render** — `flags=lanczos` + subtle `unsharp`, `-preset medium -crf 17`, `yuv420p`, `30 FPS`, `aac 192k`, `loudnorm=I=-14 LUFS`.
- **Clean bottom-center captions** — strips music/SFX tags and speaker dashes, drops head/tail flash fragments, balances 2-line wraps (`≤5` words / `≤28` chars), and burns real `1080×1920` ASS subtitles (`MarginL/R=80, MarginV=260, WrapStyle=0`) so text never clips.
- **Built-in QA** — `ffprobe` assertions (`h264`, `1080×1920`, `aac`, `30–60s`) + exports `check_frame.jpg` on the longest caption line.

## Repo Structure
```text
youtube-short-clipper/
├── README.md
├── LICENSE
├── .gitignore
├── .env.example
├── AGENTS.md
└── skills/
    └── youtube-short-clipper/
        ├── SKILL.md
        ├── .env.example
        └── scripts/
            └── clip_short.py
```

## Requirements
- **Python 3.10+**
- **yt-dlp:** `pip install yt-dlp`
- **FFmpeg & FFprobe:** on `PATH`, via `FFMPEG_PATH` / `FFPROBE_PATH` in `.env`, inside `./bin/`, or at `C:\ffmpeg\bin\` (Windows).

## Install as an Agent Skill

### Option 1: One-Prompt Setup (Paste into any AI Agent)
```text
Install the youtube-short-clipper skill from https://github.com/vikashvr1024/youtube-short-clipper into this project:
1. Shallow-clone https://github.com/vikashvr1024/youtube-short-clipper into a temp folder.
2. Copy skills/youtube-short-clipper/ into your agent's skill folder (e.g. .agents/skills/youtube-short-clipper/, .claude/skills/youtube-short-clipper/, or ./youtube-short-clipper/ if your agent has no skills folder).
3. Copy AGENTS.md to the project root (if AGENTS.md already exists, merge its clipping section instead of overwriting; also reference it in CLAUDE.md / your agent's instruction file if needed) and copy .env.example to .env if missing.
4. Remove the temp clone folder.
5. Check that Python 3.10+, yt-dlp, ffmpeg, and ffprobe are available (install yt-dlp with `pip install yt-dlp` if missing; report if ffmpeg/ffprobe are missing).
6. Verify by running `python <installed-skill-dir>/scripts/clip_short.py --help`.
```

### Option 2: Manual Copy
Copy `skills/youtube-short-clipper/` into your agent's skills folder (e.g. `.agents/skills/` or `.claude/skills/`):
```powershell
Copy-Item -Recurse "skills\youtube-short-clipper" ".agents\skills\youtube-short-clipper"
```
Optionally copy `AGENTS.md` into your clips project root and `.env.example` to `.env`.

## Direct CLI Usage
```powershell
# 1. Fetch metadata, SRT, full transcript & Most Replayed peaks
python skills/youtube-short-clipper/scripts/clip_short.py info "<YOUTUBE_URL>"

# 2. Cut, caption, burn (single-pass), verify & export check_frame.jpg
python skills/youtube-short-clipper/scripts/clip_short.py cut "<YOUTUBE_URL>" <video-id> <start> <end>
```
Options:
- `--blur` — blurred `16:9` background (recommended for two-shots, wide action, slides, or screen UI; default center crop is best for solo centered talking-heads).
- `--redownload` — forces a fresh section download (`source.mp4` + `source.json` replaced safely).
- `--srt <path>` — supply a custom SRT (relative timestamps from `0.0s`).

## Outputs
Saved under `<OUTPUT_DIR>/<video-id>/` (defaults to current working directory):
- `final_short.mp4` — vertical `9:16` clip with burned-in captions
- `clip_clean.mp4` — vertical `9:16` clip without captions
- `clip.srt` / `clip.ass` — time-shifted, wrapped subtitle files
- `check_frame.jpg` — QA frame at the longest caption line
- `source.mp4` / `source.json` — cached section & exact offset sidecar

## License
MIT
