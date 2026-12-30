#!/usr/bin/env python3
"""Compose videos on a page: title card, before and after, screen demo over a face, tile wall. Standard library only."""

from __future__ import annotations

import argparse
import random
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True  # Keeps the skill folder clean.
from effects import ENCODE, TAG, TO_YUV, colour, ffmpeg, fit, full, guard, prepare, probe, stage_text, text_size
from titles import VOICES, Page, ass_colour, highlighted, safe, timed, voices

PAPERS = {  # Drawn once as a still. Text and accent colours follow the paper.
    "paper": ("color=0xECECEC:s={w}x{h},format=gray,geq=lum='236-175*clip((hypot((X-W/2)/W*1.5,(Y-H/2)/H*1.12)-0.62)*1.9,0,1)"
              "*(0.5+0.5*sin(X*{k})*sin(Y*{k}))-60*clip((hypot((X-W/2)/W*1.5,(Y-H/2)/H*1.12)-0.72)*1.6,0,1)',format=rgb24", "101010"),
    "blueprint": ("color=0x14296B:s={w}x{h},drawgrid=w={g}:h={g}:t=1:c=white@0.13,drawgrid=w={g5}:h={g5}:t=2:c=white@0.25,format=rgb24", "FFFFFF"),
    "dark": ("color=0x0E0F14:s={w}x{h},drawgrid=w={g}:h={g}:t=1:c=white@0.05,vignette=PI/4,format=rgb24", "FFFFFF"),
}


def rounded(width: int, height: int, radius: int) -> bytes:
    """Grey mask of a rectangle with soft round corners, as a PGM file."""
    solid, rows = b"\xff" * width, []
    for y in range(height):
        dy = max(radius - y - 0.5, y + 0.5 - (height - radius), 0)
        if dy == 0:
            rows.append(solid)
            continue
        edge = bytes(max(0, min(255, round(255 * (radius - ((radius - x - 0.5) ** 2 + dy ** 2) ** 0.5 + 0.5)))) for x in range(radius))
        rows.append(edge + b"\xff" * (width - 2 * radius) + edge[::-1])
    return f"P5 {width} {height} 255\n".encode() + b"".join(rows)


def pill(page: Page, start: float, end: float, x: float, y: float, h: float, on: bool) -> None:
    """A switch, drawn as two rounded shapes."""
    def capsule(w: float, r: float) -> str:
        k = r * 0.5523
        return (f"m {r:.1f} 0 l {w - r:.1f} 0 b {w - r + k:.1f} 0 {w:.1f} {r - k:.1f} {w:.1f} {r:.1f} b {w:.1f} {r + k:.1f} "
                f"{w - r + k:.1f} {2 * r:.1f} {w - r:.1f} {2 * r:.1f} l {r:.1f} {2 * r:.1f} b {r - k:.1f} {2 * r:.1f} 0 "
                f"{r + k:.1f} 0 {r:.1f} b 0 {r - k:.1f} {r - k:.1f} 0 {r:.1f} 0")
    w, r = h * 1.75, h / 2
    page.add(start, end, f"\\an7\\pos({x:.0f},{y:.0f})\\p1\\1c{ass_colour('2BC24A' if on else 'A9A9AD')}", capsule(w, r), 1)
    inner = h * 0.42
    left = x + (w - r - inner if on else r - inner)
    move = f"\\move({x + r - inner:.0f},{y + r - inner:.0f},{left:.0f},{y + r - inner:.0f},0,120)" if on else f"\\pos({left:.0f},{y + r - inner:.0f})"
    page.add(start, end, f"\\an7{move}\\p1\\1c&HFFFFFF&", capsule(2 * inner, inner), 2)


def cmd_card(args) -> None:
    """A video in a rounded card on a designed page, with a title, an optional second video, and optional switches."""
    w, h = (int(x) for x in args.size.split("x"))
    clips = [args.input] + ([args.compare] if args.compare else [])
    infos = [probe(c) for c in clips]
    length = min(i["duration"] for i in infos)
    source, ink = PAPERS[args.style]
    ink = args.color or ink
    page = Page(w, h, voices(args), args.fonts_dir)
    unit = min(w, h)
    y = h * 0.12
    if args.title:
        y = highlighted(page, args.title.split("|"), w / 2, y, unit * 0.13, w * 0.88, (ass_colour(ink), ass_colour(args.accent)), 0, length)
    y += unit * 0.05
    labels = args.labels.split(",") if args.labels else [""] * len(clips)
    if len(labels) != len(clips):
        sys.exit("Give one label per video.")
    # Share the free height between the cards, then keep each video's own shape.
    steps = [timed(s) for s in args.step]
    footer = (len(steps) + 1) // 2 * unit * 0.085 + unit * 0.06 if steps else unit * 0.08
    label_room = unit * 0.06 if args.labels else 0
    room = (h * 0.94 - footer - y) / len(clips) - label_room - unit * 0.03
    cards = []
    for label, info in zip(labels, infos):
        cw = min(w * 0.88, room * info["w"] / info["h"])
        cw, ch = int(cw) // 2 * 2, int(cw * info["h"] / info["w"]) // 2 * 2
        if label:
            page.add(0, length, f"\\an8\\pos({w / 2:.0f},{y:.0f})\\fs{unit * 0.045:.0f}{page.style('mono')}\\1c{ass_colour(ink)}", safe(label))
            y += label_room
        cards.append((cw, ch, (w - cw) // 2, round(y)))
        y += ch + unit * 0.03
    y += unit * 0.03
    for n, (label, time) in enumerate(steps):
        row, right = n // 2, n % 2
        side, size = unit * 0.1, unit * 0.055
        top = y + row * unit * 0.085
        switch = w / 2 + (unit * 0.012 if right else -unit * 0.012 - size * 1.75)
        page.add(0, length, f"\\an{9 if right else 7}\\pos({w - side if right else side:.0f},{top:.0f})\\fs{size * 1.2:.0f}\\fsp-1"
                            f"{page.style('bold')}\\1c{ass_colour(ink)}", safe(label))
        if time > 0:
            pill(page, 0, time, switch, top, size, False)
        if time < length:
            pill(page, time, length, switch, top, size, True)
    with tempfile.TemporaryDirectory() as tmp:
        grid = unit // 27
        ffmpeg("-f", "lavfi", "-i", source.format(w=w, h=h, k=f"{6.2832 / (unit / 150):.4f}", g=grid, g5=grid * 5), "-frames:v", 1, "-update", 1, f"{tmp}/paper.png")
        inputs, graph, last = ["-loop", 1, "-framerate", 30, "-i", "paper.png"], ["[0:v]" + TO_YUV + "[p0]"], "[p0]"
        for n, (clip, info, (cw, ch, cx, cy)) in enumerate(zip(clips, infos, cards)):
            Path(tmp, f"m{n}.pgm").write_bytes(rounded(cw, ch, round(unit * 0.025)))
            inputs += ["-i", full(clip), "-loop", 1, "-framerate", 30, "-i", f"m{n}.pgm"]
            v, m = 1 + 2 * n, 2 + 2 * n
            graph += [f"[{v}:v]{colour(info)},scale={cw}:{ch},setsar=1,fps=30,format=yuva420p[c{n}]",
                      f"[{m}:v]format=gray,split[a{n}][s{n}]", f"[c{n}][a{n}]alphamerge[k{n}]",
                      # The same mask, blurred on a larger black plate, makes the shadow.
                      f"[s{n}]pad=iw+80:ih+80:40:40,gblur=sigma=13,lutyuv=y='max(val-18,0)*0.38'[h{n}]",
                      f"color=black:s={cw + 80}x{ch + 80}:r=30,format=yuva420p[b{n}]", f"[b{n}][h{n}]alphamerge[d{n}]",
                      f"{last}[d{n}]overlay={cx - 40}:{cy - 30}[q{n}]", f"[q{n}][k{n}]overlay={cx}:{cy}[r{n}]"]
            last = f"[r{n}]"
        graph.append(f"{last}{page.filter(tmp)},format=yuv420p,{TAG}[v]")
        ffmpeg(*inputs, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "1:a?", "-t", length, *ENCODE, full(args.output), cwd=tmp)


def cmd_screen(args) -> None:
    """While the person talks, fade the picture under a dotted veil and bring a screen recording to the front."""
    info, screen = probe(args.input), probe(args.screen)
    start, end = args.start, min(args.end or info["duration"], args.start + screen["duration"], info["duration"])
    if end - start < 0.6:
        sys.exit("The screen must stay at least 0.6 s inside the clip.")
    w, h, fps = info["w"], info["h"], info["fps"]
    vertical, hold = h > w, end - start
    cw = int(min(w * (0.94 if vertical else 0.7), h * 0.62 * screen["w"] / screen["h"])) // 2 * 2
    ch = int(cw * screen["h"] / screen["w"]) // 2 * 2
    x, y = (w - cw) // 2, round(h * args.y - ch / 2)
    dot = max(4, round(min(w, h) / 180))
    fades = f"fade=t=in:st=0:d=0.2:alpha=1,fade=t=out:st={hold - 0.2:.3f}:d=0.2:alpha=1,setpts=PTS+{start}/TB"
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "m.pgm").write_bytes(rounded(cw, ch, round(min(w, h) * 0.02)))
        # A small repeated cell: open in the middle, veiled around.
        cell = [[90 if (cx - dot / 2 + .5) ** 2 + (cy - dot / 2 + .5) ** 2 < (dot * .36) ** 2 else 200 for cx in range(dot)] for cy in range(dot)]
        rows = [bytes(row[px % dot] for px in range(w)) for row in cell]
        Path(tmp, "veil.pgm").write_bytes(f"P5 {w} {h} 255\n".encode() + b"".join(rows[py % dot] for py in range(h)))
        on = f"enable='between(t,{start},{end})'"
        graph = [
            f"[0:v]{colour(info)},scale={w}:{h},setsar=1,fps={fps}[base]",
            # A second reading of the file: splitting one stream would hold every frame before the start in memory.
            f"[4:v]{colour(info)},scale={w}:{h},setsar=1,fps={fps},trim=0:{hold},setpts=PTS-STARTPTS,eq=saturation=0.45:contrast=0.55:brightness={0.12 if args.veil == 'light' else -0.25},"
            f"format=yuva420p[pale]",
            f"[2:v]format=gray[vm]", f"[pale][vm]alphamerge,{fades}[veil]", f"[base][veil]overlay={on}[s0]",
            f"[1:v]trim=0:{hold},setpts=PTS-STARTPTS,{colour(screen)},scale={cw}:{ch},setsar=1,fps={fps},format=yuva420p[c]",
            "[3:v]format=gray,split[cm][sm]", f"[c][cm]alphamerge,{fades}[card]",
            "[sm]pad=iw+80:ih+80:40:40,gblur=sigma=13,lutyuv=y='max(val-18,0)*0.55'[sh]",
            f"color=black:s={cw + 80}x{ch + 80}:r={fps},format=yuva420p[k]", f"[k][sh]alphamerge,trim=0:{hold},{fades}[shadow]",
            f"[s0][shadow]overlay={x - 40}:{y - 26}:{on}[s1]",
            f"[s1][card]overlay=x={x}:y='{y}+{h * 0.05:.0f}*pow(1-min((t-{start})/0.28,1),3)':{on}[s2]",
        ]
        last = "[s2]"
        for n, item in enumerate(args.caption):
            text, time = timed(item)
            stop = timed(args.caption[n + 1])[1] if n + 1 < len(args.caption) else end
            Path(tmp, str(n)).mkdir()
            staged = stage_text(f"{tmp}/{n}", text, args.font).replace("=text.txt", f"={n}/text.txt").replace("=font.ttf", f"={n}/font.ttf")
            graph.append(f"{last}drawtext={staged}:fontsize={text_size(text, w, h * (0.026 if vertical else 0.05))}:fontcolor=white:"
                         f"shadowx=2:shadowy=2:shadowcolor=black@0.6:x=(w-text_w)/2:y={y + ch + h * 0.018:.0f}:enable='between(t,{time},{stop})'[t{n}]")
            last = f"[t{n}]"
        graph.append(f"{last}{TO_YUV}[v]")
        ffmpeg("-i", full(args.input), "-i", full(args.screen), "-loop", 1, "-framerate", fps, "-i", "veil.pgm", "-loop", 1, "-framerate", fps,
               "-i", "m.pgm", "-ss", start, "-i", full(args.input), "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "0:a?",
               "-t", info["duration"], *ENCODE, full(args.output), cwd=tmp)


def cmd_wall(args) -> None:
    """A 3 by 3 wall over the first clip: tiles switch to the other clips one after another, each with a pale flash."""
    infos = [probe(c) for c in args.clips]
    base, others = infos[0], len(infos) - 1
    if not 1 <= others <= 8:
        sys.exit("Give the main clip, then one to eight others.")
    order = [4, 0, 8, 2, 6, 1, 7, 3, 5]
    if args.shuffle:
        random.Random(args.shuffle).shuffle(order)
    w, h, tw, th = base["w"], base["h"], base["w"] / 3, base["h"] / 3
    uses = [1 + n % others for n in range(args.tiles)]
    graph, last = [fit(base, "[0:v]", "[s0]")], "[s0]"
    for clip in range(1, others + 1):
        count = uses.count(clip)
        if count:
            graph.append(fit(base, f"[{clip}:v]", f",tpad=stop_mode=clone:stop_duration={base['duration']},trim=0:{base['duration']},setpts=PTS-STARTPTS,split={count}" + "".join(f"[c{n}]" for n, u in enumerate(uses) if u == clip),
                             "", infos[clip]))
    for n in range(args.tiles):
        col, row, time = order[n] % 3, order[n] // 3, args.start + n * args.every
        x, y, x2, y2 = (int(v) // 2 * 2 for v in (col * tw, row * th, (col + 1) * tw + 1, (row + 1) * th + 1))
        cw, ch = min(x2, w) - x, min(y2, h) - y
        graph.append(f"[c{n}]crop={cw}:{ch}:{x}:{y},setpts=PTS+{time}/TB[k{n}]")
        graph.append(f"{last}[k{n}]overlay={x}:{y}:enable='gte(t,{time})',drawbox={x}:{y}:{cw}:{ch}:0xE8EEF6:fill:enable='between(t,{time},{time + 0.07})'[o{n}]")
        last = f"[o{n}]"
    line = max(2, h // 360)
    graph.append(f"{last}" + ",".join(f"drawbox={spec}:white@0.55:fill:enable='gte(t,{args.start})'" for spec in (
        f"{tw:.0f}:0:{line}:{h}", f"{2 * tw:.0f}:0:{line}:{h}", f"0:{th:.0f}:{w}:{line}", f"0:{2 * th:.0f}:{w}:{line}")) + f",{TO_YUV}[v]")
    ffmpeg(*[x for c in args.clips for x in ("-i", c)], "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "0:a?", "-t", base["duration"],
           *ENCODE, args.output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func, help_text):
        p = sub.add_parser(name, help=help_text, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
        p.add_argument("-o", "--output", required=True)
        p.set_defaults(func=func)
        return p

    p = add("card", cmd_card, "title card around a video, or a before and after")
    p.add_argument("input")
    p.add_argument("--compare", help="second video, shown below the first")
    p.add_argument("--labels", help="one label per video, comma-separated")
    p.add_argument("--title", help="lines split by |; the last one is highlighted")
    p.add_argument("--step", action="append", default=[], help="label@time: a switch that turns on at that time; repeatable")
    p.add_argument("--style", choices=PAPERS, default="paper")
    p.add_argument("--size", default="1080x1920")
    p.add_argument("--color", help="RRGGBB of the text")
    p.add_argument("--accent", default="E23B3B")
    p.add_argument("--fonts-dir", help="folder of font files that are not installed")
    for voice in VOICES:
        p.add_argument(f"--font-{voice}", help=argparse.SUPPRESS)
    p = add("screen", cmd_screen, "screen recording in front of a veiled speaker")
    p.add_argument("input", help="the speaker")
    p.add_argument("screen", help="the screen recording")
    p.add_argument("--start", type=float, default=0.0)
    p.add_argument("--end", type=float)
    p.add_argument("--y", type=float, default=0.5, help="vertical centre of the screen, 0 to 1; 0.42 leaves room for captions")
    p.add_argument("--veil", choices=("light", "dark"), default="light")
    p.add_argument("--caption", action="append", default=[], help="text@time under the screen; repeatable")
    p.add_argument("--font", help="font file for the captions")
    p = add("wall", cmd_wall, "3 by 3 tiles that switch to other clips")
    p.add_argument("clips", nargs="+", help="main clip, then the others")
    p.add_argument("--start", type=float, default=0.3)
    p.add_argument("--every", type=float, default=0.15, help="seconds between tiles; match the beat")
    p.add_argument("--tiles", type=int, choices=range(1, 10), metavar="1-9", default=9)
    p.add_argument("--shuffle", type=int, help="any number: another order")

    args = parser.parse_args()
    names = [k for k in ("input", "compare", "screen") if getattr(args, k, None)]
    guard(args.output, [getattr(args, k) for k in names] + [getattr(args, "clips", None)])
    with tempfile.TemporaryDirectory() as tmp:
        for key in names:
            setattr(args, key, prepare(getattr(args, key), tmp, key))
        if getattr(args, "clips", None):
            args.clips = [prepare(c, tmp, f"clip{n}") for n, c in enumerate(args.clips)]
        args.func(args)
    print(args.output)


if __name__ == "__main__":
    main()
