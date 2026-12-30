#!/usr/bin/env python3
"""Sound for edits: synthetic effects, placing them on a video, finding beats, cutting to the beat. Standard library only."""

from __future__ import annotations

import argparse
import array
import json
import math
import random
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

sys.dont_write_bytecode = True  # Keeps the skill folder clean.
from effects import ffmpeg, full, guard, probe

RATE = 48000


# --- Synthesis: every sound is a function of nothing but its own recipe ------

def noise(seconds: float, seed: int, cutoff, resonance: float = 0.7) -> list:
    """Noise through a moving band-pass filter. `cutoff` maps progress (0 to 1) to a frequency."""
    rng, low, band, out, total = random.Random(seed), 0.0, 0.0, [], int(seconds * RATE)
    for i in range(total):
        f = 2 * math.sin(math.pi * min(cutoff(i / total), 11000) / RATE / 2)
        for _ in range(2):  # Two passes keep the filter stable at high frequencies.
            low += f * band
            band += f * (rng.uniform(-1, 1) - low - resonance * band)
        out.append(band)
    return out


def tone(seconds: float, frequency, shape=math.sin) -> list:
    phase, out, total = 0.0, [], int(seconds * RATE)
    for i in range(total):
        phase += math.tau * frequency(i / total) / RATE
        out.append(shape(phase))
    return out


def envelope(samples: list, curve) -> list:
    total = len(samples)
    return [s * curve(i / total) for i, s in enumerate(samples)]


def mix(*layers) -> list:
    """Add layers given as (samples, gain, delay in seconds)."""
    size = max(len(s) + int(d * RATE) for s, _, d in layers)
    out = [0.0] * size
    for samples, gain, delay in layers:
        start = int(delay * RATE)
        for i, s in enumerate(samples):
            out[start + i] += s * gain
    return out


def bell(peak: float, sharp: float = 3):
    return lambda p: (p / peak) ** sharp if p < peak else (1 - (p - peak) / (1 - peak)) ** 1.6


def fall(speed: float):
    return lambda p: math.exp(-speed * p) * min(1, p * 200) * min(1, (1 - p) * 20)


def tick(seconds: float, pitch: float, seed: int) -> list:
    return envelope(noise(seconds, seed, lambda p: pitch, 0.25), fall(9))


# name: (what it says, where its strongest moment falls as a share of its length, recipe)
SOUNDS = {
    "whoosh": ("camera move, whip or zoom", 0.55, lambda: envelope(noise(0.55, 1, lambda p: 350 + 3200 * math.sin(math.pi * min(p * 1.1, 1)) ** 2), bell(0.55))),
    "swish": ("fast text or card entering", 0.45, lambda: envelope(noise(0.22, 2, lambda p: 1500 + 5500 * p), bell(0.45, 2))),
    "pop": ("word, sticker or object appearing", 0.05, lambda: envelope(tone(0.11, lambda p: 380 + 700 * p), fall(6))),
    "click": ("switch, button, selection", 0.02, lambda: mix((tick(0.03, 3200, 3), 1, 0), (tick(0.03, 1900, 4), .7, .045))),
    "tick": ("counter, list item, typing", 0.02, lambda: tick(0.025, 4300, 5)),
    "type": ("typed sentence", 0.05, lambda: mix(*[(tick(0.03, 1700 + 260 * (k * 7 % 5), 10 + k), .6 + .4 * (k % 2), k * .075 + .012 * (k % 3)) for k in range(8)])),
    "shutter": ("photo, freeze frame, flash", 0.1, lambda: mix((tick(0.05, 2600, 6), 1, 0), (tick(0.09, 1400, 7), .8, .07))),
    "boom": ("key fact, title, cut to black", 0.03, lambda: mix((envelope(tone(1.1, lambda p: 110 * math.exp(-4 * p) + 38), fall(4.5)), 1, 0), (envelope(noise(.12, 8, lambda p: 500), fall(7)), .5, 0))),
    "hit": ("hard cut on the beat", 0.03, lambda: mix((envelope(tone(.28, lambda p: 170 * math.exp(-5 * p) + 50), fall(7)), 1, 0), (tick(.05, 2400, 9), .45, 0))),
    "riser": ("tension before a reveal", 0.97, lambda: envelope(mix((noise(1.6, 11, lambda p: 300 + 5000 * p * p, .5), .7, 0), (tone(1.6, lambda p: 160 + 620 * p * p), .18, 0)), lambda p: p ** 2.2 * min(1, (1 - p) * 60))),
    "reverse": ("pull into the next shot", 0.96, lambda: envelope(noise(.7, 12, lambda p: 900 + 3800 * p, .5), lambda p: p ** 3 * min(1, (1 - p) * 50))),
    "glitch": ("digital break", 0.1, lambda: mix(*[(envelope(tone(.035, lambda p, k=k: 240 * (1 + k * 5 % 7), lambda x: 1 if math.sin(x) > 0 else -1), fall(2)), .5, k * .04) for k in range(7)])),
    "ding": ("answer, success, notification", 0.02, lambda: mix((envelope(tone(.9, lambda p: 1318.5), fall(6)), 1, 0), (envelope(tone(.7, lambda p: 2637), fall(9)), .35, 0), (envelope(tone(.6, lambda p: 3951), fall(12)), .15, 0))),
}


def write_sound(name: str, path) -> float:
    """Save a normalised effect. Return how long after its start the ear hears its peak."""
    if name not in SOUNDS:
        sys.exit(f"Unknown sound {name!r}. Run: sound.py list")
    samples = SOUNDS[name][2]()
    # Same loudness for all, judged on the strongest 50 ms with less weight on the bass, as the ear does.
    heard, before, window = [], 0.0, int(0.05 * RATE)
    for s in samples:
        heard.append(s - 0.92 * before)
        before = s
    blocks = [sum(v * v for v in heard[i:i + window]) / window for i in range(0, max(1, len(heard) - window // 2), window // 2)]
    top = max(abs(s) for s in samples) or 1
    gain = min(0.045 / (math.sqrt(max(blocks)) or 1), 0.9 / top)
    data = array.array("h", (round(s * gain * 32767) for s in samples))
    if sys.byteorder == "big":
        data.byteswap()
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(data.tobytes())
    return len(samples) / RATE * SOUNDS[name][1]


# --- Listening ---------------------------------------------------------------

def levels(path, chain: str) -> list:
    """Loudness of a filtered signal, 100 times a second."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-vn", "-ac", "1", "-af", chain, "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    data = array.array("h", raw[:len(raw) // 2 * 2])
    if sys.byteorder == "big":
        data.byteswap()
    return [math.sqrt(sum(v * v for v in data[i:i + 80]) / 80) / 32768 for i in range(0, len(data) - 79, 80)]


def onsets(path) -> tuple:
    """Strength of attacks over time, and the moments that stand out."""
    curve = None
    for chain, weight in (("lowpass=f=160", 1.4), ("highpass=f=1800", 1.0)):
        level = levels(path, chain)
        smooth = [math.log(1e-4 + (a + b) / 2) for a, b in zip(level, level[1:] + level[-1:])]
        rise = [0.0, 0.0] + [max(0.0, smooth[i] - smooth[i - 2]) * weight for i in range(2, len(smooth))]
        loud = max(level, default=0) * 0.05
        rise = [r if v > loud else 0.0 for r, v in zip(rise, level)]
        curve = rise if curve is None else [a + b for a, b in zip(curve, rise)]
    if not curve or max(curve) == 0:
        return [], []
    ranked = sorted(curve)
    floor = max(ranked[int(len(ranked) * 0.92)], 0.25)
    peaks = [i / 100 for i in range(3, len(curve) - 3) if curve[i] >= floor and curve[i] == max(curve[max(0, i - 7):i + 8])]
    return curve, peaks


def find_beats(path) -> dict:
    curve, peaks = onsets(path)
    if len(curve) < 300:
        sys.exit("This sound is silent or too short to find a beat.")
    mean = sum(curve) / len(curve)
    centred = [c - mean for c in curve]
    energy = sum(c * c for c in centred) or 1
    def score(lag: int) -> float:
        raw = sum(centred[i] * centred[i + lag] for i in range(len(centred) - lag)) / energy
        return raw * math.exp(-0.5 * (math.log2(6000 / lag / 120) / 0.8) ** 2)
    rough = max(range(33, 86), key=score)
    # Refine the period on many beats at once, then slide the grid onto the strongest attacks.
    best = (0.0, rough, 0.0)
    for step in range(-30, 31):
        period = rough + step / 20
        for shift in range(0, rough, 2):
            total, position, count = 0.0, float(shift), 0
            while position < len(curve) - 1:
                i = int(position)
                total += max(curve[max(0, i - 1):i + 2])
                position += period
                count += 1
            if count and total / count > best[0]:
                best = (total / count, period, shift)
    # Fit a straight line through the attacks closest to each beat: small errors would add up over a long track.
    for reach in (6, 4, 3):
        _, period, shift = best
        pairs = []
        for k in range(int((len(curve) - shift) / period) + 1):
            centre = shift + k * period
            near = [p * 100 for p in peaks if abs(p * 100 - centre) <= reach]
            if near:
                pairs.append((k, min(near, key=lambda p: abs(p - centre))))
        if len(pairs) < 8:
            break
        mean_k, mean_p = sum(k for k, _ in pairs) / len(pairs), sum(p for _, p in pairs) / len(pairs)
        slope = sum((k - mean_k) * (p - mean_p) for k, p in pairs) / sum((k - mean_k) ** 2 for k, _ in pairs)
        best = (best[0], slope, max(0.0, mean_p - slope * mean_k))
    _, period, shift = best
    grid = [round((shift + k * period) / 100, 3) for k in range(int((len(curve) - shift) / period) + 1)]
    return {"bpm": round(6000 / period, 1), "strength": round(best[0] / (mean or 1), 1), "beats": grid, "attacks": peaks}


# --- Commands ----------------------------------------------------------------

def cmd_list(_args) -> None:
    for name, (meaning, _, _) in SOUNDS.items():
        print(f"{name:8} {meaning}")


def cmd_make(args) -> None:
    write_sound(args.name, args.output)
    print(args.output)


def cmd_add(args) -> None:
    info = probe(args.input)
    with tempfile.TemporaryDirectory() as tmp:
        inputs, graph, labels = ["-i", args.input], [], []
        for n, item in enumerate(args.sfx):
            match = re.fullmatch(r"(.+)@([\d.]+)(?::([\d.]+))?", item)
            if not match:
                sys.exit(f"{item!r}: use name@time or name@time:level, such as pop@1.2:0.5.")
            source, time, level = match[1], float(match[2]), float(match[3] or 0.5)
            if time > info["duration"]:
                sys.exit(f"{item!r} falls after the end of the video ({info['duration']:.2f}s).")
            if source in SOUNDS:
                lead, path = write_sound(source, f"{tmp}/{n}.wav"), f"{tmp}/{n}.wav"
            elif Path(source).exists():
                lead, path = 0.0, source
            else:
                sys.exit(f"{source!r} is neither a known sound nor a file.")
            begin = time - lead  # The peak, not the start, must land on the requested time.
            trim = f"atrim=start={-begin:.4f},asetpts=PTS-STARTPTS," if begin < 0 else ""
            inputs += ["-i", path]
            graph.append(f"[{n + 1}:a]{trim}aresample=48000,aformat=channel_layouts=stereo,volume={level},"
                         f"adelay={max(0, round(begin * 1000))}:all=1[s{n}]")
            labels.append(f"[s{n}]")
        if info["audio"]:
            graph.append(f"[0:a]aresample=48000:async=1:first_pts=0,{'pan=stereo|c0=c0|c1=c0' if info['mono'] else 'aformat=channel_layouts=stereo'},apad[base]")
        else:
            graph.append("anullsrc=r=48000:cl=stereo[base]")
        graph.append(f"[base]{''.join(labels)}amix=inputs={len(labels) + 1}:duration=first:normalize=0,alimiter=limit=0.95:level=0[a]")
        ffmpeg(*inputs, "-filter_complex", ";".join(graph), "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
               "-t", info["duration"], "-movflags", "+faststart", args.output)
    print(args.output)


def cmd_beats(args) -> None:
    result = find_beats(args.input)
    if args.output:
        Path(args.output).write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(f"{result['bpm']} BPM, first beat at {result['beats'][0]}s, {len(result['beats'])} beats. "
          f"Grid strength {result['strength']}{' (weak: check by ear)' if result['strength'] < 3 else ''}")


def beat_plan(durations: list, starts: list, beats: list, pattern: list) -> list:
    """One segment per clip, each lasting the next number of beats in the pattern."""
    plan, position = [], 0
    for n, (length, start) in enumerate(zip(durations, starts)):
        count = pattern[n % len(pattern)]
        if position + count >= len(beats):
            break
        wanted = beats[position + count] - beats[position]
        while count > 1 and wanted > length:
            count -= 1
            wanted = beats[position + count] - beats[position]
        if wanted > length:
            continue
        begin = min(max(start if start is not None else (length - wanted) / 2, 0), length - wanted)
        plan.append((n, round(begin, 3), round(begin + wanted, 3)))
        position += count
    return plan


def cmd_pace(args) -> None:
    beats = find_beats(args.music)["beats"]
    names, starts = [], []
    for item in args.clips:
        match = re.fullmatch(r"(.+)@([\d.]+)", item)
        names.append(match[1] if match and not Path(item).exists() else item)
        starts.append(float(match[2]) if match and not Path(item).exists() else None)
    durations = [probe(n)["duration"] for n in names]
    pattern = [int(p) for p in args.pattern.split(",")]
    if min(pattern) < 1:
        sys.exit("The pattern is a list of whole beats, such as 4,2,1,1.")
    segments = [{"file": str(full(names[n])), "start": a, "end": b} for n, a, b in beat_plan(durations, starts, beats, pattern)]
    if not segments:
        sys.exit("No clip is long enough for one beat of this music.")
    Path(args.output).write_text(json.dumps({"music_start": beats[0], "segments": segments}, indent=2, ensure_ascii=False), encoding="utf-8")
    skipped = len(names) - len(segments)
    print(f"{args.output}: {len(segments)} segments, {sum(s['end'] - s['start'] for s in segments):.1f}s. Trim {beats[0]}s from the start of the music."
          + (f" {skipped} clips left out (too short, or the music ended)." if skipped else ""))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="built-in sounds and their use").set_defaults(func=cmd_list)
    p = sub.add_parser("make", help="save one built-in sound as WAV")
    p.add_argument("name")
    p.add_argument("-o", "--output", required=True)
    p.set_defaults(func=cmd_make)
    p = sub.add_parser("add", help="place sounds on a video")
    p.add_argument("input")
    p.add_argument("--sfx", action="append", required=True, help="name@time[:level]; name is built in or a file; level 0.5 by default, 1 is twice as strong; repeatable")
    p.add_argument("-o", "--output", required=True)
    p.set_defaults(func=cmd_add)
    p = sub.add_parser("beats", help="tempo and beat times of a track")
    p.add_argument("input")
    p.add_argument("-o", "--output", help="JSON file")
    p.set_defaults(func=cmd_beats)
    p = sub.add_parser("pace", help="write a cut plan whose cuts fall on the beat")
    p.add_argument("clips", nargs="+", help="clips in order; add @seconds to choose where a clip starts")
    p.add_argument("--music", required=True)
    p.add_argument("--pattern", default="4,2,2,1,1,2", help="beats per shot, repeated")
    p.add_argument("-o", "--output", required=True)
    p.set_defaults(func=cmd_pace)
    args = parser.parse_args()
    if getattr(args, "output", None):
        guard(args.output, [v for v in (getattr(args, "input", None), getattr(args, "music", None)) if v])
    args.func(args)


if __name__ == "__main__":
    main()
