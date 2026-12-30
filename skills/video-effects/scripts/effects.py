#!/usr/bin/env python3
"""Visual techniques for real footage, built on FFmpeg. Standard library only."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TAGS = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
ENCODE = ["-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", *TAGS, "-c:a", "aac",
          "-b:a", "192k", "-movflags", "+faststart"]
TAG = "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"
# Coming back from RGB needs an explicit matrix: FFmpeg would otherwise pick another one and shift the colours.
TO_YUV = f"scale=in_color_matrix=bt709:out_color_matrix=bt709:out_range=tv,format=yuv420p,{TAG}"
FONTS = ("/System/Library/Fonts/Supplemental/Arial Black.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf")
NEEDED_FILTERS = ("drawtext", "rgbashift", "tmix", "xfade", "zoompan", "maskedmerge", "sendcmd", "vidstabdetect")


def ffmpeg(*args, cwd=None) -> None:
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y", *[str(a) for a in args]]
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="replace")
    if result.returncode:
        sys.exit(f"FFmpeg failed:\n{result.stderr[-2500:]}")


def ratio(text: str) -> float:
    num, _, den = (text or "0/1").partition("/")
    return float(num) / float(den or 1) if float(den or 1) else 0.0


def probe(path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, text=True)
    if out.returncode:
        sys.exit(f"Cannot read {path}: {out.stderr.strip()}")
    data = json.loads(out.stdout)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    if video is None:
        sys.exit(f"{path} has no video.")
    width, height = video["width"], video["height"]
    rotation = next((int(d["rotation"]) for d in video.get("side_data_list", []) if "rotation" in d), 0)
    if abs(rotation) % 180 == 90:
        width, height = height, width
    average, nominal = ratio(video["avg_frame_rate"]), ratio(video["r_frame_rate"])
    total = float(data["format"].get("duration", 0))
    duration = float(video.get("duration", total))
    start = float(video.get("start_time", 0))
    space = video.get("color_space", "unknown")
    matrix = {"bt709": "bt709", "bt2020nc": "bt2020", "smpte170m": "bt601", "bt470bg": "bt601"}.get(
        space, "bt709" if min(width, height) >= 720 else "bt601")
    uneven = bool(average and nominal and abs(average / nominal - 1) > 0.05)
    offset = bool(audio) and (abs(float(audio.get("start_time", 0)) - start) > 0.05
                              or abs(float(audio.get("duration", duration)) - duration) > 0.1)
    return {"w": width // 2 * 2, "h": height // 2 * 2, "duration": duration, "matrix": matrix,
            "fps": round(min(nominal, 60) if uneven else average or 30, 3),
            "audio": bool(audio), "mono": bool(audio) and audio.get("channels") == 1, "regular": not (uneven or offset)}


def prepare(path, folder: str, name: str) -> str:
    """Return a clip whose picture and sound start together, last the same time, and have a constant rate."""
    info = probe(path)
    if info["regular"]:
        return str(path)
    out = f"{folder}/{name}.mkv"
    sound_args = (["-map", "0:a:0", "-af", "aresample=async=1:first_pts=0,apad", "-c:a", "pcm_s16le"] if info["audio"] else [])
    ffmpeg("-i", full(path), "-map", "0:v:0", *sound_args, "-vf",
           f"fps={info['fps']}:start_time=0,tpad=stop_mode=clone:stop=-1", "-t", info["duration"], "-c:v", "libx264",
           "-preset", "veryfast", "-crf", 10, out)
    return out


def between(windows: list) -> str:
    """FFmpeg timeline expression for 'start-end' windows; no window means always on."""
    if not windows:
        return "1"
    parts = []
    for window in windows:
        match = re.fullmatch(r"([\d.]+)-([\d.]+)", window)
        if not match or float(match[1]) >= float(match[2]):
            sys.exit(f"Invalid window {window!r}; use start-end in seconds, such as 2.0-2.4.")
        parts.append(f"between(t,{match[1]},{match[2]})")
    return "+".join(parts)


def atempo(speed: float) -> str:
    """Older FFmpeg builds limit one atempo stage to 0.5-2."""
    stages = []
    while speed > 2:
        stages.append(2.0)
        speed /= 2
    while speed < 0.5:
        stages.append(0.5)
        speed /= 0.5
    return ",".join(f"atempo={s:.5f}" for s in stages + [speed])


def match_transform(box_a: list, box_b: list, width: int, height: int) -> tuple:
    """Scale and offset for clip B so its subject lands on clip A's, with no empty border."""
    scale = max(1.0, box_a[3] / box_b[3])
    centre_a = (box_a[0] + box_a[2] / 2, box_a[1] + box_a[3] / 2)
    centre_b = ((box_b[0] + box_b[2] / 2) * scale, (box_b[1] + box_b[3] / 2) * scale)
    x = min(max(centre_b[0] - centre_a[0], 0), width * scale - width)
    y = min(max(centre_b[1] - centre_a[1], 0), height * scale - height)
    return round(scale, 4), round(x), round(y)


def font_option(font: str | None) -> str:
    path = font or next((f for f in FONTS if Path(f).exists()), None)
    if path is None:
        sys.exit("No default font found; pass --font /path/to/font.ttf")
    if not Path(path).exists():
        sys.exit(f"Font not found: {path}")
    return str(Path(path).resolve())


def stage_text(tmp: str, text: str, font: str | None) -> str:
    """Copy text and font next to the command so neither needs filter escaping."""
    Path(tmp, "text.txt").write_text(text, encoding="utf-8")
    shutil.copy(font_option(font), Path(tmp, "font.ttf"))
    return "textfile=text.txt:fontfile=font.ttf:expansion=none"


def full(path) -> Path:
    return Path(path).resolve()


def text_size(text: str, width: int, height: float) -> int:
    """Wanted height in pixels, reduced when the longest line would leave the frame."""
    longest = max(len(line) for line in text.splitlines() or [""])
    return round(min(height, width * 0.9 / (0.68 * max(longest, 1))))


def colour(info: dict) -> str:
    return f"scale=in_color_matrix={info['matrix']}:out_color_matrix=bt709:out_range=tv,{TAG}"


def simple(args, chain: str) -> None:
    ffmpeg("-i", args.input, "-vf", f"{colour(probe(args.input))},{chain},{TO_YUV}", *ENCODE, args.output)


def fit(info: dict, label: str, out: str, extra: str = "", source: dict | None = None) -> str:
    """Bring a clip to the size, rate and colours of `info`. `source` describes the clip itself when it differs."""
    return (f"{label}{colour(source or info)},scale={info['w']}:{info['h']}:force_original_aspect_ratio=increase,"
            f"crop={info['w']}:{info['h']},setsar=1,fps={info['fps']},format=yuv420p,{TAG}{extra}{out}")


def stereo(info: dict) -> str:
    # A plain mono to stereo conversion lowers the level by 3 dB.
    return "pan=stereo|c0=c0|c1=c0" if info["mono"] else "aformat=channel_layouts=stereo"


def sound(index: int, info: dict, duration: float, out: str, start: float = 0) -> str:
    if info["audio"]:
        return (f"[{index}:a]atrim={start}:{start + duration},asetpts=PTS-STARTPTS,aresample=48000,"
                f"{stereo(info)},apad,atrim=0:{duration}{out}")
    return f"anullsrc=r=48000:cl=stereo,atrim=0:{duration}{out}"


# --- Looks -----------------------------------------------------------------

def fx_glitch(args) -> None:
    on, s = between(args.at), args.strength
    simple(args, f"rgbashift=rh={-s}:bh={s}:gv={s // 3}:enable='{on}',"
                 f"noise=alls={min(100, s * 2)}:allf=t:enable='{on}',"
                 f"hue=h='20*sin(t*60)':enable='({on})*lt(mod(t,0.2),0.07)'")


def fx_vhs(args) -> None:
    info = probe(args.input)
    simple(args, f"scale={info['w'] // 3 // 2 * 2}:{info['h'] // 2 // 2 * 2},chromashift=cbh=4:crh=-4,gblur=sigma=0.7,"
                 f"noise=alls=14:allf=t+u,eq=contrast=0.92:saturation=1.35:brightness=0.02,"
                 f"scale={info['w']}:{info['h']}:flags=bilinear,setsar=1,"
                 f"drawgrid=w=iw:h=4:t=1:color=black@0.18,vignette=PI/5")


def blended(args, chain: str) -> None:
    """Show a temporal filter only inside the windows. Such a filter must keep running outside them, or it drops frames."""
    simple(args, f"split[o][g];[g]{chain}[g1];[o][g1]overlay=enable='{between(args.at)}'")


def fx_echo(args) -> None:
    weights = " ".join(str(i + 1) for i in range(args.frames))
    blended(args, f"tmix=frames={args.frames}:weights='{weights}'")


def fx_trails(args) -> None:
    simple(args, f"format=gbrp,lagfun=decay={args.decay}:enable='{between(args.at)}'")


def fx_film(args) -> None:
    info = probe(args.input)
    simple(args, "eq=contrast=1.08:saturation=0.85,colorbalance=rs=0.10:bs=-0.10:rh=0.06:bh=-0.08,"
                 f"noise=alls=16:allf=t,vignette='PI/4+0.05*sin(t*11)':eval=frame,"
                 f"scale={info['w'] + 16}:{info['h'] + 16},crop={info['w']}:{info['h']}:"
                 f"'8+3*sin(n*1.7)':'8+4*sin(n*2.3)',setsar=1")


def rgb(value: str) -> tuple:
    value = value.lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", value):
        sys.exit(f"Invalid colour {value!r}; use RRGGBB.")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def fx_duotone(args) -> None:
    dark, light = rgb(args.dark), rgb(args.light)
    maps = ":".join(f"{c}='{a}+({b}-{a})*val/255'" for c, a, b in zip("rgb", dark, light))
    simple(args, f"format=gray,format=gbrp,lutrgb={maps}")


def pulse(times: str, length: float) -> str:
    """Expression that jumps to 1 at each time, then fades."""
    return "min(1," + "+".join(f"gte(T,{float(t)})*lt(T,{float(t) + length * 3})*exp(-(T-{float(t)})/{length})" for t in times.split(",")) + ")"


def fx_bloom(args) -> None:
    """Overexposed for an instant, as if light burst into the lens."""
    level = pulse(args.at, args.length)
    info = probe(args.input)
    simple(args, f"split[s][g];[g]scale=iw/4:-2,eq=contrast=1.6:brightness=-0.08,gblur=sigma={info['w'] / 160:.0f},"
                 f"scale={info['w']}:{info['h']},format=gbrp[g1];[s]scale={info['w']}:{info['h']},format=gbrp[s1];"
                 f"[s1][g1]blend=all_expr='min(255,A*(1+1.1*{level})+B*1.3*{level})':"
                 f"enable='gt({level.replace('T', 't')},0.004)'")


def fx_ghost(args) -> None:
    """Several moments of the same shot at once, like a multiple exposure."""
    info = probe(args.input)
    gap, copies = max(1, round(args.gap * info["fps"])), args.copies
    size = min(gap * (copies - 1) + 1, 128)
    weights = " ".join("1" if i % gap == 0 else "0" for i in range(size))
    blended(args, f"tmix=frames={size}:weights='{weights}'")


def fx_thirds(args) -> None:
    info = probe(args.input)
    t, w, h = max(2, info["h"] // 480), info["w"], info["h"]
    on = f"enable='{between(args.at)}'"
    simple(args, ",".join(f"drawbox={b}:white@{args.opacity}:fill:{on}" for b in (
        f"{w // 3}:0:{t}:{h}", f"{2 * w // 3}:0:{t}:{h}", f"0:{h // 3}:{w}:{t}", f"0:{2 * h // 3}:{w}:{t}")))


GRADES = {
    "teal-orange": "colorbalance=rs=-0.12:gs=0.02:bs=0.12:rm=0.05:bm=-0.05:rh=0.10:bh=-0.10,eq=contrast=1.1:saturation=1.12",
    "warm-film": "curves=master='0/0.045 0.25/0.21 0.75/0.8 1/0.97',colorbalance=gs=0.03:bs=-0.01:rm=0.04:bm=-0.05:rh=0.05:bh=-0.08,eq=saturation=1.05",
    "moody": "curves=master='0/0 0.3/0.17 0.7/0.66 1/0.93',colorbalance=rs=-0.03:bs=0.05:rh=0.05:bh=-0.04,eq=saturation=0.88",
    "blue-coral": "colorbalance=rs=-0.10:bs=0.16:rm=0.02:bm=0.04:rh=0.12:gh=-0.02:bh=0.02,eq=contrast=1.05:saturation=1.2",
    "matte": "curves=master='0/0.09 0.5/0.5 1/0.92',eq=saturation=0.8",
    "flat": "eq=contrast=0.62:saturation=0.4:brightness=0.05",
}


def fx_grade(args) -> None:
    simple(args, f"split[o][g];[g]{GRADES[args.look]},format=yuv420p[g1];[o]format=yuv420p[o1];"
                 f"[g1][o1]blend=all_mode=normal:all_opacity={args.amount}")


def fx_glow(args) -> None:
    """The subject turns to light for an instant, then comes back."""
    info = probe(args.input)
    loop = ["-loop", 1, "-framerate", info["fps"]] if Path(args.matte).suffix.lower() in (".png", ".jpg", ".jpeg") else []
    w, h, small = info["w"], info["h"], 640
    level = pulse(args.at, args.length)
    graph = [f"[0:v]{colour(info)},scale={w}:{h},setsar=1,fps={info['fps']},format=gbrp[s]",
             f"[1:v]scale={small}:-2,fps={info['fps']},format=gray,split[m][n]", f"[n]gblur=sigma={small / 55:.0f}[halo]",
             f"[m][halo]blend=all_expr='max(A,B*0.75)*{level}',scale={w}:{h}:flags=bicubic,setsar=1,format=gbrp[mask]",
             f"color=0xE4ECF4:s={w}x{h}:r={info['fps']},format=gbrp[pale]", f"[s][pale][mask]maskedmerge,{TO_YUV}[v]"]
    ffmpeg("-i", args.input, *loop, "-i", args.matte, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "0:a?",
           "-t", info["duration"], *ENCODE, args.output)


def fx_pop(args) -> None:
    """Drop a cut-out object into the shot, once or many times: a pale shape for an instant, then the object."""
    info, graph, last = probe(args.input), [], "[s0]"
    places = []
    for item in args.place:
        match = re.fullmatch(r"([\d.]+),([\d.]+),([\d.]+)@([\d.]+)", item)
        if not match:
            sys.exit(f"{item!r}: use x,y,height@time with x, y and height from 0 to 1, such as 0.3,0.6,0.25@1.2.")
        places.append([float(v) for v in match.groups()])
    graph.append(f"[0:v]{colour(info)},scale={info['w']}:{info['h']},setsar=1,fps={info['fps']}[s0]")
    keyed = "scale=out_color_matrix=bt709:out_range=tv,format=yuva420p"
    graph.append(f"[1:v]format=rgba,split={len(places)}" + "".join(f"[i{n}]" for n in range(len(places))))
    for n, (x, y, size, time) in enumerate(places):
        high, stop = round(size * info["h"] / 2) * 2, f"{args.until}" if args.until else "1e9"
        grow = f"(1+0.18*exp(-max(t-{time},0)*22))"
        graph.append(f"[i{n}]scale=-2:{high},split[r{n}][q{n}]")
        graph.append(f"[q{n}]lutrgb=r=228:g=236:b=244,{keyed}[w{n}]")
        graph.append(f"[r{n}]scale=w='2*trunc(iw*{grow}/2)':h=-2:eval=frame:out_color_matrix=bt709:out_range=tv,format=yuva420p[z{n}]")
        spot = f"x={x * info['w']:.0f}-w/2:y={y * info['h']:.0f}-h/2"
        graph.append(f"{last}[z{n}]overlay={spot}:enable='between(t,{time + args.flash},{stop})'[u{n}]")
        graph.append(f"[u{n}][w{n}]overlay={spot}:enable='gte(t,{time})*lt(t,{time + args.flash})'[o{n}]")
        last = f"[o{n}]"
    graph.append(f"{last}{TO_YUV}[v]")
    ffmpeg("-i", args.input, "-loop", 1, "-framerate", info["fps"], "-i", args.cutout, "-filter_complex", ";".join(graph),
           "-map", "[v]", "-map", "0:a?", "-t", info["duration"], *ENCODE, args.output)


def fx_mirror(args) -> None:
    simple(args, "split[l][r];[l]crop=iw/2:ih:0:0[l1];[r]crop=iw/2:ih:0:0,hflip[r1];[l1][r1]hstack")


def fx_stopmotion(args) -> None:
    info = probe(args.input)
    simple(args, f"fps={args.rate},fps={info['fps']}")


# --- Camera moves on existing footage --------------------------------------

def zoom_chain(info: dict, zoom: str, x: str, y: str) -> str:
    """Animated crop. Working at double size keeps slow moves free of visible stepping."""
    return (f"fps={info['fps']},scale={info['w'] * 2}:{info['h'] * 2},zoompan=z='{zoom}':"
            f"x='min(max(iw*({x})-iw/zoom/2,0),iw-iw/zoom)':y='min(max(ih*({y})-ih/zoom/2,0),ih-ih/zoom)':"
            f"d=1:s={info['w']}x{info['h']}:fps={info['fps']},setsar=1")


def fx_punch(args) -> None:
    info = probe(args.input)
    beats = [float(b) for b in args.beats.split(",")]
    pulses = "+".join(f"gte(on/{info['fps']},{b})*exp(-(on/{info['fps']}-{b})*{args.release})" for b in beats)
    simple(args, zoom_chain(info, f"1+{args.amount}*min(1,{pulses})", str(args.x), str(args.y)))


def fx_shake(args) -> None:
    info, s = probe(args.input), args.strength
    on = between(args.at).replace("(t,", f"(on/{info['fps']},")
    simple(args, zoom_chain(info, "1.08", f"0.5+{s}*({on})*(sin(on*2.1)+sin(on*3.7))/2",
                            f"0.5+{s}*({on})*(sin(on*2.9+1)+sin(on*4.3))/2"))


def fx_focus(args) -> None:
    info = probe(args.input)
    x, y, w, h = (float(v) for v in args.box.split(","))
    if min(w, h) <= 0 or args.end - args.start < 2 * args.ease:
        sys.exit("The box needs a positive size, and the window must last at least twice --ease.")
    zoom = min(info["w"] / w, info["h"] / h, 10)
    t = f"(on/{info['fps']})"
    level = f"min(clip(({t}-{args.start})/{args.ease},0,1),clip(({args.end}-{t})/{args.ease},0,1))"
    smooth = f"({level}*{level}*(3-2*{level}))"
    cx, cy = (x + w / 2) / info["w"], (y + h / 2) / info["h"]
    simple(args, zoom_chain(info, f"1+{zoom - 1:.4f}*{smooth}", f"{cx:.4f}", f"{cy:.4f}"))


# --- Time ------------------------------------------------------------------

def fx_freeze(args) -> None:
    info = probe(args.input)
    args.at = min(args.at, info["duration"] - 1.5 / info["fps"])
    if args.at <= 0:
        sys.exit("--at must be inside the clip.")
    fps, frames = info["fps"], max(2, round(args.hold * info["fps"]))
    hold, tail = frames / fps, info["duration"] - args.at
    with tempfile.TemporaryDirectory() as tmp:
        label = ""
        if args.text:
            label = (f",drawtext={stage_text(tmp, args.text, args.font)}:fontsize={text_size(args.text, info['w'], info['h'] / 14)}:fontcolor=white:"
                     f"box=1:boxcolor=black@0.65:boxborderw=24:x=(w-text_w)/2:y=h*{args.text_y}:"
                     f"alpha='min(t/0.15,1)'")
        ffmpeg("-ss", args.at, "-i", full(args.input), "-vf", colour(info), "-frames:v", 1, "-update", 1, f"{tmp}/still.png")
        big = f"{info['w'] * 2}:{info['h'] * 2}"
        graph = [
            fit(info, "[0:v]", "[v0]", f",trim=0:{args.at},setpts=PTS-STARTPTS"),
            f"[1:v]scale={big},zoompan=z='1+{args.zoom}*(1-pow(1-on/{frames},3))':x='iw/2-iw/zoom/2':"
            f"y='ih/2-ih/zoom/2':d={frames}:s={info['w']}x{info['h']}:fps={fps},setsar=1,{TO_YUV}{label}[v1]",
            fit(info, "[0:v]", "[v2]", f",trim=start={args.at},setpts=PTS-STARTPTS"),
            sound(0, info, args.at, "[a0]"),
            f"anullsrc=r=48000:cl=stereo,atrim=0:{hold}[a1]",
            sound(0, info, tail, "[a2]", args.at),
            "[v0][a0][v1][a1][v2][a2]concat=n=3:v=1:a=1[v][a]",
        ]
        ffmpeg("-i", full(args.input), "-i", "still.png", "-filter_complex", ";".join(graph),
               "-map", "[v]", "-map", "[a]", *ENCODE, full(args.output), cwd=tmp)


def fx_ramp(args) -> None:
    info = probe(args.input)
    start, end = args.start, min(args.end, info["duration"])
    if not 0 <= start < end:
        sys.exit("--start must come before --end, inside the clip.")
    steps, ease = 6, min(args.ease, (end - start) / 3)
    points = [(0.0, start, 1.0)]
    for i in range(steps):
        points.append((start + ease * i / steps, start + ease * (i + 1) / steps,
                       args.speed ** ((i + 0.5) / steps)))
    points.append((start + ease, end - ease, args.speed))
    for i in range(steps):
        points.append((end - ease + ease * i / steps, end - ease + ease * (i + 1) / steps,
                       args.speed ** (1 - (i + 0.5) / steps)))
    points.append((end, info["duration"], 1.0))
    points = [p for p in points if p[1] - p[0] > 0.5 / info["fps"]]
    with tempfile.TemporaryDirectory() as tmp:
        # One timestamp expression for the picture: splitting it into branches would buffer whole clips in memory.
        expression, clock = "", 0.0
        for n, (a, b, speed) in enumerate(points):
            last = n == len(points) - 1
            expression += (f"{'+' if n else ''}gte(T,{a:.5f})*lt(T,{b + 9 * last:.5f})"
                           f"*({clock:.6f}+(T-{a:.5f})/{speed:.6f})")
            length = (b - a) / speed
            clock += length
            if info["audio"]:  # Rendered piece by piece: chaining many atempo branches breaks timestamps.
                ffmpeg("-i", args.input, "-vn", "-af", f"atrim={a:.4f}:{b:.4f},asetpts=PTS-STARTPTS,{atempo(speed)},"
                       f"{stereo(info)},apad,atrim=0:{length:.4f}", "-ar", 48000, "-ac", 2, f"{tmp}/{n:02d}.wav")
        inputs, maps = ["-i", args.input], ["-map", "[v]"]
        if info["audio"]:
            Path(tmp, "list.txt").write_text("".join(f"file '{n:02d}.wav'\n" for n in range(len(points))))
            inputs += ["-f", "concat", "-i", f"{tmp}/list.txt"]
            maps += ["-map", "1:a"]
        ffmpeg(*inputs, "-filter_complex", f"[0:v]{colour(info)},setpts=PTS-STARTPTS,setpts='({expression})/TB',fps={info['fps']}[v]",
               *maps, "-t", f"{clock:.4f}", *ENCODE, args.output)


# --- Joins -----------------------------------------------------------------

def fx_matchcut(args) -> None:
    a, b = probe(args.a), probe(args.b)
    boxes = []
    for value in (args.box_a, args.box_b):
        parts = [float(x) for x in value.split(",")]
        if len(parts) != 4 or parts[2] <= 0 or parts[3] <= 0:
            sys.exit("Boxes are x,y,width,height in pixels.")
        boxes.append(parts)
    # Clip B is first fitted to clip A's frame, so its box follows the same transform.
    cover = max(a["w"] / b["w"], a["h"] / b["h"])
    dx, dy = (b["w"] * cover - a["w"]) / 2, (b["h"] * cover - a["h"]) / 2
    x, y, w, h = boxes[1]
    scale, cx, cy = match_transform(boxes[0], [x * cover - dx, y * cover - dy, w * cover, h * cover], a["w"], a["h"])
    zoom = f",scale=ceil(iw*{scale}/2)*2:ceil(ih*{scale}/2)*2,crop={a['w']}:{a['h']}:{cx}:{cy}"
    graph = [fit(a, "[0:v]", "[va]"), fit(a, "[1:v]", "[vb]", zoom, b),
             sound(0, a, a["duration"], "[aa]"), sound(1, b, b["duration"], "[ab]"),
             "[va][aa][vb][ab]concat=n=2:v=1:a=1[v][a]"]
    ffmpeg("-i", args.a, "-i", args.b, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]", *ENCODE,
           args.output)
    print(f"Clip B scaled by {scale}, offset {cx},{cy}")


def fx_datamosh(args) -> None:
    a, b = probe(args.a), probe(args.b)
    fps = a["fps"]
    frames_a = round(min(args.cut_a or a["duration"], a["duration"]) * fps)
    frames_b = round((b["duration"] - args.start_b) * fps)
    if frames_a < 2 or frames_b < 6:
        sys.exit("--cut-a and --start-b must leave some of each clip.")
    melt = min(frames_b - 1, round(args.recover * fps)) if args.recover else frames_b - 1
    cut = frames_a / fps
    bring_b = f",trim=start={args.start_b},setpts=PTS-STARTPTS"
    with tempfile.TemporaryDirectory() as tmp:
        # Only the melt goes through the coarse codec: the last picture of A, then B's motion. Low quality and few
        # intra blocks let motion carry the picture, which is the whole effect.
        graph = [fit(a, "[0:v]", "[va]", f",tpad=stop_mode=clone:stop_duration=1,trim=start_frame={frames_a - 1}:"
                                         f"end_frame={frames_a},setpts=PTS-STARTPTS"),
                 fit(a, "[1:v]", "[vb]", f"{bring_b},trim=end_frame={melt + 1}", b), "[va][vb]concat=n=2:v=1:a=0[v]"]
        ffmpeg("-i", args.a, "-i", args.b, "-filter_complex", ";".join(graph), "-map", "[v]", "-c:v", "mpeg4",
               "-q:v", args.strength, "-i_qfactor", f"{2 / args.strength:.3f}", "-intra_penalty", args.strength * 400,
               "-g", 9999, "-bf", 0, "-sc_threshold", 1000000000, "-force_key_frames", f"{1 / fps:.5f}", f"{tmp}/a.avi")
        # Removing the keyframe at the join makes clip B's motion drag clip A's pixels.
        drop = f"key*between(pts*tb,{0.5 / fps:.5f},{1.5 / fps:.5f})"
        ffmpeg("-i", f"{tmp}/a.avi", "-c", "copy", "-bsf:v", f"noise=drop='{drop}'", f"{tmp}/b.avi")
        final = [fit(a, "[1:v]", "[v0]", f",tpad=stop_mode=clone:stop_duration=1,trim=end_frame={frames_a}"),
                 f"[0:v]setpts=N/{fps}/TB,trim=start_frame=1,setpts=PTS-STARTPTS,setsar=1,format=yuv420p,{TAG}[v1]"]
        parts = 2
        if frames_b - 1 - melt > 1:
            parts = 3
            final.append(fit(a, "[2:v]", "[v2]", f"{bring_b},trim=start_frame={melt + 1},setpts=PTS-STARTPTS", b))
        final += ["".join(f"[v{n}]" for n in range(parts)) + f"concat=n={parts}:v=1:a=0[v]",
                  sound(1, a, cut, "[aa]"), sound(2, b, (frames_b - 1) / fps, "[ab]", args.start_b + 1 / fps),
                  "[aa][ab]concat=n=2:v=0:a=1[a]"]
        ffmpeg("-i", f"{tmp}/b.avi", "-i", args.a, "-i", args.b, "-filter_complex", ";".join(final),
               "-map", "[v]", "-map", "[a]", "-r", fps, *ENCODE, args.output)


# --- Composites ------------------------------------------------------------

def fx_textbehind(args) -> None:
    info = probe(args.input)
    matte = full(args.matte)
    if not matte.exists():
        sys.exit(f"Matte not found: {matte}. See references/techniques.md to make one.")
    size = f"{info['w']}:{info['h']}"
    with tempfile.TemporaryDirectory() as tmp:
        text = stage_text(tmp, args.text, args.font)
        loop = ["-loop", 1] if matte.suffix.lower() in (".png", ".jpg", ".jpeg") else []
        graph = [
            f"[0:v]{colour(info)},scale={size},setsar=1,fps={info['fps']},format=gbrp,split[base][front]",
            f"[base]drawtext={text}:fontsize={text_size(args.text, info['w'], info['h'] * args.size)}:fontcolor={args.color}:"
            f"x=(w-text_w)/2:y=h*{args.y}-text_h/2:alpha='min(t/0.4,1)'[back]",
            f"[1:v]scale={size},setsar=1,fps={info['fps']},format=gray,gblur=sigma=1.2,format=gbrp[mask]",
            "[back][front][mask]maskedmerge," + TO_YUV + "[v]",
        ]
        ffmpeg("-i", full(args.input), *loop, "-i", matte, "-filter_complex", ";".join(graph), "-map", "[v]",
               "-map", "0:a?", "-t", info["duration"], *ENCODE, full(args.output), cwd=tmp)


def strip_mask(width: int, edge: float, feather: int) -> bytes:
    """One grey row: black left of the edge, white right of it, with a soft ramp."""
    return bytes(max(0, min(255, round(255 * ((x - edge) / feather + 0.5)))) for x in range(width))


def fx_clones(args) -> None:
    if len(args.takes) < 2:
        sys.exit("Give at least two takes.")
    infos = [probe(t) for t in args.takes]
    base, count = infos[0], len(args.takes)
    edges = [float(e) for e in args.edges.split(",")] if args.edges else [i / count for i in range(1, count)]
    if len(edges) != count - 1 or edges != sorted(edges) or not all(0 < e < 1 for e in edges):
        sys.exit(f"--edges needs {count - 1} increasing values between 0 and 1.")
    length = min(i["duration"] for i in infos)
    with tempfile.TemporaryDirectory() as tmp:
        inputs, graph = [], []
        for n, take in enumerate(args.takes):
            inputs += ["-i", full(take)]
            graph.append(fit(base, f"[{n}:v]", f"[t{n}]", ",format=gbrp", infos[n]))
        last = "[t0]"
        for n, edge in enumerate(edges, 1):
            row = strip_mask(base["w"], edge * base["w"], max(1, args.feather))
            Path(tmp, f"m{n}.pgm").write_bytes(f"P5 {base['w']} {base['h']} 255\n".encode() + row * base["h"])
            inputs += ["-loop", 1, "-framerate", base["fps"], "-i", f"m{n}.pgm"]
            graph.append(f"[{count + n - 1}:v]format=gbrp[m{n}]")
            graph.append(f"{last}[t{n}][m{n}]maskedmerge[c{n}]")
            last = f"[c{n}]"
        graph.append(f"{last}{TO_YUV}[v]")
        voices = [n for n, i in enumerate(infos) if i["audio"]]
        maps = ["-map", "[v]"]
        if voices:
            graph.append("".join(f"[{n}:a]" for n in voices) + f"amix=inputs={len(voices)}:normalize=0[a]")
            maps += ["-map", "[a]"]
        ffmpeg(*inputs, "-filter_complex", ";".join(graph), *maps, "-t", length, *ENCODE, full(args.output), cwd=tmp)


def round_mask(size: int) -> bytes:
    """Antialiased disc as a grey image."""
    r, c = size / 2 - 1, (size - 1) / 2
    return bytes(max(0, min(255, round(255 * (r - ((x - c) ** 2 + (y - c) ** 2) ** 0.5 + 0.5))))
                 for y in range(size) for x in range(size))


def fx_pip(args) -> None:
    screen, cam = probe(args.screen), probe(args.camera)
    size = round(min(screen["w"], screen["h"]) * args.size / 2) * 2
    margin = round(min(screen["w"], screen["h"]) * 0.04)
    x = margin if "left" in args.corner else screen["w"] - size - margin
    y = margin if "top" in args.corner else screen["h"] - size - margin
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "disc.pgm").write_bytes(f"P5 {size} {size} 255\n".encode() + round_mask(size))
        graph = [
            f"[1:v]{colour(cam)},crop='min(iw,ih)':'min(iw,ih)':'(iw-ow)*{args.focus_x}':'(ih-oh)*{args.focus_y}',"
            f"scale={size}:{size},setsar=1,fps={screen['fps']},format=yuva420p[c]",
            f"[2:v]format=gray[m];[c][m]alphamerge[cam]",
            f"[0:v]{colour(screen)},scale={screen['w']}:{screen['h']},setsar=1[s];[s][cam]overlay={x}:{y},format=yuv420p[v]",
        ]
        ffmpeg("-i", full(args.screen), "-i", full(args.camera), "-loop", 1, "-framerate", screen["fps"],
               "-i", "disc.pgm", "-filter_complex", ";".join(graph), "-map", "[v]",
               "-map", "1:a?" if cam["audio"] else "0:a?", "-t", min(screen["duration"], cam["duration"]),
               *ENCODE, full(args.output), cwd=tmp)


def fx_split(args) -> None:
    count = len(args.clips)
    if not 2 <= count <= 4:
        sys.exit("Split screen takes two to four clips.")
    width, height = (int(x) for x in args.size.split("x"))
    infos = [probe(c) for c in args.clips]
    cols, rows = (2, 2) if count == 4 else ((count, 1) if width > height else (1, count))
    gap = args.gap // 2 * 2
    cw, ch = (width - gap * (cols - 1)) // cols // 2 * 2, (height - gap * (rows - 1)) // rows // 2 * 2
    graph = [f"[{n}:v]{colour(infos[n])},scale={cw}:{ch}:force_original_aspect_ratio=increase,crop={cw}:{ch},setsar=1,fps=30[c{n}]"
             for n in range(count)]
    length, last = min(i["duration"] for i in infos), "[bg]"
    graph.append(f"color=c={args.color}:s={width}x{height}:r=30,{TO_YUV}[bg]")
    for n in range(count):
        x, y = (n % cols) * (cw + gap), (n // cols) * (ch + gap)
        graph.append(f"{last}[c{n}]overlay={x}:{y}[o{n}]")
        last = f"[o{n}]"
    graph.append(f"{last}format=yuv420p[v]")
    inputs = [x for c in args.clips for x in ("-i", c)]
    ffmpeg(*inputs, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", f"{args.audio_from - 1}:a?",
           "-t", length, *ENCODE, args.output)


def fx_zoom(args) -> None:
    if len(args.images) < 2:
        sys.exit("Give at least two images.")
    width, height = (int(x) for x in args.size.split("x"))
    fps, frames = 30, round(args.each * 30)
    graph, last, step = [], "[z0]", args.each - args.fade
    if step <= 0:
        sys.exit("--each must be longer than --fade.")
    for n in range(len(args.images)):
        graph.append(f"[{n}:v]format=gbrp,scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,"
                     f"crop={width * 2}:{height * 2},zoompan=z='pow({args.zoom},on/{frames})':x='iw/2-iw/zoom/2':"
                     f"y='ih/2-ih/zoom/2':d={frames}:s={width}x{height}:fps={fps},setsar=1,{TO_YUV},"
                     f"settb=AVTB[z{n}]")
    for n in range(1, len(args.images)):
        graph.append(f"{last}[z{n}]xfade=transition=zoomin:duration={args.fade}:offset={step * n}[x{n}]")
        last = f"[x{n}]"
    inputs = [x for i in args.images for x in ("-i", i)]
    ffmpeg(*inputs, "-filter_complex", ";".join(graph), "-map", last, *ENCODE, args.output)


# --- Camera ----------------------------------------------------------------

def fx_stabilize(args) -> None:
    source = full(args.input)
    with tempfile.TemporaryDirectory() as tmp:
        ffmpeg("-i", source, "-vf", "vidstabdetect=shakiness=6:accuracy=15:result=t.trf", "-f", "null", "-", cwd=tmp)
        ffmpeg("-i", source, "-vf", f"vidstabtransform=input=t.trf:smoothing={args.smoothing}:optzoom=1,unsharp=5:5:0.5",
               *ENCODE, full(args.output), cwd=tmp)


def track_commands(track: list, width: int, height: int, zoom: float) -> list:
    """Crop positions that keep the tracked point centred without leaving the frame."""
    cw, ch = round(width / zoom / 2) * 2, round(height / zoom / 2) * 2
    return [(p["t"], round(min(max(p["x"] - cw / 2, 0), width - cw)), round(min(max(p["y"] - ch / 2, 0), height - ch)))
            for p in track]


def fx_lock(args) -> None:
    info = probe(args.input)
    track = sorted(json.loads(Path(args.track).read_text()), key=lambda p: p["t"])
    if not track:
        sys.exit("The track is empty.")
    if args.zoom <= 1:
        sys.exit("--zoom must be above 1 so the crop has room to move.")
    cw, ch = round(info["w"] / args.zoom / 2) * 2, round(info["h"] / args.zoom / 2) * 2
    moves = track_commands(track, info["w"], info["h"], args.zoom)
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "moves.txt").write_text("".join(f"{t:.4f} crop x {x}, crop y {y};\n" for t, x, y in moves))
        ffmpeg("-i", full(args.input), "-vf",
               f"sendcmd=f=moves.txt,crop={cw}:{ch}:{moves[0][1]}:{moves[0][2]},scale={info['w']}:{info['h']},setsar=1",
               *ENCODE, full(args.output), cwd=tmp)


def guard(output: str, sources: list) -> None:
    """Refuse missing or overwritten sources, and create the output folder."""
    for value in sources:
        for item in [value] if isinstance(value, str) else value or []:
            if not Path(item).exists():
                sys.exit(f"File not found: {item}")
            if full(item) == full(output):
                sys.exit("Refusing to overwrite a source file.")
    full(output).parent.mkdir(parents=True, exist_ok=True)


def cmd_doctor(_args) -> None:
    ok = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
    print("ok      ffmpeg" if ok else "MISSING ffmpeg or ffprobe")
    if ok:
        listing = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
        for name in NEEDED_FILTERS:
            found = re.search(rf"^\s*\S+\s+{name}\s", listing, re.MULTILINE)
            ok &= bool(found)
            print(f"{'ok     ' if found else 'MISSING'} filter {name}")
    print(f"{'ok     ' if shutil.which('rembg') else 'none   '} rembg (only for text-behind mattes)")
    sys.exit(0 if ok else 1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, func, help_text: str, *positional):
        p = sub.add_parser(name, help=help_text, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
        for item in positional:
            p.add_argument(item) if isinstance(item, str) else p.add_argument(item[0], nargs="+")
        p.add_argument("-o", "--output", required=True)
        p.set_defaults(func=func)
        return p

    sub.add_parser("doctor", help="check the local tools").set_defaults(func=cmd_doctor)

    p = add("glitch", fx_glitch, "RGB split, noise and colour jumps", "input")
    p.add_argument("--at", action="append", default=[], help="start-end window, repeatable")
    p.add_argument("--strength", type=int, default=18)
    add("vhs", fx_vhs, "worn tape look", "input")
    p = add("echo", fx_echo, "motion blur from blended frames", "input")
    p.add_argument("--frames", type=int, default=8)
    p.add_argument("--at", action="append", default=[])
    p = add("trails", fx_trails, "light trails behind bright subjects", "input")
    p.add_argument("--decay", type=float, default=0.95)
    p.add_argument("--at", action="append", default=[])

    add("film", fx_film, "warm grain, gate weave and flicker", "input")
    p = add("duotone", fx_duotone, "two-colour grade", "input")
    p.add_argument("--dark", default="1B1464")
    p.add_argument("--light", default="FFD400")
    add("mirror", fx_mirror, "left half reflected on the right", "input")
    p = add("stopmotion", fx_stopmotion, "stepped, low frame rate motion", "input")
    p.add_argument("--rate", type=int, default=10)

    p = add("bloom", fx_bloom, "burst of light on chosen moments", "input")
    p.add_argument("--at", required=True, help="times in seconds, such as 0.5,2.1")
    p.add_argument("--length", type=float, default=0.05)
    p = add("ghost", fx_ghost, "multiple exposure of the same shot", "input")
    p.add_argument("--copies", type=int, default=3)
    p.add_argument("--gap", type=float, default=0.3, help="seconds between the copies")
    p.add_argument("--at", action="append", default=[], help="start-end window, repeatable")
    p = add("thirds", fx_thirds, "camera grid lines over the picture", "input")
    p.add_argument("--opacity", type=float, default=0.5)
    p.add_argument("--at", action="append", default=[], help="start-end window, repeatable")
    p = add("grade", fx_grade, "colour look", "input")
    p.add_argument("--look", choices=GRADES, default="warm-film")
    p.add_argument("--amount", type=float, default=1, help="0 to 1")
    p = add("glow", fx_glow, "the subject flashes into a glowing silhouette", "input")
    p.add_argument("--matte", required=True, help="white subject on black, video or still")
    p.add_argument("--at", required=True, help="times in seconds, such as 0.3,1.1")
    p.add_argument("--length", type=float, default=0.12)
    p = add("pop", fx_pop, "drop cut-out objects into the shot", "input")
    p.add_argument("--cutout", required=True, help="PNG with a transparent background")
    p.add_argument("--place", action="append", required=True, help="x,y,height@time, each position from 0 to 1; repeatable")
    p.add_argument("--flash", type=float, default=0.07)
    p.add_argument("--until", type=float, help="time at which the objects leave")

    p = add("punch", fx_punch, "zoom hits on beats or key words", "input")
    p.add_argument("--beats", required=True, help="times in seconds, such as 0.5,1.2")
    p.add_argument("--amount", type=float, default=0.18)
    p.add_argument("--release", type=float, default=6)
    p.add_argument("--x", type=float, default=0.5)
    p.add_argument("--y", type=float, default=0.4)
    p = add("shake", fx_shake, "impact shake", "input")
    p.add_argument("--at", action="append", default=[])
    p.add_argument("--strength", type=float, default=0.03)
    p = add("focus", fx_focus, "smooth zoom into a screen area, then back", "input")
    p.add_argument("--box", required=True, help="x,y,w,h in pixels")
    p.add_argument("--start", type=float, required=True)
    p.add_argument("--end", type=float, required=True)
    p.add_argument("--ease", type=float, default=0.6)

    p = add("freeze", fx_freeze, "freeze frame with a push-in and a label", "input")
    p.add_argument("--at", type=float, required=True)
    p.add_argument("--hold", type=float, default=1.5)
    p.add_argument("--zoom", type=float, default=0.08)
    p.add_argument("--text")
    p.add_argument("--text-y", type=float, default=0.72)
    p.add_argument("--font")
    p = add("ramp", fx_ramp, "eased speed change between two times", "input")
    p.add_argument("--start", type=float, required=True)
    p.add_argument("--end", type=float, required=True)
    p.add_argument("--speed", type=float, default=4)
    p.add_argument("--ease", type=float, default=0.5)

    p = add("matchcut", fx_matchcut, "cut with both subjects aligned", "a", "b")
    p.add_argument("--box-a", required=True, help="x,y,w,h of the subject in the last frame of A")
    p.add_argument("--box-b", required=True, help="x,y,w,h of the subject in the first frame of B")
    p = add("datamosh", fx_datamosh, "motion of B drags the pixels of A", "a", "b")
    p.add_argument("--recover", type=float, help="seconds until the picture snaps back to a clean B")
    p.add_argument("--cut-a", type=float, help="leave A at this time, such as when its subject is where B's will pass")
    p.add_argument("--start-b", type=float, default=0, help="enter B at this time, where its motion is strong")
    p.add_argument("--strength", type=int, choices=range(2, 32), metavar="2-31", default=8, help="higher smears more")

    p = add("text-behind", fx_textbehind, "text between the subject and the background", "input")
    p.add_argument("--matte", required=True, help="white subject on black, video or still")
    p.add_argument("--text", required=True)
    p.add_argument("--size", type=float, default=0.25)
    p.add_argument("--y", type=float, default=0.35)
    p.add_argument("--color", default="white")
    p.add_argument("--font")
    p = add("clones", fx_clones, "one person several times, from tripod takes", ("takes",))
    p.add_argument("--edges", help="split positions, such as 0.4,0.7")
    p.add_argument("--feather", type=int, default=60)
    p = add("split", fx_split, "split screen, two to four clips", ("clips",))
    p.add_argument("--size", default="1920x1080")
    p.add_argument("--gap", type=int, default=8)
    p.add_argument("--color", default="black")
    p.add_argument("--audio-from", type=int, default=1)
    p = add("pip", fx_pip, "round face camera over a screen recording", "screen", "camera")
    p.add_argument("--size", type=float, default=0.3)
    p.add_argument("--corner", choices=("bottom-right", "bottom-left", "top-right", "top-left"), default="bottom-right")
    p.add_argument("--focus-x", type=float, default=0.5)
    p.add_argument("--focus-y", type=float, default=0.3)
    p = add("zoom", fx_zoom, "continuous zoom through still images", ("images",))
    p.add_argument("--size", default="1920x1080")
    p.add_argument("--each", type=float, default=1.5)
    p.add_argument("--fade", type=float, default=0.35)
    p.add_argument("--zoom", type=float, default=1.8)

    p = add("stabilize", fx_stabilize, "smooth handheld shake", "input")
    p.add_argument("--smoothing", type=int, default=30)
    p = add("lock", fx_lock, "keep a tracked subject centred", "input")
    p.add_argument("--track", required=True, help='JSON list of {"t","x","y"} in seconds and pixels')
    p.add_argument("--zoom", type=float, default=1.5)

    args = parser.parse_args()
    if args.command == "doctor":
        return cmd_doctor(args)
    clips = {k: v for k in ("input", "a", "b", "screen", "camera", "takes", "clips") if (v := getattr(args, k, None))}
    guard(args.output, [*clips.values(), getattr(args, "images", None), getattr(args, "matte", None), getattr(args, "cutout", None)])
    with tempfile.TemporaryDirectory() as tmp:
        for key, value in clips.items():
            ready = [prepare(item, tmp, f"{key}{n}") for n, item in enumerate([value] if isinstance(value, str) else value)]
            setattr(args, key, ready[0] if isinstance(value, str) else ready)
        args.func(args)
    print(args.output)


if __name__ == "__main__":
    main()
