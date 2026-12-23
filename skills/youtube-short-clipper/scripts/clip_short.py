#!/usr/bin/env python3
"""Fast, reusable 30-60s vertical YouTube Short clipper for youtube-clips/AGENT.md."""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ROOT = Path(os.environ.get("OUTPUT_DIR") or Path.cwd()).resolve()


def _resolve_bin(name: str, env_key: str, fallback: str) -> str:
    for candidate in (ROOT / "bin" / f"{name}.exe", SKILL_DIR / "bin" / f"{name}.exe", ROOT / "bin" / name, SKILL_DIR / "bin" / name):
        if candidate.exists():
            return str(candidate)
    if os.environ.get(env_key):
        return os.environ[env_key]
    if Path(fallback).exists():
        return fallback
    return name


FFMPEG = _resolve_bin("ffmpeg", "FFMPEG_PATH", r"C:\ffmpeg\bin\ffmpeg.exe")
FFPROBE = _resolve_bin("ffprobe", "FFPROBE_PATH", r"C:\ffmpeg\bin\ffprobe.exe")


def run(cmd: list[str], cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, check=check)


def tsec(s: str) -> float:
    h, m, r = s.replace(",", ".").split(":")
    return int(h) * 3600 + int(m) * 60 + float(r)


def fmt_srt(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    if ms == 1000:
        ms = 0
        s += 1
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_srt(path: Path) -> list[tuple[float, float, str]]:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    entries: list[tuple[float, float, str]] = []
    seen: set[tuple[float, str]] = set()
    for block in re.split(r"\n\s*\n", raw.strip()):
        lines = block.splitlines()
        if len(lines) < 3 or " --> " not in lines[1]:
            continue
        a_str, b_str = lines[1].split(" --> ")[:2]
        a, b = tsec(a_str.strip().split()[0]), tsec(b_str.strip().split()[0])
        txt = re.sub(r"[\u200b\ufeff]+", "", " ".join(l.strip() for l in lines[2:]))
        txt = re.sub(r"<[^>]+>", "", txt)
        txt = re.sub(r"\s+", " ", txt).strip()
        if not txt:
            continue
        key = (round(a, 1), txt)
        if key in seen:
            continue
        seen.add(key)
        entries.append((a, b, txt))
    return entries


NOISE_TAG_RE = re.compile(r"^\s*(?:\([^)]*\)|\[[^\]]*\])\s*$")
INLINE_TAG_RE = re.compile(r"\s*(?:\([^)]*\)|\[[^\]]*\])\s*")
WEAK_END_WORDS = {"a", "an", "the", "to", "of", "in", "on", "at", "for", "and", "but", "or", "so", "is", "are", "was", "my", "our", "your", "their", "don't", "can't", "won't"}


def clean_caption_text(text: str) -> list[str]:
    """Remove music/SFX tags, strip leading speaker dashes, and split two-speaker cues."""
    t = INLINE_TAG_RE.sub(" ", text)
    t = re.sub(r"\s+", " ", t).strip()
    if not t or NOISE_TAG_RE.match(t):
        return []
    # Split mid-line two-speaker cues like "- Oh, really. - and we weren't..."
    parts = [p.strip() for p in re.split(r"\s+-\s+", t) if p.strip()]
    cleaned: list[str] = []
    for p in parts:
        p = re.sub(r"^[-–—]+\s*", "", p).strip()
        if p and not NOISE_TAG_RE.match(p):
            cleaned.append(p)
    return cleaned


def wrap_caption(text: str, max_words: int = 5, max_chars: int = 28) -> list[str]:
    """Balanced 2-line wrap when possible (minimizes length imbalance); otherwise greedy chunks."""
    words = text.split()
    if not words:
        return []
    joined = " ".join(words)
    if len(words) <= max_words and len(joined) <= max_chars:
        return [joined]

    # Try every valid balanced 2-line split first.
    best_split = None
    best_cost = float("inf")
    for k in range(1, len(words)):
        l1 = " ".join(words[:k])
        l2 = " ".join(words[k:])
        if k <= max_words and (len(words) - k) <= max_words and len(l1) <= max_chars and len(l2) <= max_chars:
            cost = abs(len(l1) - len(l2))
            if words[k - 1].lower().rstrip(",.;:!?") in WEAK_END_WORDS:
                cost += 8
            if cost < best_cost:
                best_cost = cost
                best_split = [l1, l2]
    if best_split:
        return best_split

    # Fallback greedy wrap for 3+ lines.
    lines: list[str] = []
    cur: list[str] = []
    for w in words:
        trial = " ".join(cur + [w])
        if cur and (len(cur) >= max_words or len(trial) > max_chars):
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(" ".join(cur))
    return lines


def split_lines_into_cards(lines: list[str], max_lines: int = 2) -> list[list[str]]:
    if not lines:
        return []
    cards = [lines[i:i + max_lines] for i in range(0, len(lines), max_lines)]
    # Avoid an orphan single line: pull the last line of the previous 2-line card down.
    if len(cards) >= 2 and len(cards[-1]) == 1 and len(cards[-2]) == 2:
        cards[-1].insert(0, cards[-2].pop())
    return cards


def build_cards(entries: list[tuple[float, float, str]], start: float, end: float, shift: bool = True) -> list[tuple[float, float, list[str]]]:
    """Clamp cues to the clip window, filter noise/flash fragments, resolve overlaps, and wrap cleanly."""
    dur = end - start
    cues: list[tuple[float, float, str]] = []
    for a, b, txt in sorted(entries, key=lambda e: (e[0], e[1])):
        orig_span = max(0.001, b - a)
        parts = clean_caption_text(txt)
        if not parts:
            continue
        a2 = (a - start) if shift else a
        b2 = (b - start) if shift else b
        ca, cb = max(0.0, a2), min(dur, b2)
        kept_span = cb - ca
        if kept_span < 0.15:
            continue
        # Drop head/tail clipped fragments unless they cover >=60% of the cue or >=0.4s.
        if (a2 < 0.0 or b2 > dur) and kept_span < 0.4 and (kept_span / orig_span) < 0.6:
            continue
        # Also drop a head fragment if the next cue starts almost immediately (e.g. <=0.35s visible).
        if a2 < 0.0 and kept_span < 0.4:
            continue
        # Track orig_span across proportional parts
        weights = [len(p) for p in parts]
        total_w = sum(weights) or 1
        t = ca
        for p, w in zip(parts, weights):
            span = kept_span * w / total_w
            if span >= 0.2:
                cues.append((t, min(cb, t + span), p))
            t += span

    resolved: list[tuple[float, float, str]] = []
    for i, (a, b, txt) in enumerate(cues):
        if i + 1 < len(cues):
            nxt = cues[i + 1][0]
            if nxt <= a:
                continue  # fully covered by the following cue
            b = min(b, max(a, nxt - 0.03))
        # Drop tiny flash fragments left right at clip head/tail after overlap clamping.
        if (a <= 0.01 or b >= dur - 0.01) and (b - a) < 0.35:
            continue
        if b - a >= 0.15:
            resolved.append((a, b, txt))

    cards: list[tuple[float, float, list[str]]] = []
    for a, b, txt in resolved:
        groups = split_lines_into_cards(wrap_caption(txt))
        weights = [sum(len(l) for l in g) + len(g) for g in groups]
        total = sum(weights) or 1
        t = a
        for g, w in zip(groups, weights):
            span = (b - a) * w / total
            cards.append((t, min(b, t + span), g))
            t += span
    return cards


def fmt_ass(sec: float) -> str:
    cs = int(round(max(0.0, sec) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def build_ass(cards: list[tuple[float, float, list[str]]]) -> str:
    """ASS script in true 1080x1920 pixels so margins/font size mean real pixels."""
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1080\n"
        "PlayResY: 1920\n"
        "WrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\n"
        "YCbCr Matrix: TV.709\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Segoe UI,68,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,5,2,2,80,80,260,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events = [
        f"Dialogue: 0,{fmt_ass(a)},{fmt_ass(b)},Default,,0,0,0,,{'\\N'.join(lines)}"
        for a, b, lines in cards
    ]
    return header + "\n".join(events) + "\n"


HOOK_RE = re.compile(
    r"(\$[\d,]+|\b\d{2,}\b|\b(?:secret|never|actually|mistake|why|how|crazy|insane|impossible|"
    r"wait|stop|eliminated|betray|survived|first|worst|best|truth|nobody|everyone|watch|look)\b)",
    re.I,
)
PAYOFF_RE = re.compile(
    r"\b(?:won|winner|eliminated|out|finally|truth|reason|survived|revealed|escape|boom|done|saved|lost|that's why|turns out)\b",
    re.I,
)
BAD_OPEN_RE = re.compile(
    r"^(?:and\s+then|so\s+yeah|like\s+i\s+said|as\s+i\s+mentioned|anyway|also,|plus,|but\s+yeah|um+|uh+)\b",
    re.I,
)
SPONSOR_RE = re.compile(
    r"\b(?:subscribe|sponsor|sponsored|promo\s+code|link\s+in\s+(?:the\s+)?description|check\s+out|patreon|merch|discount|coupon|free\s+trial)\b",
    re.I,
)


def rank_candidates(
    entries: list[tuple[float, float, str]],
    heatmap: list[dict] | None = None,
    min_dur: float = 32.0,
    max_dur: float = 56.0,
    top_k: int = 5,
) -> list[dict]:
    if not entries:
        return []

    def replay_score(a: float, b: float) -> float:
        if not heatmap:
            return 0.0
        vals = [h.get("value", 0.0) for h in heatmap if h.get("end_time", 0) > a and h.get("start_time", 0) < b]
        return (max(vals) * 20.0) if vals else 0.0

    scored: list[dict] = []
    n = len(entries)
    i = 0
    while i < n:
        start = entries[i][0]
        j = i
        while j < n and (entries[j][1] - start) < min_dur:
            j += 1
        # Try clean phrase-ending endpoints inside [min_dur, max_dur]
        best_for_i = None
        k = j
        while k < n and (entries[k][1] - start) <= max_dur:
            end = entries[k][1]
            dur = end - start
            window = entries[i : k + 1]
            full_txt = " ".join(x[2] for x in window)
            if SPONSOR_RE.search(full_txt):
                k += 1
                continue
            head_txt = " ".join(x[2] for x in window[:3])
            tail_txt = " ".join(x[2] for x in window[-3:])
            words = len(full_txt.split())
            wps = words / max(1.0, dur)

            # Hook (0-30)
            hook = min(30.0, len(HOOK_RE.findall(head_txt)) * 8.0 + (9.0 if "?" in head_txt else 0.0) + (6.0 if "!" in head_txt else 0.0))
            # Standalone clarity (0-25)
            clarity = 22.0 - (10.0 if BAD_OPEN_RE.search(window[0][2].strip()) else 0.0)
            if re.match(r"^[A-Z]", window[0][2].strip()):
                clarity += 3.0
            clarity = max(0.0, min(25.0, clarity))
            # Payoff (0-25)
            payoff = min(25.0, len(PAYOFF_RE.findall(tail_txt)) * 8.0 + (8.0 if tail_txt.rstrip().endswith((".", "!", "?")) else 0.0) + (5.0 if "!" in tail_txt else 0.0))
            # Pacing (0-20): sweet spot 2.0-3.6 words/sec + low max gap
            max_gap = max((window[m + 1][0] - window[m][1] for m in range(len(window) - 1)), default=0.0)
            if 2.0 <= wps <= 3.6:
                pacing = 20.0
            elif 1.5 <= wps <= 4.2:
                pacing = 14.0
            else:
                pacing = 8.0
            if max_gap > 3.5:
                pacing -= min(8.0, (max_gap - 3.5) * 2.0)
            pacing = max(0.0, pacing)

            replay = replay_score(start, end)
            total = round(hook + clarity + payoff + pacing + replay, 1)
            if best_for_i is None or total > best_for_i["score"]:
                best_for_i = {
                    "start": round(max(0.0, start - 0.15), 2),
                    "end": round(end + 0.25, 2),
                    "duration": round(dur, 1),
                    "score": total,
                    "hook": round(hook, 1),
                    "clarity": round(clarity, 1),
                    "payoff": round(payoff, 1),
                    "pacing": round(pacing, 1),
                    "most_replayed_bonus": round(replay, 1),
                    "opening": window[0][2][:95],
                    "ending": window[-1][2][:95],
                }
            k += 1
        if best_for_i:
            scored.append(best_for_i)
        # Step forward ~4s worth of cues for fast scanning across long videos
        next_t = start + 4.0
        while i < n and entries[i][0] < next_t:
            i += 1

    # Pick non-overlapping top moments (>=25s apart)
    scored.sort(key=lambda c: c["score"], reverse=True)
    picks: list[dict] = []
    for c in scored:
        if all(abs(c["start"] - p["start"]) >= 25.0 and (c["end"] <= p["start"] or c["start"] >= p["end"]) for p in picks):
            picks.append(c)
            if len(picks) >= top_k:
                break
    return picks


def cmd_candidates(args: argparse.Namespace) -> None:
    out_dir = ROOT / args.video_id
    srt_files = sorted(out_dir.glob("subs*.srt"))
    if not srt_files:
        raise SystemExit(f"No subs*.srt in {out_dir}. Run `info` first.")
    meta_path = out_dir / "meta.json"
    heatmap = json.loads(meta_path.read_text(encoding="utf-8-sig")).get("heatmap") if meta_path.exists() else None
    entries = parse_srt(srt_files[0])
    picks = rank_candidates(entries, heatmap=heatmap, top_k=args.top)
    (out_dir / "candidates.json").write_text(json.dumps(picks, indent=2), encoding="utf-8")
    print(f"--- TOP {len(picks)} MOMENTS ({args.video_id}) ---")
    for idx, c in enumerate(picks, 1):
        print(
            f"#{idx} [{c['score']:5.1f} pts] {c['start']:6.2f} -> {c['end']:6.2f} ({c['duration']}s) "
            f"| hook={c['hook']} clr={c['clarity']} pay={c['payoff']} pac={c['pacing']} replay={c['most_replayed_bonus']}"
        )
        print(f"    OPEN: {c['opening']}")
        print(f"    END:  {c['ending']}")


def cmd_info(args: argparse.Namespace) -> None:
    meta_out = subprocess.check_output(
        [sys.executable, "-m", "yt_dlp", "--dump-single-json", "--skip-download", args.url],
        text=True,
        encoding="utf-8",
        errors="ignore",
    )
    meta = json.loads(meta_out)
    vid = meta["id"]
    out_dir = ROOT / vid
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "meta.json").write_text(
        json.dumps(
            {
                "id": vid,
                "title": meta.get("title"),
                "channel": meta.get("channel"),
                "duration": meta.get("duration"),
                "url": args.url,
                "heatmap": meta.get("heatmap"),
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    run(
        [
            sys.executable, "-m", "yt_dlp",
            "--skip-download", "--write-subs", "--write-auto-subs",
            "--sub-langs", args.lang, "--sub-format", "srt",
            "-o", str(out_dir / "subs"),
            args.url,
        ]
    )

    srt_files = sorted(out_dir.glob("subs*.srt"))
    print(f"ID: {vid}")
    print(f"TITLE: {meta.get('title')}")
    print(f"CHANNEL: {meta.get('channel')}")
    print(f"DURATION: {meta.get('duration')}s")
    if not srt_files:
        print("SUBTITLES: NONE (download audio only or ask user)")
        return

    entries = parse_srt(srt_files[0])
    print(f"SRT: {srt_files[0]} ({len(entries)} cues)")

    # Save full deduped transcript so the AI can read it and pick the #1 moment.
    tx_path = out_dir / "transcript.txt"
    tx_lines = [f"[{a:6.1f}-{b:6.1f}] {txt}" for a, b, txt in entries]
    tx_path.write_text("\n".join(tx_lines) + "\n", encoding="utf-8")
    print(f"TRANSCRIPT: {tx_path} ({len(tx_lines)} lines)")

    # If YouTube provides Most Replayed heatmap peaks, show top 5 as hints for the AI.
    heatmap = meta.get("heatmap") or []
    if heatmap:
        top_peaks = sorted(heatmap, key=lambda h: h.get("value", 0.0), reverse=True)[:5]
        print("--- MOST REPLAYED PEAKS (hints for AI) ---")
        for h in sorted(top_peaks, key=lambda x: x.get("start_time", 0.0)):
            print(f"  [{h.get('start_time', 0):.1f}-{h.get('end_time', 0):.1f}] value={h.get('value', 0):.2f}")

    # Still show top transcript-density preview lines for quick reading.
    print("--- TRANSCRIPT START ---")
    for line in tx_lines[: args.limit]:
        print(line)


def cmd_cut(args: argparse.Namespace) -> None:
    start, end = float(args.start), float(args.end)
    dur = end - start
    if dur < 30.0 or dur > 60.0:
        raise SystemExit(f"Duration {dur:.2f}s out of strict 30-60s range.")

    out_dir = ROOT / args.video_id
    out_dir.mkdir(parents=True, exist_ok=True)
    src = out_dir / "source.mp4"

    # Download only needed section with padding (fast & light on disk), tracked via source.json sidecar.
    sidecar = out_dir / "source.json"
    dl_start = max(0.0, start - 3.0)
    dl_end = end + 5.0
    need_dl = args.redownload or not src.exists()
    offset = 0.0

    if not need_dl:
        if sidecar.exists():
            sc = json.loads(sidecar.read_text(encoding="utf-8-sig"))
            sc_start, sc_end = float(sc["dl_start"]), float(sc["dl_end"])
            if sc_start <= start and end <= sc_end:
                offset = sc_start
            else:
                print(f"Cached source.mp4 [{sc_start:.2f}-{sc_end:.2f}] does not cover [{start:.2f}-{end:.2f}]; re-downloading.")
                need_dl = True
        else:
            print("No source.json sidecar found; re-downloading section to guarantee exact offset.")
            need_dl = True

    if need_dl:
        print(f"[1/4] Downloading section [{dl_start:.2f}s-{dl_end:.2f}s] (may take 1-2 min)...", flush=True)
        if src.exists():
            src.unlink()
        if sidecar.exists():
            sidecar.unlink()
        for part in out_dir.glob("source.mp4*.part"):
            part.unlink(missing_ok=True)
        ffmpeg_dir = str(Path(FFMPEG).parent) if Path(FFMPEG).exists() else None
        cmd = [sys.executable, "-m", "yt_dlp", "--force-overwrites"]
        if ffmpeg_dir:
            cmd += ["--ffmpeg-location", ffmpeg_dir]
        cmd += [
            "-f", "bv*[height<=2160][ext=mp4]+ba[ext=m4a]/b[height<=2160][ext=mp4]/bv*[height<=2160]+ba/b",
            "--merge-output-format", "mp4",
            "--download-sections", f"*{dl_start:.2f}-{dl_end:.2f}",
            "-o", str(src),
            args.url,
        ]
        last_err: Exception | None = None
        for attempt in range(1, 4):
            try:
                run(cmd)
                last_err = None
                break
            except subprocess.CalledProcessError as exc:
                last_err = exc
                for leftover in (src, *out_dir.glob("source.mp4*.part")):
                    leftover.unlink(missing_ok=True)
                if attempt < 3:
                    wait = attempt * 3
                    print(f"Download failed (attempt {attempt}/3), retrying in {wait}s...")
                    time.sleep(wait)
        if last_err is not None:
            raise last_err
        sidecar.write_text(json.dumps({"dl_start": round(dl_start, 3), "dl_end": round(dl_end, 3)}, indent=2), encoding="utf-8")
        offset = dl_start

    # Relative cut inside source.mp4 when section-downloaded
    cut_ss = max(0.0, start - offset)
    cut_to = cut_ss + dur

    if args.blur:
        vf = (
            "split[bg][fg];"
            "[bg]scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,boxblur=20:10[bgb];"
            "[fg]scale=1080:-2:flags=lanczos,unsharp=3:3:0.3:3:3:0.0[fgs];"
            "[bgb][fgs]overlay=(W-w)/2:(H-h)/2,fps=30"
        )
    else:
        # Sharp Lanczos scale + subtle unsharp mask to preserve detail after 16:9->9:16 crop.
        vf = "scale=-2:1920:flags=lanczos,crop=1080:1920,unsharp=3:3:0.35:3:3:0.0,fps=30"

    clean = out_dir / "clip_clean.mp4"
    print(f"[2/4] Encoding clip_clean.mp4 ({dur:.2f}s)...", flush=True)
    run(
        [
            FFMPEG, "-y",
            "-ss", f"{cut_ss:.3f}", "-to", f"{cut_to:.3f}",
            "-i", str(src),
            "-vf", vf,
            "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
            "-movflags", "+faststart",
            str(clean),
        ]
    )

    clip_srt = out_dir / "clip.srt"
    print("[3/4] Building clip.srt and clip.ass captions...", flush=True)
    if args.srt:
        srt_path = Path(args.srt)
        if not srt_path.is_absolute():
            srt_path = ROOT / srt_path
        cards = build_cards(parse_srt(srt_path), 0.0, dur, shift=False)
    else:
        srt_files = sorted(out_dir.glob("subs*.srt"))
        if not srt_files:
            raise SystemExit(f"No subs*.srt found in {out_dir}. Run `info` first.")
        cards = build_cards(parse_srt(srt_files[0]), start, end)

    with clip_srt.open("w", encoding="utf-8") as f:
        for i, (a, b, lines) in enumerate(cards, 1):
            f.write(f"{i}\n{fmt_srt(a)} --> {fmt_srt(b)}\n" + "\n".join(lines) + "\n\n")

    # Single-pass burn directly from source.mp4 (eliminates double H.264 generation loss!).
    # MarginV=260 keeps text above platform UI, MarginL/R=80 prevents edge cut-off.
    clip_ass = out_dir / "clip.ass"
    clip_ass.write_text(build_ass(cards), encoding="utf-8")
    final_mp4 = out_dir / "final_short.mp4"
    print("[4/4] Burning captions into final_short.mp4 and verifying...", flush=True)
    run(
        [
            FFMPEG, "-y",
            "-ss", f"{cut_ss:.3f}", "-to", f"{cut_to:.3f}",
            "-i", "source.mp4",
            "-vf", f"{vf},ass=clip.ass",
            "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
            "-movflags", "+faststart",
            "final_short.mp4",
        ],
        cwd=out_dir,
    )

    # Save 1 check frame at the longest caption line for visual verification.
    if cards:
        longest = max(cards, key=lambda c: max(len(l) for l in c[2]))
        check_t = max(0.2, (longest[0] + longest[1]) * 0.5)
        run(
            [FFMPEG, "-y", "-ss", f"{check_t:.2f}", "-i", str(final_mp4), "-frames:v", "1", "-update", "1", "-q:v", "3", str(out_dir / "check_frame.jpg")],
            check=False,
        )

    probe_raw = subprocess.check_output(
        [
            FFPROBE, "-v", "error",
            "-show_entries", "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate,duration",
            "-of", "json",
            str(final_mp4),
        ],
        text=True,
    )
    info = json.loads(probe_raw)
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    final_dur = float(info.get("format", {}).get("duration", 0))
    assert v and v.get("codec_name") == "h264" and v.get("width") == 1080 and v.get("height") == 1920, f"Bad video: {probe_raw}"
    assert a and a.get("codec_name") == "aac", f"Bad audio: {probe_raw}"
    assert 30.0 <= final_dur <= 60.5, f"Duration out of range: {final_dur}s"

    print(f"VERIFIED: {final_mp4}", flush=True)
    print(f"  duration={final_dur:.2f}s size={info['format']['size']}B cues={len(cards)} mode={'blur' if args.blur else 'crop'}", flush=True)
    print(f"  check_frame={out_dir / 'check_frame.jpg'}", flush=True)


def main() -> None:
    p = argparse.ArgumentParser(description="Fast 30-60s vertical YouTube Short clipper")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_info = sub.add_parser("info", help="Fetch metadata + SRT + full transcript + heatmap hints")
    p_info.add_argument("url")
    p_info.add_argument("--lang", default="en")
    p_info.add_argument("--limit", type=int, default=120)
    p_info.set_defaults(func=cmd_info)

    p_cand = sub.add_parser("candidates", help="Re-rank top 30-60s moments from cached subs.en.srt")
    p_cand.add_argument("video_id")
    p_cand.add_argument("--top", type=int, default=5)
    p_cand.set_defaults(func=cmd_candidates)

    p_cut = sub.add_parser("cut", help="Download section, cut 9:16, burn captions, verify")
    p_cut.add_argument("url")
    p_cut.add_argument("video_id")
    p_cut.add_argument("start", type=float)
    p_cut.add_argument("end", type=float)
    p_cut.add_argument("--blur", action="store_true", help="Use blurred 16:9 background instead of center crop")
    p_cut.add_argument("--srt", help="Use this caption SRT (timestamps relative to clip start) instead of slicing source subs")
    p_cut.add_argument("--redownload", action="store_true")
    p_cut.set_defaults(func=cmd_cut)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
