---
name: youtube-short-clipper
description: >-
  Turn any YouTube URL into one high-quality 30-to-60-second vertical (9:16, 1080x1920)
  Short/Reel/TikTok clip with crisp bottom-center burned-in captions, audio normalization,
  and post copy. Use whenever the user pastes a YouTube URL inside youtube-clips/ or asks
  to clip a YouTube video into a Short.
---

# YouTube Short Clipper

Create **one best 30–60s vertical clip** (`1080x1920`, `30 FPS`, H.264 + AAC) using the bundled script [scripts/clip_short.py](./scripts/clip_short.py).

## Prerequisites & Setup (Shareable)
- Python 3.10+ with `yt-dlp` (`pip install yt-dlp`)
- `ffmpeg` and `ffprobe` on `PATH`, in `FFMPEG_PATH` / `FFPROBE_PATH`, in `./bin/`, or at `C:\ffmpeg\bin\`
- Optional config: see [.env.example](./.env.example) for supported environment variables (set them in your shell; `.env` is not auto-loaded)
- Output directory: `OUTPUT_DIR` env var or current working directory (clips save under `<output>/<video-id>/`, never inside the skill folder).

## Fast 3-Step Workflow

### 1. Fetch Metadata & Full Transcript
```powershell
python <skill-dir>/scripts/clip_short.py info "<URL>"
```
Saves:
- `youtube-clips/<video-id>/meta.json` (title, channel, duration, YouTube `heatmap` if available)
- `youtube-clips/<video-id>/subs.en.srt`
- `youtube-clips/<video-id>/transcript.txt` (deduped `[start-end]` lines for the **entire** video)

Prints YouTube **Most Replayed** `heatmap` peaks as hints when available. If no subtitles exist, download audio only (`-f bestaudio`), transcribe with local Whisper if installed, or ask the user.

### 2. AI Selects the #1 Moment (30–60s)
**The AI reads `transcript.txt` and picks the clip** — never let regex scoring choose blindly, and never default to `0–50s`.

Scan the whole transcript (check `heatmap` peaks first) and score top 3 standalone candidates (100 pts):
- **Hook in first 3s (30 pts):** Bold claim, surprising number/stakes, sharp question, or immediate conflict.
- **Standalone clarity (25 pts):** Makes full sense without watching the rest of the video.
- **Payoff (25 pts):** Clear takeaway, story turn, demo result, or punchline before second 60.
- **Pacing (20 pts):** Tight speech, minimal dead air or rambling.

Skip sponsor reads, greetings, throat-clearing, and outro plugs. Tighten `start` / `end` to clean phrase boundaries (~`-0.15s` before first word, ~`+0.25s` after last word). Target **40–55s** (strictly `30.0–60.0s`).

### 3. Cut, Caption & Verify (Single Pass)
```powershell
python <skill-dir>/scripts/clip_short.py cut "<URL>" <video-id> <start> <end>
```
Options:
- `--blur` — use blurred full-frame background with sharp centered `16:9` clip for **two-shots, wide action, slides, or screen recordings** (default center crop is for solo centered talking-heads).
- `--redownload` — forces a fresh section download (deletes old `source.mp4` + `source.json` and passes `--force-overwrites`). Caption-only re-cuts on the same range safely reuse `source.mp4` via `source.json`.
- `--srt <path>` — use a custom SRT (relative timestamps starting at `0.0s`) instead of slicing `subs.en.srt`.

What `cut` does automatically (do NOT redo captions or FFmpeg manually):
- Prints `[1/4]`–`[4/4]` progress lines while running.
- Downloads only `[max(0, start-3), end+5]` at up to **4K (`height<=2160`)** for sharp native crops.
- Renders `clip_clean.mp4` and **single-pass** `final_short.mp4` (no double H.264 generation loss) with `flags=lanczos`, subtle `unsharp`, `-preset medium -crf 17`, `yuv420p`, `30 FPS`, `aac 192k`, `48 kHz`, `loudnorm=I=-14:TP=-1.5:LRA=11`.
- Builds wrapped `clip.srt` + `1080x1920` `clip.ass` with **bottom-center safe captions**:
  - Max 4–5 words / ~28 chars per line, max 2 lines
  - `Alignment=2`, `MarginL=80`, `MarginR=80`, `MarginV=260`, `WrapStyle=0` (never cut off edges, stays above Shorts/Reels/TikTok UI)
- Runs `ffprobe` assertions (`h264`, `1080x1920`, `aac`, `30–60s`) and exports `check_frame.jpg` on the longest caption line.

## Final Check & Outputs
1. Open `youtube-clips/<video-id>/check_frame.jpg` to verify subject framing and confirm the bottom caption is fully inside the frame (not clipped).
2. Save `youtube-clips/<video-id>/notes.md` with chosen timestamps, score breakdown, opening hook, suggested title + hashtags, and 2 runner-up timestamp ranges.
3. Keep `source.mp4` until the final MP4 is verified.

Output folder `youtube-clips/<video-id>/`:
- `final_short.mp4` — vertical `9:16` clip with burned-in captions
- `clip_clean.mp4` — vertical `9:16` clip without captions
- `clip.srt` / `clip.ass` — time-shifted caption files
- `check_frame.jpg` — longest-caption QA frame
- `notes.md` — timestamps, score, post copy, runner-ups

## Rules
- **Wait for `cut` to finish:** `cut` takes **2–4 min** (download + encode + `ffprobe`). Wait for process exit — never check `source.mp4`/`clip_clean.mp4`/`final_short.mp4` mid-run (`moov atom not found` or partial duration is normal while still writing) and never kill or re-run with altered timestamps unless it exits non-zero.
- **Low tokens, minimal commands:** Run only `info` and `cut`; read only `transcript.txt` and `check_frame.jpg`. Skip exploratory shell commands, redundant `ffprobe`/`yt-dlp` calls, and verbose progress updates.
- **Terse output:** Reply only with final file path, duration/resolution/timestamps, title/hashtags, and any error.
- Never overwrite another video's folder — always isolate under `youtube-clips/<video-id>/`.
- Always run `ffmpeg` with `cwd=out_dir` for `ass=`/`subtitles=` filters on Windows (drive-letter `:` breaks `libass`; `clip_short.py` handles this).
- Never claim completion without `ffprobe` verification and inspecting `check_frame.jpg`.
- Report actual errors truthfully rather than hiding them.
