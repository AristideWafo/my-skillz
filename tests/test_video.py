#!/usr/bin/env python3
"""Tests for the video skills. Rendering tests are skipped when FFmpeg is absent."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MONTAGE = ROOT / "skills" / "video-montage" / "scripts" / "montage.py"
EFFECTS = ROOT / "skills" / "video-effects" / "scripts" / "effects.py"
TRANSITIONS = EFFECTS.with_name("transitions.py")
sys.path[:0] = [str(MONTAGE.parent), str(EFFECTS.parent)]

import effects  # noqa: E402
import montage  # noqa: E402
import transitions  # noqa: E402


class MontageLogicTests(unittest.TestCase):
    def test_silences_become_padded_segments(self) -> None:
        log = "silence_start: 1.0\nsilence_end: 2.0 | x\nsilence_start: 3.0\n"
        silences = montage.parse_silences(log, 4.0)
        self.assertEqual(silences, [(1.0, 2.0), (3.0, 4.0)])
        self.assertEqual(montage.keep_segments(silences, 4.0, 0.1, 0.2), [[0.0, 1.1], [1.9, 3.1]])

    def test_words_follow_the_cut(self) -> None:
        words = [{"word": w, "start": t, "end": t + 0.4} for w, t in (("a", 0.0), ("b", 5.0), ("c", 9.0))]
        moved, clipped = montage.remap_words(words, [(9, 10, True), (0, 1, False), (4.5, 6, True)])
        self.assertEqual([(w["word"], w["start"]) for w in moved], [("c", 0.0), ("b", 2.5)])
        self.assertEqual(clipped, [])

    def test_word_crossing_a_cut_is_kept_and_reported(self) -> None:
        moved, clipped = montage.remap_words([{"word": "We", "start": 20.5, "end": 20.672}], [(20.607, 22, True)])
        self.assertEqual([w["word"] for w in moved], ["We"])
        self.assertEqual(clipped, [("We", 20.5)])

    def test_no_lone_last_word(self) -> None:
        words = [{"word": w, "start": i * 0.3, "end": i * 0.3 + 0.3} for i, w in enumerate("for one simple reason.".split())]
        self.assertEqual([len(g) for g in montage.group_words(words, 3)], [2, 2])

    def test_silence_times_in_scientific_notation(self) -> None:
        self.assertEqual(montage.parse_silences("silence_start: 2.08e-05\nsilence_end: 3\n", 5)[0][1], 3.0)

    def test_captions_never_overlap_and_escape_tags(self) -> None:
        words = [{"word": w, "start": i * 0.3, "end": i * 0.3 + 0.3} for i, w in enumerate("un {deux} trois quatre".split())]
        events = [line.split(",") for line in montage.build_ass(words, "tiktok", "Arial", "FFD400", 3).splitlines()
                  if line.startswith("Dialogue")]
        self.assertEqual(len(events), 4)
        self.assertIn("(deux)", events[0][-1])
        for before, after in zip(events, events[1:]):
            self.assertLessEqual(before[2], after[1])


class EffectsLogicTests(unittest.TestCase):
    def test_atempo_stays_within_filter_limits(self) -> None:
        for speed in (0.2, 1.0, 7.0):
            factors = [float(x.split("=")[1]) for x in effects.atempo(speed).split(",")]
            self.assertTrue(all(0.5 <= f <= 2 for f in factors))

    def test_match_never_leaves_the_frame(self) -> None:
        scale, x, y = effects.match_transform([800, 100, 200, 200], [100, 300, 100, 100], 1280, 720)
        self.assertEqual(scale, 2.0)
        self.assertTrue(0 <= x <= 1280 and 0 <= y <= 720)

    def test_luma_patterns_cover_the_full_range(self) -> None:
        for name in transitions.LUMA:
            values = transitions.equalise(transitions.luma_values(name, 160, 90))
            self.assertEqual(len(values), 160 * 90, name)
            self.assertGreater(max(values) - min(values), 200, name)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg is not installed")
class RenderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.dir = Path(self.temporary.name, "it's a [dir]")  # Characters FFmpeg filters treat specially.
        self.dir.mkdir()
        for name, source in (("a", "testsrc2"), ("b", "smptebars")):
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"{source}=s=320x180:r=30:d=1.5",
                            *(["-f", "lavfi", "-i", "sine=d=1.5"] if name == "a" else []),
                            "-pix_fmt", "yuv420p", str(self.dir / f"{name}.mp4")], check=True)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def call(self, script: Path, *args: str) -> dict:
        result = subprocess.run([sys.executable, str(script), *args], cwd=self.dir, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, f"{args}\n{result.stdout}{result.stderr}")
        return montage.probe(self.dir / "out.mp4")

    def test_every_custom_transition_keeps_timing(self) -> None:
        for name in [*transitions.RECIPES, *transitions.LUMA]:
            with self.subTest(name):
                info = self.call(TRANSITIONS, "join", "a.mp4", "b.mp4", "-o", "out.mp4", "--name", name, "--duration", "0.4")
                self.assertAlmostEqual(info["duration"], 2.6, delta=0.08)
                self.assertTrue(info["audio"])

    def test_effects_render(self) -> None:
        for args, duration in (
            (["glitch", "a.mp4", "--at", "0.2-0.6"], 1.5), (["freeze", "a.mp4", "--at", "0.7", "--hold", "1", "--text", "L'IA : 100%"], 2.5),
            (["ramp", "a.mp4", "--start", "0.3", "--end", "1.2", "--speed", "3"], None), (["punch", "a.mp4", "--beats", "0.5"], 1.5),
            (["datamosh", "a.mp4", "b.mp4", "--recover", "0.5"], 2.97), (["datamosh", "a.mp4", "b.mp4", "--cut-a", "1"], 2.47), (["pip", "a.mp4", "b.mp4"], 1.5),
            (["clones", "a.mp4", "b.mp4"], 1.5), (["text-behind", "a.mp4", "--matte", "b.mp4", "--text", "IA"], 1.5),
        ):
            with self.subTest(args[0]):
                info = self.call(EFFECTS, *args, "-o", "out.mp4")
                if duration:
                    self.assertAlmostEqual(info["duration"], duration, delta=0.1)

    def frame_colour(self, name: str, time: float) -> list:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(time), "-i", str(self.dir / name), "-frames:v", "1",
                              "-vf", "scale=1:1,format=yuv444p", "-f", "rawvideo", "-"], capture_output=True).stdout
        return list(raw)

    def test_colours_survive_rgb_processing(self) -> None:
        for name, colour in (("c1", "0x3060C0"), ("c2", "0x40A050")):
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color={colour}:s=320x180:r=30:d=1.5", "-vf",
                            "scale=out_color_matrix=bt709,format=yuv420p", "-colorspace", "bt709", "-color_primaries",
                            "bt709", "-color_trc", "bt709", str(self.dir / f"{name}.mp4")], check=True)
        first, second = self.frame_colour("c1.mp4", 0.5), self.frame_colour("c2.mp4", 0.5)
        for name in ("ink", "flash", "burn", "glitch", "cube-left", "whip-left", "x-fade"):
            with self.subTest(name):
                self.call(TRANSITIONS, "join", "c1.mp4", "c2.mp4", "-o", "out.mp4", "--name", name)
                times = ((0.5, first), (2.2, second))
                if name in ("ink", "whip-left", "cube-left"):  # First frame of the transition.
                    times += ((1.01, first),)
                for time, expected in times:
                    for got, want in zip(self.frame_colour("out.mp4", time), expected):
                        self.assertAlmostEqual(got, want, delta=3)
        for args in (["glitch", "c1.mp4", "--at", "1-1.2"], ["trails", "c1.mp4", "--at", "1-1.2"], ["mirror", "c1.mp4"],
                     ["punch", "c1.mp4", "--beats", "1"], ["freeze", "c1.mp4", "--at", "0.3"],
                     ["split", "c1.mp4", "c1.mp4", "--gap", "0"], ["clones", "c1.mp4", "c1.mp4"]):
            with self.subTest(args[0]):
                self.call(EFFECTS, *args, "-o", "out.mp4")
                for got, want in zip(self.frame_colour("out.mp4", 0.5), first):
                    self.assertAlmostEqual(got, want, delta=3)

    def test_many_cuts_do_not_drift(self) -> None:
        plan = {"segments": [{"file": "a.mp4", "start": 0.1, "end": 0.417}] * 30}
        (self.dir / "plan.json").write_text(json.dumps(plan))
        info = self.call(MONTAGE, "cut", "plan.json", "-o", "out.mp4", "--preview")
        self.assertAlmostEqual(info["duration"], 30 * 0.317, delta=0.05)
        self.assertFalse(info["variable_fps"])

    def test_still_stretch_of_a_screen_recording(self) -> None:
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=4", "-f", "lavfi", "-i",
                        "sine=d=4", "-vf", "select='lt(t,1)+gt(t,3.5)'", "-fps_mode", "vfr", str(self.dir / "v.mp4")],
                       check=True)
        (self.dir / "plan.json").write_text(json.dumps({"segments": [{"file": "v.mp4", "start": 1.5, "end": 2.5}]}))
        info = self.call(MONTAGE, "cut", "plan.json", "-o", "out.mp4", "--preview")
        self.assertAlmostEqual(info["duration"], 1.0, delta=0.05)
        info = self.call(EFFECTS, "freeze", "v.mp4", "--at", "2", "--hold", "1", "-o", "out.mp4")
        self.assertAlmostEqual(info["duration"], 5.0, delta=0.1)

    def test_demo_refuses_to_overwrite_a_source(self) -> None:
        result = subprocess.run([sys.executable, str(TRANSITIONS), "demo", "a.mp4", "b.mp4", "-o", "a.mp4"], cwd=self.dir,
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("overwrite", result.stderr)

    def test_montage_pipeline(self) -> None:
        plan = {"segments": [{"file": "a.mp4", "start": 0.2, "end": 1.0}, {"file": "b.mp4", "start": 0, "end": 0.6}]}
        (self.dir / "plan.json").write_text(json.dumps(plan))
        (self.dir / "words.json").write_text(json.dumps([{"word": "Salut", "start": 0.3, "end": 0.8}]))
        self.call(MONTAGE, "cut", "plan.json", "-o", "out.mp4", "--format", "tiktok", "--preview")
        self.call(MONTAGE, "captions", "words.json", "--plan", "plan.json", "--source", "a.mp4", "-o", "c.ass")
        (self.dir / "out.mp4").rename(self.dir / "cut.mp4")
        info = self.call(MONTAGE, "finish", "cut.mp4", "--captions", "c.ass", "--music", "a.mp4", "-o", "out.mp4")
        self.assertEqual((info["width"], info["height"]), (540, 960))
        self.assertAlmostEqual(info["duration"], 1.4, delta=0.1)


if __name__ == "__main__":
    unittest.main()
