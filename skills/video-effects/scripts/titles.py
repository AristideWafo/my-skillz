#!/usr/bin/env python3
"""Animated titles: stacked words, word swap, letter fade, wide title, highlighter bar, HUD markers. Standard library only."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True  # Keeps the skill folder clean.
from effects import ENCODE, TO_YUV, colour, ffmpeg, full, guard, prepare, probe

# Families that suit each voice, most specific first. The first one installed wins.
VOICES = {
    "bold": ("Inter ExtraBold", "Inter", "Montserrat ExtraBold", "Poppins", "Helvetica Neue", "Arial Black", "Arial", "Liberation Sans"),
    "thin": ("Inter Light", "Inter", "Montserrat Light", "Poppins Light", "Helvetica Neue Light", "Helvetica Neue", "Arial", "Liberation Sans"),
    "accent": ("Permanent Marker", "Caveat", "Pacifico", "Marker Felt", "Lobster", "Brush Script MT", "Georgia", "DejaVu Serif"),
    "serif": ("Playfair Display", "Bodoni Moda", "Didot", "Georgia", "Times New Roman", "Liberation Serif"),
    "wide": ("Archivo Black", "Syne ExtraBold", "Unbounded", "Impact", "Arial Black", "Arial", "Liberation Sans"),
    "mono": ("JetBrains Mono", "IBM Plex Mono", "Space Mono", "Menlo", "Courier New", "Liberation Mono"),
}
SCALE = {"bold": 1.0, "thin": 0.62, "accent": 1.05, "serif": 0.95, "wide": 1.0, "mono": 0.35}
ANIMATIONS = ("blur", "fade", "pop", "rise", "letters", "none")


def installed() -> set:
    try:
        out = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True).stdout
    except FileNotFoundError:
        return set()
    return {name.strip() for line in out.splitlines() for name in line.split(",")}


def voices(args) -> dict:
    """Font family for each voice. Without fontconfig, trust the first common system family."""
    known, chosen = installed(), {}
    for voice, families in VOICES.items():
        given = getattr(args, f"font_{voice}", None)
        usual = next((f for f in families if f in ("Helvetica Neue", "Georgia", "Arial Black", "Menlo", "Marker Felt", "Didot")), families[-1])
        chosen[voice] = given or next((f for f in families if f in known), usual)
    return chosen


def ass_colour(value: str) -> str:
    value = value.lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", value):
        sys.exit(f"Invalid colour {value!r}; use RRGGBB.")
    return f"&H{value[4:6]}{value[2:4]}{value[0:2]}&".upper()


def stamp(seconds: float) -> str:
    cs = max(0, round(seconds * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def safe(text: str) -> str:
    return text.replace("\\", "/").replace("{", "(").replace("}", ")")


class Page:
    """An ASS subtitle file at the size of the video, one event per element."""

    def __init__(self, width: int, height: int, fonts: dict, fonts_dir: str | None = None):
        self.w, self.h, self.fonts, self.fonts_dir, self.events = width, height, fonts, fonts_dir, []

    def style(self, voice: str) -> str:
        return f"\\fn{self.fonts[voice]}\\b{0 if voice in ('thin', 'mono', 'serif') else 1}"

    def add(self, start: float, end: float, tags: str, text: str, layer: int = 1) -> None:
        self.events.append(f"Dialogue: {layer},{stamp(start)},{stamp(end)},S,,0,0,0,,{{{tags}}}{text}")

    def text(self) -> str:
        return "\n".join([
            "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {self.w}", f"PlayResY: {self.h}", "WrapStyle: 2",
            "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
            "MarginR, MarginV, Encoding",
            "Style: S,Arial,80,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1",
            "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
            *self.events]) + "\n"

    def filter(self, folder: str) -> str:
        """Write the file and any local fonts to a folder; FFmpeg must then run inside that folder."""
        Path(folder, "page.ass").write_text(self.text(), encoding="utf-8")
        if not self.fonts_dir:
            return "subtitles=page.ass"
        target = Path(folder, "fonts")
        if not target.exists():
            target.symlink_to(full(self.fonts_dir))
        return "subtitles=page.ass:fontsdir=fonts"

    def measure(self, text: str, voice: str, size: float, spacing: float = 0) -> tuple:
        """Real width and height in pixels, by rendering the text once at a small size."""
        small = min(120.0, 3600 / max(len(text), 1))
        ratio = size / small
        trial = Page(4000, 600, self.fonts, self.fonts_dir)
        trial.add(0, 5, f"\\an5\\pos(2000,300)\\fs{small:.1f}\\fsp{spacing / ratio}{self.style(voice)}", safe(text))
        with tempfile.TemporaryDirectory() as tmp:
            out = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-f", "lavfi", "-i", "color=black:s=4000x600:d=0.1",
                                  "-vf", f"{trial.filter(tmp)},format=gray,bbox=min_val=60", "-frames:v", "1", "-f", "null", "-"],
                                 cwd=tmp, capture_output=True, text=True, errors="replace").stderr
        found = re.search(r" w:(\d+) h:(\d+)", out)
        return (int(found[1]) * ratio, int(found[2]) * ratio) if found else (len(text) * size * 0.5, size * 0.7)

    def fitted(self, text: str, voice: str, size: float, room: float) -> tuple:
        """Font size that keeps the text inside `room`, with its width and height."""
        width, height = self.measure(text, voice, size)
        ratio = min(1, room / max(width, 1))
        return size * ratio, width * ratio, height * ratio


def entrance(kind: str, x: float, y: float) -> str:
    place = f"\\pos({x:.0f},{y:.0f})"
    return {
        "blur": f"{place}\\fad(60,0)\\blur14\\fscx112\\fscy112\\t(0,170,0.5,\\blur0\\fscx100\\fscy100)",
        "fade": f"{place}\\fad(180,0)",
        "pop": f"{place}\\fscx55\\fscy55\\t(0,80,\\fscx110\\fscy110)\\t(80,150,\\fscx100\\fscy100)",
        "rise": f"\\move({x:.0f},{y + 46:.0f},{x:.0f},{y:.0f},0,190)\\fad(140,0)",
        "letters": place, "none": place,
    }[kind]


def lettered(text: str, step: int = 70, length: int = 220) -> str:
    """Each letter fades in after the previous one."""
    return "".join(f"{{\\alpha&HFF&\\t({i * step},{i * step + length},\\alpha&H00&)}}{c}" for i, c in enumerate(text))


def timed(value: str) -> tuple:
    """Split 'text@1.2' into its text and its time."""
    text, _, time = value.rpartition("@")
    try:
        return text, float(time)
    except ValueError:
        sys.exit(f"{value!r}: end each element with @ and a time in seconds, such as 'Bonjour@0.4'.")


def render(args, page: Page) -> None:
    """Burn the page in; with a matte, the subject stays in front of it."""
    info = probe(args.input)
    with tempfile.TemporaryDirectory() as tmp:
        burn = page.filter(tmp)
        if getattr(args, "matte", None):
            loop = ["-loop", 1] if Path(args.matte).suffix.lower() in (".png", ".jpg", ".jpeg") else []
            size = f"{info['w']}:{info['h']}"
            graph = (f"[0:v]{colour(info)},scale={size},setsar=1,fps={info['fps']},split[a][b];[a]{burn},format=gbrp[text];"
                     f"[b]format=gbrp[front];[1:v]scale={size},setsar=1,fps={info['fps']},format=gray,gblur=sigma=1.2,"
                     f"format=gbrp[m];[text][front][m]maskedmerge,{TO_YUV}[v]")
            ffmpeg("-i", full(args.input), *loop, "-i", full(args.matte), "-filter_complex", graph, "-map", "[v]",
                   "-map", "0:a?", "-t", info["duration"], *ENCODE, full(args.output), cwd=tmp)
        else:
            ffmpeg("-i", full(args.input), "-vf", f"{colour(info)},{burn},{TO_YUV}", "-map", "0:v:0", "-map", "0:a?",
                   *ENCODE, full(args.output), cwd=tmp)


def new_page(args) -> tuple:
    info = probe(args.input)
    page = Page(info["w"], info["h"], voices(args), args.fonts_dir)
    return page, info, min(args.end or info["duration"], info["duration"])


def cmd_stack(args) -> None:
    """Words of different weights, stacked tightly, each arriving when it is said."""
    page, info, end = new_page(args)
    base, rows = info["w"] * 0.2 * args.size if info["h"] > info["w"] else info["h"] * 0.2 * args.size, []
    for line in args.line:
        voice, _, rest = line.partition(":")
        if voice not in VOICES or not rest:
            sys.exit(f"{line!r}: start with a voice ({', '.join(VOICES)}), such as 'bold:perds@0.2'.")
        text, time = timed(rest)
        size, _, height = page.fitted(text, voice, base * SCALE[voice], info["w"] * 0.86)
        rows.append((voice, text, time, size, height))
    gap = base * 0.12
    y = info["h"] * args.y - (sum(r[4] for r in rows) + gap * (len(rows) - 1)) / 2
    for voice, text, time, size, height in rows:
        tint = ass_colour(args.accent if voice == "accent" else args.color)
        shown = lettered(safe(text)) if args.anim == "letters" and time > 0 else safe(text)
        page.add(time, end, f"\\an5{entrance(args.anim if time > 0 else 'none', info['w'] * args.x, y + height / 2)}\\fs{size:.0f}{page.style(voice)}"
                            f"\\1c{tint}\\shad{base * 0.02:.0f}\\4a&HA0&", shown, layer=2 if voice == "accent" else 1)
        y += height + gap
    render(args, page)


def cmd_swap(args) -> None:
    """One word at a time in the same place. Best behind a person, with --matte."""
    page, info, end = new_page(args)
    words = [timed(w) for w in args.word]
    for n, (text, time) in enumerate(words):
        stop = words[n + 1][1] if n + 1 < len(words) else end
        size, _, _ = page.fitted(text, args.voice, info["h"] * 0.3 * args.size, info["w"] * 0.92)
        page.add(time, stop, f"\\an5{entrance(args.anim, info['w'] * args.x, info['h'] * args.y)}\\fs{size:.0f}"
                             f"{page.style(args.voice)}\\1c{ass_colour(args.color)}", safe(text))
    render(args, page)


def cmd_letters(args) -> None:
    """Letters fade in one after another; use | to leave a gap for a subject in the middle."""
    page, info, end = new_page(args)
    parts, room = args.text.split("|"), info["w"] * (0.92 if "|" not in args.text else 0.35)
    size = min(page.fitted(p, args.voice, info["h"] * 0.34 * args.size, room)[0] for p in parts)
    step, delay = 90, 0.0
    for n, part in enumerate(parts):
        x = 0.5 if len(parts) == 1 else 0.06 + 0.88 * (n + 0.5) / len(parts)
        page.add(args.start + delay, end, f"\\an5\\pos({info['w'] * x:.0f},{info['h'] * args.y:.0f})\\fs{size:.0f}"
                                          f"{page.style(args.voice)}\\1c{ass_colour(args.color)}", lettered(safe(part), step, 260))
        delay += len(part) * step / 1000 + 0.2
    render(args, page)


def cmd_wide(args) -> None:
    """Wide capitals on one or two lines, with a small spread row of details below."""
    page, info, end = new_page(args)
    lines = args.text.split("|")
    size = min(page.fitted(line, "wide", info["w"] * 0.22 * args.size, info["w"] * 0.84)[0] for line in lines)
    measures = [page.measure(line, "wide", size) for line in lines]
    width, height = max(m[0] for m in measures), max(m[1] for m in measures)
    y = info["h"] * args.y
    for n, line in enumerate(lines):
        x, middle = info["w"] / 2, y + n * height * 1.12
        left, right = x - width / 2 - 20, x + width / 2 + 20  # The clip rectangle opens from left to right.
        top, bottom = middle - height * 0.62, middle + height * 0.62
        page.add(args.start + n * 0.1, end, f"\\an5\\pos({x:.0f},{middle:.0f})\\fs{size:.0f}{page.style('wide')}"
                 f"\\1c{ass_colour(args.color)}\\clip({left:.0f},{top:.0f},{left + 4:.0f},{bottom:.0f})"
                 f"\\t(0,260,0.6,\\clip({left:.0f},{top:.0f},{right:.0f},{bottom:.0f}))", safe(line))
    details = [d.strip() for d in args.details.split(",")] if args.details else []
    row = y + (len(lines) - 1) * height * 1.12 + height * 0.92
    for n, detail in enumerate(details):
        share = n / (len(details) - 1) if len(details) > 1 else 0.5
        anchor = 5 if len(details) == 1 or 0 < n < len(details) - 1 else (4 if n == 0 else 6)
        page.add(args.start + 0.3 + n * 0.08, end, f"\\an{anchor}\\pos({info['w'] / 2 - width / 2 + width * share:.0f},{row:.0f})"
                 f"\\fad(80,0)\\fs{info['w'] * 0.034:.0f}{page.style('mono')}\\1c{ass_colour(args.color)}", safe(detail))
    render(args, page)


def bar(page: Page, start: float, end: float, x: float, y: float, w: float, h: float, tint: str, layer: int = 0) -> None:
    """A highlighter stroke that grows from left to right."""
    page.add(start, end, f"\\an7\\pos({x:.0f},{y:.0f})\\p1\\1c{tint}\\fscx0\\t(0,260,0.5,\\fscx100)",
             f"m 0 0 l {w:.0f} 0 {w:.0f} {h:.0f} 0 {h:.0f}", layer)


def highlighted(page: Page, lines: list, x: float, y: float, size: float, room: float, colours: tuple, start: float, end: float) -> float:
    """Tight bold lines; the last one sits on a coloured bar. Return the bottom of the block."""
    size = min(page.fitted(line, "bold", size, room)[0] for line in lines)
    for n, line in enumerate(lines):
        width, height = page.measure(line, "bold", size)
        middle = y + (n + 0.5) * size * 0.95
        if n == len(lines) - 1:
            bar(page, start + 0.2, end, x - width / 2 - size * 0.12, middle + height * 0.08, width + size * 0.24, height * 0.5, colours[1])
        page.add(start, end, f"\\an5\\pos({x:.0f},{middle:.0f})\\fad(120,0)\\fsp{-size * 0.03:.1f}\\fs{size:.0f}{page.style('bold')}"
                             f"\\1c{colours[0]}", safe(line))
    return y + len(lines) * size * 0.95


def cmd_highlight(args) -> None:
    page, info, end = new_page(args)
    highlighted(page, args.text.split("|"), info["w"] * args.x, info["h"] * args.y, info["w"] * 0.13 * args.size, info["w"] * 0.86,
                (ass_colour(args.color), ass_colour(args.accent)), args.start, end)
    render(args, page)


def cmd_hud(args) -> None:
    """Small camera-style markers that stay through the whole edit and hold it together."""
    page, info, end = new_page(args)
    size, y = info["h"] * (0.045 if info["w"] > info["h"] else 0.02) * args.size, info["h"] * args.y
    blink = "".join(f"\\t({t},{t + 1},\\alpha&HFF&)\\t({t + 500},{t + 501},\\alpha&H00&)" for t in range(500, int(end * 1000), 1000))
    for text, share, anchor, extra in ((args.left, 0.12, 4, blink if args.blink else ""), (args.right, 0.88, 6, "")):
        page.add(args.start, end, f"\\an{anchor}\\pos({info['w'] * share:.0f},{y:.0f})\\fad(100,0)\\fs{size:.0f}{page.style('wide')}"
                                  f"\\1c{ass_colour(args.color)}\\shad2\\4a&H90&{extra}", safe(text))
    for x, sign in ((0.045, 1), (0.955, -1)):  # A short tick on each edge.
        length = info["w"] * 0.025 * sign
        page.add(args.start, end, f"\\an7\\pos({info['w'] * x:.0f},{y:.0f})\\p1\\1c{ass_colour(args.color)}",
                 f"m 0 -1 l {length:.0f} -1 {length:.0f} 2 0 2")
    render(args, page)


def cmd_fonts(args) -> None:
    known = installed()
    for voice, family in voices(args).items():
        others = [f for f in VOICES[voice] if f in known and f != family]
        print(f"{voice:7} {family}{'' if family in known else ' (not confirmed: fontconfig does not list it)'}"
              f"{'; also: ' + ', '.join(others) if others else ''}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func, help_text, y, color="FFFFFF", video=True):
        p = sub.add_parser(name, help=help_text, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
        if video:
            p.add_argument("input")
            p.add_argument("-o", "--output", required=True)
            p.add_argument("--end", type=float, help="seconds; the end of the clip when left out")
            p.add_argument("--y", type=float, default=y, help="vertical position, 0 to 1")
            p.add_argument("--size", type=float, default=1, help="1 is the normal size")
            p.add_argument("--color", default=color, help="RRGGBB")
            p.add_argument("--matte", help="white subject on black: the text goes behind the subject")
        for voice in VOICES:
            p.add_argument(f"--font-{voice}", metavar="NAME", help=f"font family of the {voice} voice")
        p.add_argument("--fonts-dir", help="folder of font files that are not installed")
        p.set_defaults(func=func)
        return p

    p = add("stack", cmd_stack, "stacked words of mixed weights, timed to speech", 0.55)
    p.add_argument("--line", action="append", required=True, help="voice:text@time, such as bold:perds@0.2; repeatable. A line at 0 is there from the first frame, for the cover")
    p.add_argument("--accent", default="D40000", help="RRGGBB of the accent voice")
    p.add_argument("--anim", choices=ANIMATIONS, default="blur")
    p.add_argument("--x", type=float, default=0.5)
    p = add("swap", cmd_swap, "one big word at a time, ideally behind a person", 0.45, "FF1A1A")
    p.add_argument("--word", action="append", required=True, help="text@time; repeatable")
    p.add_argument("--voice", choices=VOICES, default="wide")
    p.add_argument("--anim", choices=ANIMATIONS, default="none")
    p.add_argument("--x", type=float, default=0.5)
    p = add("letters", cmd_letters, "letters fade in one by one", 0.45, "E01010")
    p.add_argument("--text", required=True, help="use | to leave room for a central subject: 'PARIS|VLOG'")
    p.add_argument("--voice", choices=VOICES, default="serif")
    p.add_argument("--start", type=float, default=0.2)
    p = add("wide", cmd_wide, "wide capitals with a row of small details", 0.2)
    p.add_argument("--text", required=True, help="one or two lines, split by |")
    p.add_argument("--details", help="comma-separated words spread under the title")
    p.add_argument("--start", type=float, default=0.1)
    p = add("highlight", cmd_highlight, "bold title whose last line sits on a highlighter bar", 0.1)
    p.add_argument("--text", required=True, help="lines split by |")
    p.add_argument("--accent", default="E23B3B")
    p.add_argument("--start", type=float, default=0)
    p.add_argument("--x", type=float, default=0.5)
    p = add("hud", cmd_hud, "camera markers on both sides of the frame", 0.5)
    p.add_argument("--left", default="REC")
    p.add_argument("--right", default="")
    p.add_argument("--blink", action="store_true")
    p.add_argument("--start", type=float, default=0)
    add("fonts", cmd_fonts, "which font each voice will use", 0, video=False)

    args = parser.parse_args()
    if args.command == "fonts":
        return cmd_fonts(args)
    guard(args.output, [args.input, args.matte])
    with tempfile.TemporaryDirectory() as tmp:
        args.input = prepare(args.input, tmp, "input")
        args.func(args)
    print(args.output)


if __name__ == "__main__":
    main()
