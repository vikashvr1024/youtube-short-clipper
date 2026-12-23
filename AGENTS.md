# YouTube Short-Clip Agent (30s–60s)

## Goal
When given a YouTube URL, turn it into **one best 30-to-60-second vertical clip (`9:16`, `1080x1920`)** ready for YouTube Shorts, Reels, or TikTok, with safe bottom-center burned-in captions and post copy.

## Installed Skill Reference
- **Skill:** `.agents/skills/youtube-short-clipper/SKILL.md` (`name: youtube-short-clipper`) — read before clipping.
- **Script:** `.agents/skills/youtube-short-clipper/scripts/clip_short.py`
- **Config:** optional `.env` copied from `.env.example`.

## Fast 3-Step Workflow
1. **Fetch metadata + full clean transcript:**
   `python .agents/skills/youtube-short-clipper/scripts/clip_short.py info "<URL>"`
   Saves `<video-id>/transcript.txt` and prints YouTube "Most Replayed" `heatmap` peaks as hints.
2. **AI reads `transcript.txt` and picks the #1 30–60s moment** (never default to `0–50s` or let regex auto-pick):
   - Hook in first 3s (30 pts) | Standalone clarity (25 pts) | Payoff (25 pts) | Pacing (20 pts).
   - Skip sponsor reads, greetings, and outro plugs. Tighten to clean phrase boundaries (`-0.15s` / `+0.25s`).
3. **Cut, caption, verify (single pass):**
   `python .agents/skills/youtube-short-clipper/scripts/clip_short.py cut "<URL>" <video-id> <start> <end>`
   - Automatically builds `clip.srt`, `clip.ass`, `clip_clean.mp4`, **burned-in `final_short.mp4`**, `check_frame.jpg`, and runs `ffprobe`. Never create `clip.srt`/`clip.ass` or burn captions manually.
   - Add `--blur` for **16:9 two-shots, wide action, slides, or screen UI** (default center crop is for solo centered talking-heads).
   - Add `--redownload` only to force a fresh download (replaces `source.mp4` + `source.json` safely).
4. **QA & finish:** Inspect `<video-id>/check_frame.jpg` once (subject centered, bottom caption not cut off), write `<video-id>/notes.md` with timestamps, score, hook, title, hashtags, and 2 runner-ups.

## Efficiency Rules
- **Wait for `cut` to finish:** `cut` takes **2–4 min** (section download + two H.264 encodes + `ffprobe`). Wait for the process to exit with code 0 — never inspect `source.mp4`/`clip_clean.mp4`/`final_short.mp4` mid-run (`moov atom not found` or shorter duration is normal while encoding) and never kill or re-run with altered timestamps.
- **Low tokens, minimal commands:** Stick to the 2 script commands (`info`, `cut`) and read only `transcript.txt` + `check_frame.jpg`. Do not run exploratory shell commands, extra `ffprobe`/`yt-dlp` checks, or re-read files unnecessarily.
- **Terse output:** No play-by-play narration or long summaries. Reply with only the final file path, key stats (duration, resolution, timestamps), title/hashtags, and any error.
