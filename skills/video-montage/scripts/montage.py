#!/usr/bin/env python3
"""Edit real footage with FFmpeg: inspect, cut, caption, mix, export. Standard library only."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FORMATS = {"youtube": (1920, 1080), "tiktok": (1080, 1920), "square": (1080, 1080)}
NEEDED_FILTERS = ("subtitles", "drawtext", "loudnorm", "sidechaincompress", "silencedetect")


TAG = "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"
TAGS = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]


def run(cmd: list, cwd=None) -> str:
    result = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True, errors="replace")
    if result.returncode:
        sys.exit(f"Command failed: {' '.join(str(c) for c in cmd[:6])} ...\n{result.stderr[-2500:]}")
    return result.stdout + result.stderr


def ffmpeg(*args, cwd=None, loglevel="error") -> str:
    return run(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", loglevel, "-y", *args], cwd=cwd)


def ratio(text: str) -> float:
    num, _, den = text.partition("/")
    return float(num) / float(den) if float(den or 0) else 0.0


def has_filter(name: str) -> bool:
    return bool(re.search(rf"^\s*\S+\s+{name}\s", run(["ffmpeg", "-hide_banner", "-filters"]), re.MULTILINE))


def colour(info: dict, tonemap: bool) -> str:
    """Bring any source to ordinary SDR colours, so clips from different cameras match."""
    if info["hdr"] and tonemap:
        return ("zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
                "zscale=p=bt709:t=bt709:m=bt709:r=tv,eq=gamma=1.13:contrast=1.05,"  # Set on real iPhone footage.
                f"format=yuv420p,{TAG}")
    matrix = {"bt709": "bt709", "bt2020nc": "bt2020", "smpte170m": "bt601", "bt470bg": "bt601"}.get(
        info["matrix"], "bt709" if min(info["width"], info["height"]) >= 720 else "bt601")
    return f"scale=in_color_matrix={matrix}:out_color_matrix=bt709:out_range=tv,{TAG}"


def loudness(path) -> float | None:
    log = ffmpeg("-i", path, "-vn", "-af", "ebur128", "-f", "null", "-", loglevel="info")
    values = re.findall(r"I:\s+(-?[\d.]+) LUFS", log)
    return float(values[-1]) if values and float(values[-1]) > -69 else None


def probe(path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True, text=True,
    )
    if out.returncode:
        sys.exit(f"Cannot read {path}: {out.stderr.strip()}")
    data = json.loads(out.stdout)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    info = {
        "file": str(path),
        "duration": round(float(data["format"].get("duration", 0)), 3),
        "audio": bool(audio),
    }
    if audio:
        info.update(channels=audio.get("channels", 2),
                    audio_end=round(float(audio.get("start_time", 0)) + float(audio.get("duration", info["duration"])), 3))
    if video:
        width, height = video["width"], video["height"]
        rotation = next((int(d["rotation"]) for d in video.get("side_data_list", []) if "rotation" in d), 0)
        if abs(rotation) % 180 == 90:
            width, height = height, width
        average, nominal = ratio(video["avg_frame_rate"]), ratio(video["r_frame_rate"])
        info.update(width=width, height=height, codec=video["codec_name"], fps=round(average, 3),
                    variable_fps=bool(nominal) and abs(average / nominal - 1) > 0.05,
                    matrix=video.get("color_space", "unknown"), hdr=video.get("color_transfer") in ("arib-std-b67", "smpte2084"))
    return info


def parse_silences(log: str, duration: float) -> list:
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+(?:e[+-]?\d+)?)", log)]
    ends = [float(x) for x in re.findall(r"silence_end: (-?[\d.]+(?:e[+-]?\d+)?)", log)]
    ends += [duration] * (len(starts) - len(ends))
    return [(max(0.0, s), min(e, duration)) for s, e in zip(starts, ends)]


def keep_segments(silences: list, duration: float, pad: float, minimum: float) -> list:
    """Turn silences into the spans to keep, leaving `pad` seconds of air around speech."""
    spans, cursor = [], 0.0
    for start, end in silences:
        if start > cursor:
            spans.append([cursor, start])
        cursor = max(cursor, end)
    if cursor < duration:
        spans.append([cursor, duration])
    merged = []
    for start, end in spans:
        if end - start < minimum:
            continue
        start, end = max(0.0, start - pad), min(duration, end + pad)
        if merged and start <= merged[-1][1]:
            merged[-1][1] = end
        else:
            merged.append([start, end])
    return [[round(a, 3), round(b, 3)] for a, b in merged]


def load_words(path: Path) -> list:
    """Accept a flat word list or Whisper JSON produced with word timestamps."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        if "transcription" in data:  # whisper.cpp, run with one word per line
            data["words"] = [{"word": t["text"], "start": t["offsets"]["from"] / 1000, "end": t["offsets"]["to"] / 1000}
                             for t in data["transcription"]]
        data = data.get("words") or [w for s in data.get("segments", []) for w in s.get("words", [])]
    words = [{"word": str(w.get("word", w.get("text", ""))).strip(), "start": float(w["start"]), "end": float(w["end"]),
              **({"accent": True} if w.get("accent") else {})}
             for w in data if "start" in w and "end" in w]
    words = [w for w in words if w["word"]]
    if not words:
        sys.exit(f"{path}: no word timestamps. Transcribe again with word-level timestamps.")
    return words


def remap_words(words: list, spans: list) -> tuple:
    """Move word times onto the cut. Spans are (start, end, belongs to this source, overlap with the next span).
    Also return words cut through."""
    out, clipped, clock = [], [], 0.0
    spans = [(*s, 0.0)[:4] for s in spans]
    for n, (start, end, wanted, overlap_next) in enumerate(spans):
        # A zoom change inside one take is not a cut for the ear.
        goes_on = n + 1 < len(spans) and wanted and spans[n + 1][2] and abs(spans[n + 1][0] - end) < 0.01 and not overlap_next
        came_on = n > 0 and wanted and spans[n - 1][2] and abs(spans[n - 1][1] - start) < 0.01 and not spans[n - 1][3]
        for i, word in enumerate(words if wanted else []):
            overlap, length = min(word["end"], end) - max(word["start"], start), max(word["end"] - word["start"], 0.01)
            if overlap < 0.3 * length:  # Transcription times are often a few hundredths off: be tolerant.
                continue
            joined = (goes_on and word["end"] > end) or (came_on and word["start"] < start)
            if overlap < 0.8 * length and not joined:
                clipped.append((word["word"], word["start"]))
            if out and out[-1]["index"] == i:  # The same word continues in the next segment.
                out[-1]["end"] = min(word["end"], end) - start + clock
                continue
            out.append({**word, "index": i, "start": round(max(word["start"], start) - start + clock, 3),
                        "end": round(min(word["end"], end) - start + clock, 3)})
        clock += end - start - overlap_next
    return out, clipped


def group_words(words: list, max_words: int, max_chars: int = 99, max_gap: float = 0.6) -> list:
    groups = []
    for word in words:
        if (groups and len(groups[-1]) < max_words
                and sum(len(w["word"]) + 1 for w in groups[-1]) + len(word["word"]) <= max_chars and word["start"] - groups[-1][-1]["end"] <= max_gap
                and groups[-1][-1]["word"][-1] not in ".!?"):
            groups[-1].append(word)
        else:
            groups.append([word])
    for before, after in zip(groups, groups[1:]):  # Avoid a lone last word on screen.
        moved = before[-1]["word"]
        if (len(after) == 1 and len(before) > 1 and moved[-1] not in ".!?" and after[0]["start"] - before[-1]["end"] <= max_gap
                and len(moved) + 1 + len(after[0]["word"]) <= max_chars):
            after.insert(0, before.pop())
    return groups


def ass_time(seconds: float) -> str:
    cs = max(0, round(seconds * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def ass_colour(value: str) -> str:
    value = value.lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", value):
        sys.exit(f"Invalid colour {value!r}; use RRGGBB.")
    return f"&H00{value[4:6]}{value[2:4]}{value[0:2]}".upper()


def build_quiet_ass(words: list, fmt: str, font: str, accent: str, max_words: int, scale: float, style: str,
                    upper: bool = False, y_share: float | None = None) -> str:
    """Discreet captions: `single` (a word or two), `mono` (small technical capitals), `accent` (key words in colour)."""
    width, height = FORMATS[fmt]
    vertical = height > width
    share = {"single": 0.052, "mono": 0.036, "accent": 0.058}[style] * (1 if vertical else 0.5)
    usual = {"single": 0.62, "mono": 0.78, "accent": 0.66}[style] if vertical else 0.86
    size, y, room = round(width * share * scale), round(height * (y_share or usual)), width * 0.86
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "WrapStyle: 0",
        "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        f"Style: Quiet,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H78000000,{-1 if style == 'single' else 0},0,0,0,100,100,"
        f"{-size * 0.03 if style == 'single' else 0:.1f},0,1,{max(1, size // 26)},{max(1, size // 22)},5,{round(width * 0.09)},{round(width * 0.09)},0,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    ready = [{**w, "word": clean(w["word"]).upper() if upper or style == "mono" else clean(w["word"])} for w in words]
    groups, current = [], []
    for word in ready:  # Key words stand apart from the others; neighbours that are both key words stay together.
        apart = style == "accent" and current and bool(word.get("accent")) != bool(current[-1].get("accent"))
        if current and (apart or len(current) >= max_words or word["start"] - current[-1]["end"] > 0.6
                        or current[-1]["word"][-1] in ".!?"):
            groups.append(current)
            current = [word]
        else:
            current.append(word)
    groups += [current] if current else []
    for before, after in zip(groups, groups[1:]):  # Avoid a lone last word on screen.
        if (style != "single" and len(after) == 1 and len(before) > 2 and before[-1]["word"][-1] not in ".!?"
                and bool(before[-1].get("accent")) == bool(after[0].get("accent")) and after[0]["start"] - before[-1]["end"] <= 0.6):
            after.insert(0, before.pop())
    for n, group in enumerate(groups):
        end = min(group[-1]["end"] + 0.35, groups[n + 1][0]["start"] if n + 1 < len(groups) else float("inf"))
        key = style == "accent" and group[0].get("accent")
        text = " ".join(w["word"] for w in group)
        large = min(size * 1.9, room / (0.64 * len(text)))
        look = f"\\fs{round(large)}\\b1\\c{ass_colour(accent)}&\\blur8\\t(0,140,\\blur0)" if key else ""
        if style != "mono":
            text = text.rstrip(".,;:")
        lines.append(f"Dialogue: 0,{ass_time(group[0]['start'])},{ass_time(end)},Quiet,,0,0,0,,"
                     f"{{\\pos({width // 2},{y})\\fad(70,0){look}}}{text}")
    return "\n".join(lines) + "\n"


def build_ass(words: list, fmt: str, font: str, highlight: str, max_words: int, scale: float = 1, upper: bool = False) -> str:
    width, height = FORMATS[fmt]
    vertical = height > width
    size = round(width * (0.1 if vertical else 0.036) * scale)
    # Vertical apps cover the bottom and right edge with their own interface.
    side, bottom = (round(width * 0.09), round(height * 0.27)) if vertical else (round(width * 0.1), round(height * 0.08))
    white, active = "&H00FFFFFF", ass_colour(highlight)
    room = width - 2 * side
    glyph = 0.66 if upper else 0.56  # Average width of a bold letter, as a share of the font size.
    max_chars = max(8, int(room / (glyph * size))) if vertical else 99
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "WrapStyle: 0",
        "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        f"Style: Main,{font},{size},{white},{white},&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,"
        f"{max(3, size // 11)},{max(1, size // 40)},2,{side},{side},{bottom},1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    groups = group_words([{**w, "word": clean(w["word"]).upper() if upper else clean(w["word"])} for w in words],
                         max_words, max_chars)
    for g, group in enumerate(groups):
        limit = groups[g + 1][0]["start"] if g + 1 < len(groups) else float("inf")
        needed = glyph * size * len(" ".join(w["word"] for w in group))
        shrink = f"{{\\fs{int(size * room / needed)}}}" if vertical and needed > room else ""
        for i, word in enumerate(group):
            end = group[i + 1]["start"] if i + 1 < len(group) else min(word["end"] + 0.15, limit)
            if end <= word["start"]:
                continue
            text = " ".join(f"{{\\c{active}&}}{w['word']}{{\\c{white}&}}" if j == i else w["word"]
                            for j, w in enumerate(group))
            lines.append(f"Dialogue: 0,{ass_time(word['start'])},{ass_time(end)},Main,,0,0,0,,{shrink}{text}")
    return "\n".join(lines) + "\n"


def clean(text: str) -> str:
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def cmd_doctor(_args) -> None:
    ok = True
    for tool in ("ffmpeg", "ffprobe"):
        found = shutil.which(tool)
        ok &= bool(found)
        print(f"{'ok     ' if found else 'MISSING'} {tool}")
    if ok:
        for name in NEEDED_FILTERS:
            found = has_filter(name)
            ok &= found
            print(f"{'ok     ' if found else 'MISSING'} filter {name}")
        print(f"{'ok     ' if has_filter('zscale') else 'none   '} filter zscale (converts HDR phone footage)")
    whisper = next((t for t in ("whisper", "whisper-cli", "mlx_whisper") if shutil.which(t)), None)
    print(f"{'ok     ' if whisper else 'none   '} transcription ({whisper or 'needed for captions, unless word timestamps already exist'})")
    sys.exit(0 if ok else 1)


def cmd_probe(args) -> None:
    print(json.dumps([probe(f) for f in args.files], indent=2))


def cmd_sheet(args) -> None:
    info = probe(args.input)
    count = args.cols * args.rows
    step = max(info["duration"] / count, 0.05)
    filters = (f"fps=1/{step:.4f}:round=up,scale=320:-2,"
               f"drawtext=text='%{{pts\\:hms}}':x=6:y=6:fontsize=20:fontcolor=white:box=1:boxcolor=black@0.6,"
               f"tile={args.cols}x{args.rows}")
    ffmpeg("-i", args.input, "-vf", filters, "-frames:v", 1, "-update", 1, args.output)
    print(f"{args.output}: about one frame every {step:.2f}s")


def cmd_silences(args) -> None:
    info = probe(args.input)
    if not info["audio"]:
        sys.exit(f"{args.input} has no audio track.")
    log = ffmpeg("-i", args.input, "-vn", "-af", f"silencedetect=noise={args.noise}dB:d={args.min_silence}",
                 "-f", "null", "-", loglevel="info")
    heard = min(info["audio_end"], info["duration"])
    spans = keep_segments(parse_silences(log, heard), heard, args.pad, args.min_keep)
    plan = {"segments": [{"file": str(Path(args.input).resolve()), "start": a, "end": b} for a, b in spans]}
    Path(args.output).write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    kept = sum(b - a for a, b in spans)
    print(f"{args.output}: {len(spans)} segments, {kept:.1f}s kept of {info['duration']:.1f}s")


def read_plan(path: str) -> list:
    """Segments with resolved sources."""
    plan = Path(path).resolve()
    segments = json.loads(plan.read_text(encoding="utf-8")).get("segments", [])
    if not segments:
        sys.exit("The plan has no segments.")
    return [{**s, "file": (plan.parent / s["file"]).resolve(), "start": float(s["start"]), "end": float(s["end"])}
            for s in segments]


def cut_parts(args, segments: list) -> None:
    """One file per part, when the plan announces transitions with `overlap`."""
    parts, output = [[]], Path(args.output).resolve()
    for seg in segments:
        parts[-1].append({**seg, "file": str(seg["file"]), "overlap": 0})
        if seg.get("overlap"):
            parts.append([])
    parts = [p for p in parts if p]
    for n, part in enumerate(parts, 1):
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp, "part.json")
            plan.write_text(json.dumps({"segments": part}), encoding="utf-8")
            cmd_cut(argparse.Namespace(**{**vars(args), "plan": str(plan), "output": str(output.with_name(f"{output.stem}-{n}{output.suffix}"))}))
    print(f"{len(parts)} parts. Join them in order with transitions.py, using each `overlap` as --duration.", file=sys.stderr)


def cmd_cut(args) -> None:
    segments, fps = read_plan(args.plan), args.fps
    if any(s.get("overlap") for s in segments):
        return cut_parts(args, segments)
    width, height = FORMATS[args.format]
    if args.preview:
        width, height = width // 2 // 2 * 2, height // 2 // 2 * 2
    cache = {}
    for n, seg in enumerate(segments, 1):
        info = cache.setdefault(seg["file"], None) or probe(seg["file"])
        cache[seg["file"]] = info
        if not 0 <= seg["start"] < seg["end"] <= info["duration"] + 0.1:
            sys.exit(f"Segment {n}: {seg['start']}-{seg['end']}s is outside {seg['file'].name} ({info['duration']}s).")
    output = Path(args.output).resolve()
    if output in cache:
        sys.exit("Refusing to overwrite a source file.")
    tonemap = any(i["hdr"] for i in cache.values()) and has_filter("zscale")
    if any(i["hdr"] for i in cache.values()) and not tonemap:
        print("WARNING: HDR footage, but this FFmpeg has no zscale filter. Colours will look flat.", file=sys.stderr)
    clock = 0.0
    with tempfile.TemporaryDirectory() as tmp:
        for n, seg in enumerate(segments):
            info, start = cache[seg["file"]], seg["start"]
            # Lengths follow one frame grid, so rounding never adds up over many cuts.
            first, clock = round(clock * fps), clock + seg["end"] - start
            frames = max(1, round(clock * fps) - first)
            length, zoom = frames / fps, float(seg.get("zoom", 1))
            fx, fy = float(seg.get("focus_x", 0.5)), float(seg.get("focus_y", 0.5))
            if args.fit == "pad":
                frame = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                         f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2")
            else:
                w, h = round(width * zoom / 2) * 2, round(height * zoom / 2) * 2
                frame = (f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
                         f"crop={width}:{height}:'min(max(iw*{fx}-ow/2,0),iw-ow)':'min(max(ih*{fy}-oh/2,0),ih-oh)'")
            # Screen recordings store no frame while nothing moves: read from earlier to find the picture on screen.
            lead = min(start, 60) if info["variable_fps"] else 0
            inputs = ["-ss", start - lead, "-t", length + lead + 0.5, "-i", seg["file"]]
            if not info["audio"]:
                inputs += ["-f", "lavfi", "-t", length, "-i", "anullsrc=r=48000:cl=stereo"]
            sound = f"atrim=start={lead},asetpts=PTS-STARTPTS," if lead else ""
            stereo = "pan=stereo|c0=c0|c1=c0" if info.get("channels") == 1 else "aformat=channel_layouts=stereo"
            fade = min(0.012, length / 4)  # Hides clicks at the joins.
            ffmpeg(*inputs, "-map", "0:v:0", "-map", "0:a:0" if info["audio"] else "1:a:0",
                   "-vf", f"fps={fps}:start_time=0,trim=start_frame={round(lead * fps)},setpts=PTS-STARTPTS,"
                          f"{colour(info, tonemap)},{frame},setsar=1,format=yuv420p,{TAG},tpad=stop_mode=clone:stop=-1",
                   "-af", f"{sound}aresample=48000:async=1:first_pts=0,{stereo},apad,atrim=0:{length:.6f},"
                          f"afade=t=in:d={fade:.4f},afade=t=out:st={length - fade:.4f}:d={fade:.4f}",
                   "-frames:v", frames, "-c:v", "libx264", "-preset", "ultrafast" if args.preview else "fast",
                   "-crf", 28 if args.preview else 16, *TAGS, "-c:a", "pcm_s16le", f"{tmp}/{n:05d}.mov")
        Path(tmp, "list.txt").write_text("".join(f"file '{n:05d}.mov'\n" for n in range(len(segments))))
        ffmpeg("-f", "concat", "-i", "list.txt", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
               "-movflags", "+faststart", output, cwd=tmp)
    print(json.dumps(probe(output)))


def cmd_captions(args) -> None:
    vertical = args.format == "tiktok"
    words = load_words(Path(args.words))
    if args.plan:
        segments = read_plan(args.plan)
        source = Path(args.source).resolve() if args.source else segments[0]["file"]
        if not args.source and len({s["file"] for s in segments}) > 1:
            sys.exit("The plan uses several files: pass --source with the file these words come from.")
        words, clipped = remap_words(words, [(s["start"], s["end"], s["file"] == source, float(s.get("overlap", 0))) for s in segments])
        if not words:
            sys.exit("No word falls inside the plan. Check --source and the timestamps.")
        if clipped:
            print("CHECK, by the transcript a cut goes through: " + ", ".join(f"{w!r} at {t:.2f}s" for w, t in clipped), file=sys.stderr)
    words = [w for w in words if w["start"] >= args.after]
    if not words:
        sys.exit("No word is left after --after.")
    if args.style == "bold":
        text = build_ass(words, args.format, args.font, args.highlight, args.max_words or (3 if vertical else 7),
                         args.size, args.upper)
    else:
        count = args.max_words or {"single": 2, "mono": 4, "accent": 3}[args.style]
        text = build_quiet_ass(words, args.format, args.font, args.highlight, count, args.size, args.style, args.upper, args.y)
    Path(args.output).write_text(text, encoding="utf-8")
    print(f"{args.output}: {text.count('Dialogue:')} caption states")


def cmd_finish(args) -> None:
    info = probe(args.input)
    if (info["width"], info["height"]) not in FORMATS.values():
        print(f"WARNING: {info['width']}x{info['height']} is not a final size. Is this a preview?", file=sys.stderr)
    output = Path(args.output).resolve()
    if output == Path(args.input).resolve():
        sys.exit("Refusing to overwrite the input.")
    with tempfile.TemporaryDirectory() as tmp:
        graph, inputs = [], ["-i", Path(args.input).resolve()]
        if args.captions:
            shutil.copy(args.captions, Path(tmp, "captions.ass"))  # Avoids filter path escaping.
            graph.append("[0:v]subtitles=captions.ass,format=yuv420p[v]")
        else:
            graph.append("[0:v]format=yuv420p[v]")
        voice = "[0:a]" if info["audio"] else None
        if args.music:
            inputs += ["-stream_loop", -1, "-i", Path(args.music).resolve()]
            fade = max(info["duration"] - 2, 0)
            bed, speech = loudness(args.music), loudness(args.input) if voice else None
            if bed is None:
                sys.exit("The music file is silent.")
            # Relative to the voice: music files differ too much in level for a fixed gain.
            gain = (speech if speech is not None else -20) - args.music_gap - bed
            graph.append(f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={gain:.1f}dB,atrim=0:{info['duration']},"
                         f"afade=t=out:st={fade}:d=2[m]")
            if voice:
                graph.append("[0:a]asplit[voice][key]")
                graph.append("[m][key]sidechaincompress=threshold=0.04:ratio=3:attack=20:release=400[duck]")
                graph.append("[voice][duck]amix=inputs=2:duration=first:normalize=0[mix]")
                voice = "[mix]"
            else:
                voice = "[m]"
        maps = ["-map", "[v]"]
        if voice:
            graph.append(f"{voice}loudnorm=I={args.lufs}:TP=-1.5:LRA=11,aresample=48000[a]")
            maps += ["-map", "[a]", "-c:a", "aac", "-b:a", "192k"]
        ffmpeg(*inputs, "-filter_complex", ";".join(graph), *maps, "-t", info["duration"], "-c:v", "libx264",
               "-preset", "medium", "-crf", args.crf, *TAGS, "-movflags", "+faststart", output, cwd=tmp)
    print(json.dumps(probe(output)))


def flashes(brightness: list, fps: float) -> list:
    """Seconds that hold more than three flashes: a jump up and back down of the average brightness."""
    turns, low, high, rising = [], brightness[0], brightness[0], None
    for i, value in enumerate(brightness):
        low, high = min(low, value), max(high, value)
        if rising is not True and value - low > 25:
            turns.append(i)
            rising, high = True, value
        elif rising is not False and high - value > 25:
            turns.append(i)
            rising, low = False, value
    pairs = turns[::2]
    return sorted({int(pairs[i] / fps) for i in range(len(pairs) - 3) if pairs[i + 3] - pairs[i] <= fps})


def cmd_check(args) -> None:
    """Measure what can be measured. Interest cannot."""
    info, notes = probe(args.input), []
    if "width" not in info:
        sys.exit("This file has no picture.")
    if (info["width"], info["height"]) not in FORMATS.values():
        notes.append(f"size is {info['width']}x{info['height']}, not a final format")
    log = ffmpeg("-i", args.input, "-an", "-vf", "scale=160:-2,blackdetect=d=0.12:pix_th=0.06,freezedetect=n=0.0008:d=2,signalstats,"
                 "metadata=print:key=lavfi.signalstats.YAVG", "-f", "null", "-", loglevel="info")
    for start, end in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log):
        if float(end) < info["duration"] - 0.2:
            notes.append(f"black picture from {float(start):.2f}s to {float(end):.2f}s")
    for start in re.findall(r"freeze_start: ([\d.]+)", log):
        notes.append(f"still picture for more than 2s from {float(start):.2f}s: intended?")
    levels = [float(v) for v in re.findall(r"YAVG=([\d.]+)", log)]
    for second in flashes(levels, info["fps"] or 30) if levels else []:
        notes.append(f"more than three flashes within a second near {second}s: risk for photosensitive viewers")
    if info["audio"]:
        level = loudness(args.input)
        if level is None:
            notes.append("the sound is silent")
        elif not -16.5 <= level <= -12.5:
            notes.append(f"loudness is {level} LUFS; about -14 is expected")
        peak = re.findall(r"max_volume: (-?[\d.]+) dB", ffmpeg("-i", args.input, "-vn", "-af", "volumedetect", "-f", "null", "-", loglevel="info"))
        if peak and float(peak[-1]) > -0.3:
            notes.append(f"peaks reach {peak[-1]} dB: possible distortion")
        heard = ffmpeg("-i", args.input, "-vn", "-af", "silencedetect=noise=-45dB:d=1.5", "-f", "null", "-", loglevel="info")
        for start, end in parse_silences(heard, info["duration"]):
            notes.append(f"silence from {start:.1f}s to {end:.1f}s: intended?")
    else:
        notes.append("there is no sound track")
    if args.captions:
        last, states = 0.0, re.findall(r"^Dialogue: \d+,(\d+):(\d+):([\d.]+),(\d+):(\d+):([\d.]+),\w+,,0,0,0,,(.*)$",
                                       Path(args.captions).read_text(encoding="utf-8"), re.MULTILINE)
        shown = {}
        for h1, m1, s1, h2, m2, s2, text in states:
            begin, end = int(h1) * 3600 + int(m1) * 60 + float(s1), int(h2) * 3600 + int(m2) * 60 + float(s2)
            plain, last = re.sub(r"\{[^}]*\}", "", text), max(last, end)
            key = next((k for k in shown if k[1] == plain and abs(shown[k][1] - begin) < 0.05), (begin, plain))
            shown[key] = (shown.get(key, (begin,))[0], end)
        fast = [(b, t) for (b, t), (_, e) in shown.items() if len(t) / max(e - b, 0.01) > 32]
        if len(fast) > max(2, len(shown) * 0.1):
            notes.append(f"{len(fast)} of {len(shown)} captions pass too fast to read, first at {fast[0][0]:.2f}s ({fast[0][1]!r})")
        if last > info["duration"] + 0.2:
            notes.append(f"captions run until {last:.1f}s, after the end of the video: wrong plan or wrong file?")
    for note in notes:
        print(f"LOOK: {note}")
    print(f"{len(notes)} point(s) to look at. This measures technique only: open the frames, and have someone listen.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="check the local tools").set_defaults(func=cmd_doctor)

    p = sub.add_parser("probe", help="describe media files as JSON")
    p.add_argument("files", nargs="+")
    p.set_defaults(func=cmd_probe)

    p = sub.add_parser("sheet", help="timestamped contact sheet, to look at footage")
    p.add_argument("input")
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--cols", type=int, default=5)
    p.add_argument("--rows", type=int, default=4)
    p.set_defaults(func=cmd_sheet)

    p = sub.add_parser("silences", help="write a cut plan without the silences")
    p.add_argument("input")
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--noise", type=float, default=-35, help="silence threshold in dB")
    p.add_argument("--min-silence", type=float, default=0.5)
    p.add_argument("--pad", type=float, default=0.12)
    p.add_argument("--min-keep", type=float, default=0.25)
    p.set_defaults(func=cmd_silences)

    p = sub.add_parser("cut", help="assemble a cut plan")
    p.add_argument("plan")
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--format", choices=FORMATS, default="youtube")
    p.add_argument("--fit", choices=("crop", "pad"), default="crop")
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--preview", action="store_true", help="half size, fast")
    p.set_defaults(func=cmd_cut)

    p = sub.add_parser("captions", help="word-highlighted ASS captions from word timestamps")
    p.add_argument("words")
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--format", choices=FORMATS, default="tiktok")
    p.add_argument("--plan", help="cut plan: moves word times from the source file to the cut")
    p.add_argument("--source", help="with --plan, the file the words were transcribed from")
    p.add_argument("--style", choices=("bold", "single", "mono", "accent"), default="bold",
                   help="accent colours the words marked \"accent\": true in the JSON")
    p.add_argument("--font", default="Arial")
    p.add_argument("--highlight", default="FFD400", help="RRGGBB")
    p.add_argument("--max-words", type=int)
    p.add_argument("--y", type=float, help="vertical position from 0 to 1, for the single, mono and accent styles")
    p.add_argument("--after", type=float, default=0, help="no caption before this time of the cut, such as during an animated title")
    p.add_argument("--size", type=float, default=1, help="1 is the normal size")
    p.add_argument("--upper", action="store_true", help="capital letters")
    p.set_defaults(func=cmd_captions)

    p = sub.add_parser("finish", help="burn captions, duck music, normalise loudness, export")
    p.add_argument("input")
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--captions")
    p.add_argument("--music")
    p.add_argument("--music-gap", type=float, default=14, help="how far music sits below the voice, in dB")
    p.add_argument("--lufs", type=float, default=-14)
    p.add_argument("--crf", type=int, default=18)
    p.set_defaults(func=cmd_finish)

    p = sub.add_parser("check", help="look for technical faults in a finished video")
    p.add_argument("input")
    p.add_argument("--captions", help="the .ass file that was burned in")
    p.set_defaults(func=cmd_check)

    args = parser.parse_args()
    if getattr(args, "output", None):
        Path(args.output).resolve().parent.mkdir(parents=True, exist_ok=True)
    args.func(args)


if __name__ == "__main__":
    main()
