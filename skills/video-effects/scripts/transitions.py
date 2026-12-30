#!/usr/bin/env python3
"""Join two clips with a transition. Only the overlap is processed, so heavy looks stay fast. Standard library only."""

from __future__ import annotations

import argparse
import math
import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True  # Keeps the skill folder clean.
from effects import ENCODE, TAG, TAGS, TO_YUV, ffmpeg, fit, full, guard, prepare, probe, sound, stage_text

SUBSTEPS = 8  # Sub-frames blended into each output frame: this is what makes fast moves look filmed.
LOSSLESS = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "8", "-pix_fmt", "yuv420p", *TAGS]


# --- Camera family: both clips move through one continuous gesture ----------

def camera(zoom_a="1", zoom_b="1", x_a="0", x_b="0", y_a="0", y_b="0", turn_a="0", turn_b="0",
           smear=""):
    """Expressions use q (0 to 1, first half, accelerating) and r (1 to 0, second half, settling)."""
    def build(w, h, n, fps):
        total = n * SUBSTEPS
        def one(label, out, zoom, x, y, turn):
            q, r = f"pow(min(2*@/{total},1),3)", f"pow(max(2-2*@/{total},0),3)"
            def expr(text, var):
                return re.sub(r"\bq\b", q, re.sub(r"\br\b", r, text)).replace("@", var)
            # A 3x3 mirrored tile hides the frame edges whenever the view leaves the picture.
            tile = (f"[{label}]fps={fps * SUBSTEPS},split=3[{out}1][{out}2][{out}3];[{out}1]hflip[{out}4];"
                    f"[{out}3]hflip[{out}5];[{out}4][{out}2][{out}5]hstack=3,split=3[{out}6][{out}7][{out}8];"
                    f"[{out}6]vflip[{out}9];[{out}8]vflip[{out}0];[{out}9][{out}7][{out}0]vstack=3")
            rotate = "" if turn == "0" else f",rotate='{expr(turn, 'n')}'"
            return (f"{tile}{rotate},zoompan=z='3*({expr(zoom, 'on')})':"
                    f"x='iw/2-iw/zoom/2+({expr(x, 'on')})*{w}':y='ih/2-ih/zoom/2+({expr(y, 'on')})*{h}':"
                    f"d=1:s={w}x{h}:fps={fps * SUBSTEPS},setsar=1[{out}]")
        streaks = ""
        if smear:  # Fills the gaps between sub-frames while the picture moves fastest.
            step = (w if smear == "x" else h) * 6 / total
            for reach, share in ((0.36, 0.2), (0.2, 0.3)):
                sigma = f"{max(step * share, 0.5):.1f}"
                horizontal, vertical = (sigma, "0.1") if smear == "x" else ("0.1", sigma)
                streaks += (f",gblur=sigma={horizontal}:sigmaV={vertical}:"
                            f"enable='lt(abs(n-{total / 2}),{total * reach:.1f})'")
        return ";".join([
            one("a", "ca", zoom_a, x_a, y_a, turn_a), one("b", "cb", zoom_b, x_b, y_b, turn_b),
            f"[ca][cb]overlay=enable='gte(n,{total // 2})'{streaks},tmix=frames={SUBSTEPS},"
            f"framestep={SUBSTEPS},fps={fps}[out]"])
    return build


# --- 3D family: flat planes in perspective ---------------------------------

def planes(kind: str, sign: int):
    def build(w, h, n, fps):
        def plane(label, out, corners):
            pad = 2  # The transparent border is what perspective repeats outside the plane.
            values = ":".join(f"{k}='{v}'" for k, v in zip(("x0", "y0", "x1", "y1", "x2", "y2", "x3", "y3"), corners))
            return (f"[{label}]format=yuva444p,pad={w + 2 * pad}:{h + 2 * pad}:{pad}:{pad}:color=black@0,"
                    f"perspective={values}:sense=destination:eval=frame,crop={w}:{h}:{pad}:{pad}[{out}]")
        p = f"(0.5-0.5*cos(PI*min(on/{n},1)))"
        if kind == "cube":
            edge = f"(W*(1-{p}))" if sign > 0 else f"(W*{p})"
            near, far = f"(H*0.22*{p})", f"(H*0.22*(1-{p}))"
            left_in, right_in = (near, far) if sign > 0 else (far, near)
            left = ["0", left_in, f"max({edge},2)", "0", "0", f"H-{left_in}", f"max({edge},2)", "H"]
            right = [f"min({edge},W-2)", "0", "W", right_in, f"min({edge},W-2)", "H", "W", f"H-{right_in}"]
            pa, pb = (left, right) if sign > 0 else (right, left)
            stack = "[bg][pa]overlay=format=auto[s];[s][pb]overlay=format=auto"
        else:  # flip: one card, two faces
            half = f"max(abs(cos(PI*{p})),0.02)"
            lean = f"(H*0.12*sin(PI*{p}))"
            x0, x1 = f"W/2-W/2*{half}", f"W/2+W/2*{half}"
            pa = [x0, lean, x1, f"-{lean}", x0, f"H-{lean}", x1, f"H+{lean}"]
            pb = [x0, f"-{lean}", x1, lean, x0, f"H+{lean}", x1, f"H-{lean}"]
            stack = (f"[bg][pa]overlay=format=auto:enable='lt(n,{n / 2})'[s];"
                     f"[s][pb]overlay=format=auto:enable='gte(n,{n / 2})'")
        return ";".join([f"color=c=black:s={w}x{h}:r={fps}[bg]", plane("a", "pa", pa), plane("b", "pb", pb),
                         f"{stack},trim=end_frame={n}[out]"])
    return build


# --- Light and signal family ------------------------------------------------

def cut_at(point: float, after: str = ""):
    def build(w, h, n, fps):
        return f"[a][b]overlay=enable='gte(n,{round(n * point)})'{after.format(n=n, d=n / fps, w=w, h=h)}[out]"
    return build


def flash(w, h, n, fps):
    peak = f"exp(-pow((n-{n / 2})/{n / 6},2))"
    glow = f"gblur=sigma={w / 60:.0f}"
    return (f"[a][b]overlay=enable='gte(n,{n // 2})',split[s][g];[g]{glow},format=gbrp[g1];[s]format=gbrp[s1];"
            f"[s1][g1]blend=all_expr='min(255,A+(B*1.6+90)*{peak.replace('n', 'N')})'[out]")


def burn(w, h, n, fps):
    # The leak is drawn small then enlarged: it is a blur, so nothing is lost and it renders quickly.
    p = f"(N/{n})"
    blob = f"exp(-pow((X/W-({p}*1.8-0.4))/0.28,2)-pow((Y/H-0.45-0.2*sin(N/5))/0.65,2))"
    return (f"[a][b]xfade=transition=fade:duration={n / fps * 0.5}:offset={n / fps * 0.25},format=gbrp[s];"
            f"color=black:s=160x90:r={fps},format=gbrp,geq=r='min(255,430*{blob})':g='min(255,210*{blob})':"
            f"b='min(255,70*{blob})',scale={w}:{h}:flags=bicubic,trim=end_frame={n}[l];[s][l]blend=all_mode=screen[out]")


def glitch(w, h, n, fps):
    rng, chain, last = random.Random(7), [], "s0"
    bands = 7
    chain.append(f"[a][b]overlay=enable='gte(n,{n // 2})',rgbashift=rh={-w // 60}:bh={w // 60}:"
                 f"enable='gt(random(1),0.25)',split={bands + 1}[s0]" + "".join(f"[g{i}]" for i in range(bands)))
    for i in range(bands):
        bh = rng.randrange(h // 40, h // 7) // 2 * 2
        y = rng.randrange(0, h - bh) // 2 * 2
        shift, tick = rng.choice((-1, 1)) * rng.uniform(0.05, 0.25) * w, rng.randrange(2, 5)
        chain.append(f"[g{i}]crop={w}:{bh}:0:{y}[k{i}]")
        chain.append(f"[{last}][k{i}]overlay=x='{shift:.0f}*(1-2*mod(floor(n/{tick}),2))':y={y}:"
                     f"enable='lt(mod(n+{i * 2},{tick * 2}),{tick})'[o{i}]")
        last = f"o{i}"
    chain.append(f"[{last}]noise=alls=22:allf=t[out]")
    return ";".join(chain)


def blur_dissolve(w, h, n, fps):
    steps = 6  # gblur takes no per-frame expression, so the ramp is a few timed stages.
    stages = ",".join(
        f"gblur=sigma={w / 90 * (i + 1) / steps * 1.6:.1f}:enable='between(n,{round(n * i / steps / 2.4)},"
        f"{n - 1 - round(n * i / steps / 2.4)})'" for i in range(1, steps))
    return f"[a][b]xfade=transition=fade:duration={n / fps * 0.5}:offset={n / fps * 0.25},{stages}[out]"


PALE = "0xE4ECF4"  # A slightly blue white reads as light; pure white looks like a missing frame.


def whiteout(w, h, n, fps):
    hold = max(2, round(n * 0.25))
    return (f"[a][b]overlay=enable='gte(n,{n // 2})',drawbox=0:0:{w}:{h}:{PALE}:fill:"
            f"enable='between(n,{n // 2 - hold // 2},{n // 2 - hold // 2 + hold - 1})',vignette=PI/6:"
            f"enable='between(n,{n // 2 - hold // 2},{n // 2 - hold // 2 + hold - 1})'[out]")


# --- Panel family: the frame is a set of windows ----------------------------

def tiles(line: str):
    """A 3 by 3 grid whose windows change one after another, each after a short pale flash."""
    def build(w, h, n, fps):
        order = [1, 5, 6, 3, 8, 0, 4, 2, 7]
        chain, last = ["[b]split=9" + "".join(f"[b{i}]" for i in range(9))], "a"
        flash_for = max(1, round(n / 12))
        for i, cell in enumerate(order):
            x, y = cell % 3 * w // 3 // 2 * 2, cell // 3 * h // 3 // 2 * 2
            cw, ch = (cell % 3 + 1) * w // 3 // 2 * 2 - x, (cell // 3 + 1) * h // 3 // 2 * 2 - y
            at = round((i + 0.6) * (n - flash_for) / 9.6)
            chain.append(f"[b{i}]crop={cw}:{ch}:{x}:{y}[w{i}]")
            chain.append(f"[{last}][w{i}]overlay={x}:{y}:enable='gte(n,{at})',drawbox={x}:{y}:{cw}:{ch}:{PALE}:fill:"
                         f"enable='between(n,{at},{at + flash_for - 1})'[g{i}]")
            last = f"g{i}"
        t = max(2, h // 360)
        bars = ",".join(f"drawbox={spec}:{line}:fill" for spec in (
            f"{w // 3}:0:{t}:{h}", f"{2 * w // 3}:0:{t}:{h}", f"0:{h // 3}:{w}:{t}", f"0:{2 * h // 3}:{w}:{t}"))
        return ";".join(chain) + f";[{last}]{bars}[out]"
    return build


def frame_zoom(w, h, n, fps):
    """The next shot arrives as a picture in the middle, then grows to fill the frame."""
    size = f"(0.36+0.64*pow(min(n/{n - 1},1),1.7))"
    return (f"[b]scale=w='2*floor({w}*{size}/2)':h='2*floor({h}*{size}/2)':eval=frame[s];"
            f"[a][s]overlay=x='(W-w)/2':y='(H-h)/2'[out]")


def half_flash(w, h, n, fps):
    """One half turns pale, then the other, then the next shot is there."""
    half, step = w // 2 // 2 * 2, max(1, n // 5)
    mid = n // 2
    return (f"[a][b]overlay=enable='gte(n,{mid + step})',drawbox=0:0:{half}:{h}:{PALE}:fill:enable='between(n,{mid - step},{mid - 1})',"
            f"drawbox={half}:0:{w - half}:{h}:{PALE}:fill:enable='between(n,{mid},{mid + step - 1})'[out]")


# --- Subject family: needs a matte of the subject in clip B ------------------

def herald(cutout: bool):
    """The next subject arrives first, as a glowing shape, then the rest of its shot."""
    def build(w, h, n, fps):
        # Times, not frame numbers: overlay may count extra frames when its inputs have different clocks.
        one, two, three = ((round(n * share) - 0.5) / fps for share in (0.3, 0.75, 0.88))
        return ";".join([
            "[m]format=gbrp,split=3[m1][m2][m3]", "[a]format=gbrp,split=4[a1][a2][a3][a4]",
            "[b]format=gbrp,split[b1][b2]", f"color={PALE}:s={w}x{h}:r={fps},format=gbrp,split[p1][p2]",
            f"[m3]gblur=sigma={w / 90:.0f},lutrgb=r=val*0.7:g=val*0.7:b=val*0.7[halo]",
            "[a1][p1][halo]maskedmerge[g]", "[g][p2][m1]maskedmerge[shape]", "[a2][b1][m2]maskedmerge[real]",
            f"[a3][shape]overlay=format=gbrp:enable='lt(t,{one:.4f})'[s1]",
            f"[s1][real]overlay=format=gbrp:enable='{f"between(t,{one:.4f},{two:.4f})" if cutout else "0"}'[s2]",
            f"[s2][b2]overlay=format=gbrp:enable='gte(t,{three:.4f})',drawbox=0:0:{w}:{h}:{PALE}:fill:enable='between(t,{two:.4f},{three:.4f})'[out]",
            "[a4]nullsink"])
    return build


# --- Luma family: a grey image decides where clip B appears first -----------

def value_noise(width: int, height: int, cell: int, seed: int) -> list:
    rng = random.Random(seed)
    cols, rows = width // cell + 2, height // cell + 2
    grid = [[rng.random() for _ in range(cols)] for _ in range(rows)]
    ease = [(i / cell) ** 2 * (3 - 2 * i / cell) for i in range(cell)]
    out = []
    for y in range(height):
        top, low, v = grid[y // cell], grid[y // cell + 1], ease[y % cell]
        for x in range(width):
            c, u = x // cell, ease[x % cell]
            a, b = top[c] + (top[c + 1] - top[c]) * u, low[c] + (low[c + 1] - low[c]) * u
            out.append(a + (b - a) * v)
    return out


def luma_values(name: str, w: int, h: int) -> list:
    aspect = w / h
    grid = [((x + 0.5) / w, (y + 0.5) / h) for y in range(h) for x in range(w)]
    if name in ("ink", "smoke", "brush"):
        layers = {"ink": ((60, 1), (24, .5), (8, .2)), "smoke": ((90, 1), (45, .6), (20, .25)),
                  "brush": ((40, 1), (6, .25), (3, .15))}[name]
        total = [0.0] * (w * h)
        for i, (cell, weight) in enumerate(layers):
            total = [t + weight * v for t, v in zip(total, value_noise(w, h, cell, i + 3))]
        if name == "ink":  # Spreads from the middle.
            total = [t * 0.8 + 1.5 * math.hypot((u - .5) * aspect, v - .5) for t, (u, v) in zip(total, grid)]
        if name == "brush":  # Seven strokes, one after another, with ragged tips.
            total = [math.floor(v * 7) + (u if math.floor(v * 7) % 2 == 0 else 1 - u) + t * 0.35
                     for t, (u, v) in zip(total, grid)]
        return total
    def angle(u, v):
        return math.atan2((u - .5) * aspect, .5 - v) % math.tau / math.tau
    def radius(u, v):
        return math.hypot((u - .5) * aspect, v - .5)
    def star(u, v):
        a = (angle(u, v) * 5) % 1
        return radius(u, v) * (1 + 1.1 * (0.5 - abs(a - 0.5)) * 2)
    def heart(u, v):
        # Largest scale at which the point is still outside the heart curve.
        x, y = (u - .5) * aspect * 2.4, (.56 - v) * 2.4
        low, high = 0.01, 6.0
        for _ in range(14):
            s = (low + high) / 2
            a, b = x / s, y / s
            low, high = (low, s) if (a * a + b * b - 1) ** 3 - a * a * b ** 3 <= 0 else (s, high)
        return high
    shapes = {
        "clock": angle,
        "fan": lambda u, v: (angle(u, v) * 4) % 1,
        "spiral": lambda u, v: (angle(u, v) + radius(u, v) * 3) % 1 * 0.35 + radius(u, v),
        "star": star,
        "heart": heart,
        "diamond": lambda u, v: abs(u - .5) * aspect + abs(v - .5),
        "blinds": lambda u, v: (v * 9) % 1,
        "blinds-vertical": lambda u, v: (u * 14) % 1,
        "stairs": lambda u, v: math.floor(u * 10) / 10 + v * 0.6,
        "checker": lambda u, v: (u * 8) % 1 * .5 + (.5 if (math.floor(u * 8) + math.floor(v * 4.5)) % 2 else 0),
        "mosaic": lambda u, v: random.Random(int(u * 16) * 1009 + int(v * 9)).random(),
        "wave": lambda u, v: u + 0.09 * math.sin(v * 14),
        "zigzag": lambda u, v: u + 0.12 * abs((v * 6) % 1 - .5),
        "ripple": lambda u, v: radius(u, v) + 0.09 * math.sin(radius(u, v) * 38),
        "curtain": lambda u, v: abs(u - .5),
        "bands": lambda u, v: math.floor(v * 3) + 1 - u,  # Three strips, each opening from the right.
    }
    return [shapes[name](u, v) for u, v in grid]


LUMA = ("ink", "smoke", "brush", "clock", "fan", "spiral", "star", "heart", "diamond", "blinds", "blinds-vertical",
        "stairs", "checker", "mosaic", "wave", "zigzag", "ripple", "curtain", "bands")
SOFT = {"bands": 0.015, "ink": 0.10, "smoke": 0.45, "brush": 0.04}


def equalise(values: list) -> bytes:
    """Rank the values, so the picture changes at a steady pace whatever the shape."""
    order, out = sorted(range(len(values)), key=values.__getitem__), bytearray(len(values))
    position, last = 0, len(values) - 1
    while position <= last:  # Equal values share a rank: they must appear together.
        stop = position
        while stop < last and values[order[stop + 1]] == values[order[position]]:
            stop += 1
        level = round(255 * (position + stop) / 2 / max(last, 1))
        for i in range(position, stop + 1):
            out[order[i]] = level
        position = stop + 1
    return bytes(out)


def luma_graph(w, h, n, fps, soft: float) -> str:
    ease = f"(0.5-0.5*cos(PI*(N+0.5)/{n}))"
    return (f"[2:v]scale={max(2, min(w, 960)) // 2 * 2}:-2:flags=bicubic,format=gray,"
            f"geq=lum='255*clip(({ease}*(1+{soft})-lum(X,Y)/255)/{soft},0,1)',"
            f"scale={w}:{h}:flags=bicubic,format=gbrp[m];[a]format=gbrp[ga];[b]format=gbrp[gb];"
            f"[ga][gb][m]maskedmerge[out]")


# --- Catalogue --------------------------------------------------------------

# A whip is named after the side the picture leaves towards.
RECIPES = {
    "whip-left": ("camera", camera(x_a="q", x_b="-1*r", smear="x")), "whip-right": ("camera", camera(x_a="-1*q", x_b="r", smear="x")),
    "whip-up": ("camera", camera(y_a="q", y_b="-1*r", smear="y")), "whip-down": ("camera", camera(y_a="-1*q", y_b="r", smear="y")),
    "zoom-in": ("camera", camera(zoom_a="1+2*q", zoom_b="1-0.6*r")),
    "zoom-out": ("camera", camera(zoom_a="1-0.6*q", zoom_b="1+2*r")),
    "spin": ("camera", camera(zoom_a="1+0.5*q", zoom_b="1+0.5*r", turn_a="1.6*q", turn_b="-1.6*r")),
    "spin-back": ("camera", camera(zoom_a="1+0.5*q", zoom_b="1+0.5*r", turn_a="-1.6*q", turn_b="1.6*r")),
    "vortex": ("camera", camera(zoom_a="1+2*q", zoom_b="1-0.5*r", turn_a="2.6*q", turn_b="-2.6*r")),
    "impact": ("camera", camera(zoom_a="1+0.5*q", zoom_b="1.06+0.3*r", x_b="0.09*r*sin(@*0.9)", y_b="0.09*r*sin(@*0.7)")),
    "cube-left": ("3d", planes("cube", 1)), "cube-right": ("3d", planes("cube", -1)), "flip": ("3d", planes("flip", 1)),
    "flash": ("light", flash), "burn": ("light", burn), "blur": ("light", blur_dissolve),
    # Two soft flashes only: more than three a second can trigger photosensitive seizures.
    "strobe": ("light", cut_at(0.5, ",eq=brightness=0.45:enable='lt(abs(n-{n}*0.25),{n}/14)+lt(abs(n-{n}*0.6),{n}/14)'")),
    "negative": ("light", cut_at(0.5, ",negate=enable='lt(abs(n-{n}/2),{n}/5)'")),
    "whiteout": ("light", whiteout), "half-flash": ("light", half_flash),
    "grid": ("panel", tiles("white@0.6")), "grid-dark": ("panel", tiles("black@0.8")), "frame-zoom": ("panel", frame_zoom),
    "silhouette": ("subject", herald(False)), "cutout": ("subject", herald(True)),
    "glitch": ("signal", glitch),
    "static": ("signal", cut_at(0.5, ",noise=alls=100:allf=t+u:enable='lt(abs(n-{n}/2),{n}/2.5)',"
                                     "hue=s=0:enable='lt(abs(n-{n}/2),{n}/4)'")),
}


def builtins() -> list:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-h", "filter=xfade"], capture_output=True, text=True).stdout
    return [x for x in re.findall(r"^ {5}([a-z]+) +\d+ ", out, re.MULTILINE) if x != "custom"]


def catalogue() -> dict:
    groups = {}
    for name, (family, _) in RECIPES.items():
        groups.setdefault(family, []).append(name)
    groups["luma"] = list(LUMA)
    groups["builtin"] = [f"x-{name}" for name in builtins()]
    return groups


def join(a_path, b_path, output, name: str, duration: float, whoosh: float = 0, luma=None, soft=None,
         matte=None) -> None:
    a, b = probe(a_path), probe(b_path)
    if name not in RECIPES and name not in LUMA and name[2:] not in builtins() and not luma:
        sys.exit(f"Unknown transition {name!r}. Run: transitions.py list")
    if name in RECIPES and RECIPES[name][0] == "subject" and not matte:
        sys.exit(f"{name} needs --matte: a white subject on black, matching clip B. See references/techniques.md.")
    w, h, fps = a["w"], a["h"], a["fps"]
    n = max(4, round(duration * fps))
    d = n / fps
    if min(a["duration"], b["duration"]) < d + 0.1:
        sys.exit(f"Both clips must last longer than the {d:.2f}s transition.")
    frames_a = round(a["duration"] * fps)
    start = (frames_a - n) / fps
    with tempfile.TemporaryDirectory() as tmp:
        for path, seek, out, info in ((a_path, start, "a", a), (b_path, 0, "b", b)):
            # A tiny seek margin avoids landing one frame late; tpad covers a short tail.
            ffmpeg("-ss", max(0, seek - 0.4 / fps), "-i", full(path), "-an", "-vf",
                   fit(a, "", "", f",tpad=stop_mode=clone:stop_duration={d}", info), "-frames:v", n, *LOSSLESS, f"{tmp}/{out}.mkv")
        inputs = ["-i", "a.mkv", "-i", "b.mkv"]
        prepare = f"[0:v]setpts=N/{fps}/TB,settb=1/90000[a];[1:v]setpts=N/{fps}/TB,settb=1/90000[b];"
        if matte and name in RECIPES and RECIPES[name][0] == "subject":
            still = ["-loop", 1, "-framerate", fps] if Path(matte).suffix.lower() in (".png", ".jpg", ".jpeg") else []
            inputs += [*still, "-i", full(matte)]
            prepare += (f"[2:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps={fps},format=gray,"
                        f"setpts=N/{fps}/TB,settb=1/90000[m];")
        if luma or name in LUMA:
            if luma:
                source = full(luma)
            else:
                mw, mh = (320, max(2, round(320 * h / w))) if w >= h else (max(2, round(320 * w / h)), 320)
                source = Path(tmp, "luma.pgm")
                source.write_bytes(f"P5 {mw} {mh} 255\n".encode() + equalise(luma_values(name, mw, mh)))
            inputs += ["-loop", 1, "-framerate", fps, "-i", source]
            graph = luma_graph(w, h, n, fps, soft or SOFT.get(name, 0.06))
        elif name.startswith("x-"):
            graph = f"[a][b]xfade=transition={name[2:]}:duration={d}:offset=0[out]"
        else:
            graph = RECIPES[name][1](w, h, n, fps)
        ffmpeg(*inputs, "-filter_complex", f"{prepare}{graph};[out]{TO_YUV},setsar=1[v]", "-map", "[v]",
               "-frames:v", n, "-r", fps, *LOSSLESS, "mid.mkv", cwd=tmp)

        final = [fit(a, "[0:v]", "[v0]", f",trim=end_frame={frames_a - n},setpts=PTS-STARTPTS"),
                 f"[2:v]setsar=1,format=yuv420p,{TAG},setpts=PTS-STARTPTS[v1]",
                 fit(a, "[1:v]", "[v2]", f",trim=start_frame={n},setpts=PTS-STARTPTS", b),
                 f"[v0][v1][v2]concat=n=3:v=1:a=0,fps={fps}[v]"]
        total = start + b["duration"]
        maps = ["-map", "[v]"]
        if a["audio"] or b["audio"] or whoosh:
            final += [sound(0, a, start + d, "[s0]"), sound(1, b, b["duration"], "[s1]"),
                      f"[s0][s1]acrossfade=d={d}:c1=qsin:c2=qsin[mix]"]
            last = "[mix]"
            if whoosh:
                length = max(d * 1.6, 0.35)
                delay = max(0, round((start + d / 2 - length * 0.6) * 1000))
                final.append(f"anoisesrc=r=48000:c=pink:d={length}:a=0.9:seed=3,highpass=f=250,lowpass=f=5200,"
                             f"afade=t=in:d={length * 0.6}:curve=cub,afade=t=out:st={length * 0.6}:d={length * 0.4},"
                             f"volume={whoosh * 2.4},aformat=channel_layouts=stereo,adelay={delay}:all=1[w]")
                final.append("[mix][w]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:level=0[a]")
                last = "[a]"
            maps += ["-map", last]
        ffmpeg("-i", full(a_path), "-i", full(b_path), "-i", f"{tmp}/mid.mkv", "-filter_complex", ";".join(final),
               *maps, "-t", f"{total:.4f}", *ENCODE, full(output))


def cmd_list(_args) -> None:
    groups = catalogue()
    for family, names in groups.items():
        print(f"{family} ({len(names)}): {', '.join(names)}")
    print(f"total: {sum(len(n) for n in groups.values())}")


def cmd_join(args) -> None:
    guard(args.output, [args.a, args.b, args.luma, args.matte])
    with tempfile.TemporaryDirectory() as tmp:
        join(prepare(args.a, tmp, "a"), prepare(args.b, tmp, "b"), args.output, args.name, args.duration, args.whoosh,
             args.luma, args.soft, args.matte)
    print(args.output)


def cmd_demo(args) -> None:
    """One labelled reel, so a person can choose by looking."""
    names = args.names.split(",") if args.names else [n for f, g in catalogue().items() if f not in ("builtin", "subject") for n in g]
    guard(args.output, [args.a, args.b])
    a, keep = probe(args.a), args.duration + 0.5
    height = round(args.width * a["h"] / a["w"] / 2) * 2
    with tempfile.TemporaryDirectory() as tmp:
        # The end of A and the start of B are what the real join would use.
        for path, seek, out in ((args.a, max(0, a["duration"] - keep), "a"), (args.b, 0, "b")):
            ffmpeg("-ss", seek, "-t", keep, "-i", full(path), "-an", "-vf",
                   f"scale={args.width}:{height}:force_original_aspect_ratio=increase,crop={args.width}:{height},"
                   f"setsar=1,fps=30", *LOSSLESS, f"{tmp}/{out}.mp4")
        for i, name in enumerate(names):
            join(f"{tmp}/a.mp4", f"{tmp}/b.mp4", f"{tmp}/r.mp4", name, args.duration)
            text = stage_text(tmp, name, args.font)
            ffmpeg("-i", "r.mp4", "-vf", f"drawtext={text}:fontsize=h/12:fontcolor=white:box=1:"
                   "boxcolor=black@0.6:boxborderw=8:x=14:y=h-text_h-18", *LOSSLESS, f"{i:03d}.mkv", cwd=tmp)
        Path(tmp, "list.txt").write_text("".join(f"file '{i:03d}.mkv'\n" for i in range(len(names))))
        ffmpeg("-f", "concat", "-i", "list.txt", *ENCODE, full(args.output), cwd=tmp)
    print(f"{args.output}: {len(names)} transitions")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="every transition, by family").set_defaults(func=cmd_list)

    p = sub.add_parser("join", help="join two clips")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--name", default="whip-left")
    p.add_argument("--duration", type=float, default=0.5)
    p.add_argument("--whoosh", type=float, default=0, help="synthetic whoosh: 0.5 is discreet, 1 is strong")
    p.add_argument("--luma", help="your own grey image: dark areas change first")
    p.add_argument("--matte", help="for silhouette and cutout: white subject of clip B on black")
    p.add_argument("--soft", type=float, help="edge softness of luma transitions, 0.02 to 1")
    p.set_defaults(func=cmd_join)

    p = sub.add_parser("demo", help="labelled reel of several transitions on your clips")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--names", help="comma-separated; default is every custom transition")
    p.add_argument("--duration", type=float, default=0.6)
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--font")
    p.set_defaults(func=cmd_demo)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
