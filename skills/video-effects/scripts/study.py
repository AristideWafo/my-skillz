#!/usr/bin/env python3
"""Study a reference video: cuts, pace, loudness, tempo, and frames around each cut. Standard library only."""

from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # Keeps the skill folder clean.
from effects import ffmpeg, full, probe
from sound import find_beats, onsets


def find_cuts(path, threshold: float, gap: float = 0.1) -> list:
    """Times at which the picture changes abruptly."""
    log = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path), "-an", "-vf",
                          f"scale=320:-2,select='gt(scene,{threshold})',metadata=print:file=-", "-f", "null", "-"],
                         capture_output=True, text=True, errors="replace").stdout
    cuts = []
    for time in (float(t) for t in re.findall(r"pts_time:([\d.]+)", log)):
        if not cuts or time - cuts[-1] >= gap:
            cuts.append(round(time, 3))
    return cuts


def loudness(path) -> tuple:
    log = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path), "-vn", "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True, errors="replace").stderr
    level, spread = re.findall(r"I:\s+(-?[\d.]+) LUFS", log), re.findall(r"LRA:\s+([\d.]+) LU", log)
    return (float(level[-1]) if level else None), (float(spread[-1]) if spread else None)


def sheet(path, times: list, output, cols: int) -> None:
    """One picture with the frames at the given times."""
    pick = "+".join(f"gte(t,{t:.3f})*(isnan(prev_selected_t)+lt(prev_selected_t,{t:.3f}))" for t in times)
    rows = -(-len(times) // cols)
    ffmpeg("-i", path, "-vf", f"select='{pick}',scale=240:-2,drawtext=text='%{{pts\\:hms}}':x=5:y=5:fontsize=16:fontcolor=white:"
           f"box=1:boxcolor=black@0.6,tile={cols}x{rows}", "-fps_mode", "vfr", "-frames:v", 1, "-update", 1, output)
    if not Path(output).exists():
        raise SystemExit(f"No picture came out of {path} for {output}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    parser.add_argument("-o", "--output", required=True, help="folder for the report and pictures")
    parser.add_argument("--threshold", type=float, default=0.25, help="lower finds softer cuts")
    parser.add_argument("--around", type=float, action="append", default=[], help="time to examine frame by frame; repeatable")
    args = parser.parse_args()
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    info = probe(args.input)
    cuts, length = find_cuts(args.input, args.threshold), info["duration"]
    edges = [0.0, *cuts, length]
    shots = [round(b - a, 3) for a, b in zip(edges, edges[1:])]
    report = {"duration": round(length, 2), "size": f"{info['w']}x{info['h']}", "fps": info["fps"], "cuts": cuts,
              "shots": {"count": len(shots), "median": round(statistics.median(shots), 2), "shortest": min(shots), "longest": max(shots)}}
    if info["audio"]:
        report["loudness"], report["loudness_range"] = loudness(args.input)
        _, attacks = onsets(args.input)
        near = [c for c in cuts if any(abs(c - a) <= 0.06 for a in attacks)]
        # Compare with chance: many attacks would match any random time.
        chance = min(1.0, len(attacks) * 0.12 / length)
        report["attacks_per_second"] = round(len(attacks) / length, 1)
        report["cuts_on_an_attack"] = {"share": round(len(near) / len(cuts), 2) if cuts else None, "by_chance": round(chance, 2)}
        if length > 5 and attacks:
            beats = find_beats(args.input)
            report["bpm"], report["beat_strength"] = beats["bpm"], beats["strength"]
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    middles = [round((a + b) / 2, 3) for a, b in zip(edges, edges[1:])]
    if len(middles) < 12:  # Few cuts: sample the clock instead, the changes are inside the shots.
        middles = [length * (k + 0.5) / 24 for k in range(24)]
    sheet(full(args.input), middles[:64], out / "shots.png", 8)
    for time in args.around:
        first = max(0, time - 0.4)
        sheet(full(args.input), [first + k / min(info["fps"], 30) for k in range(24)], out / f"around-{time:g}.png", 8)
    print(json.dumps({k: v for k, v in report.items() if k != "cuts"}, indent=2))
    print(f"Open {out / 'shots.png'}")


if __name__ == "__main__":
    main()
