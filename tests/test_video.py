#!/usr/bin/env python3
"""Tests for the video skills. Rendering tests are skipped when FFmpeg is absent."""

from __future__ import annotations

import argparse
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MONTAGE = ROOT / "skills" / "video-montage" / "scripts" / "montage.py"
EFFECTS = ROOT / "skills" / "video-effects" / "scripts" / "effects.py"
TRANSITIONS = EFFECTS.with_name("transitions.py")
sys.path[:0] = [str(MONTAGE.parent), str(EFFECTS.parent)]

import effects  # noqa: E402
import montage  # noqa: E402
import openverse  # noqa: E402
import sound  # noqa: E402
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

    def test_transition_overlap_shifts_later_words(self) -> None:
        words = [{"word": "a", "start": 0.1, "end": 0.4}, {"word": "b", "start": 5.5, "end": 5.9}]
        moved, _ = montage.remap_words(words, [(0, 2, True, 0.5), (5, 6, True, 0)])
        self.assertEqual([w["start"] for w in moved], [0.1, 2.0])

    def test_zoom_change_inside_a_take_is_silent(self) -> None:
        moved, clipped = montage.remap_words([{"word": "et", "start": 1.9, "end": 2.1}], [(0, 2, True), (2, 3, True)])
        self.assertEqual((len(moved), clipped), (1, []))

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


    def test_flash_detection(self) -> None:
        calm = [50.0] * 30 + [200.0] * 2 + [50.0] * 60
        strobe = ([50.0] * 3 + [200.0] * 3) * 10
        self.assertEqual(montage.flashes(calm, 30), [])
        self.assertTrue(montage.flashes(strobe, 30))

    def test_accent_word_stands_alone(self) -> None:
        words = [{"word": w, "start": i * 0.3, "end": i * 0.3 + 0.3, **({"accent": True} if w == "temps" else {})}
                 for i, w in enumerate("tu perds du temps ici".split())]
        lines = [x for x in montage.build_quiet_ass(words, "tiktok", "Arial", "D40000", 3, 1, "accent").splitlines() if x.startswith("Dialogue")]
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[1].endswith("}temps"))


class SoundLogicTests(unittest.TestCase):
    def test_sounds_are_short_and_never_clip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for name in sound.SOUNDS:
                path = Path(tmp, f"{name}.wav")
                lead = sound.write_sound(name, path)
                self.assertGreater(path.stat().st_size, 1000, name)
                self.assertTrue(0 <= lead < 2, name)

    def test_plan_follows_the_beats(self) -> None:
        beats = [0.5 * i for i in range(20)]
        plan = sound.beat_plan([5, 5, 0.6, 0.2], [None, 1.0, None, None], beats, [4, 2])
        self.assertEqual([round(b - a, 3) for _, a, b in plan], [2.0, 1.0, 0.5])
        self.assertEqual(plan[1][1], 1.0)

    def test_openverse_download_keeps_credits(self) -> None:
        identifier = "12345678-1234-1234-1234-123456789012"
        item = {"url": "https://files.test/a.mp3", "title": "../Whoosh / fast", "attribution": "\"Whoosh\" by Ana, CC BY 4.0.",
                "foreign_landing_url": "https://files.test/a"}
        answers = {f"{openverse.API}/audio/{identifier}/": (json.dumps(item).encode(), "application/json"),
                   item["url"]: (b"sound", "audio/mpeg")}
        original, openverse.fetch = openverse.fetch, lambda url, limit=0: answers[url]
        try:
            with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
                for _ in range(2):
                    openverse.cmd_get(argparse.Namespace(output=tmp, ids=[identifier], kind="audio"))
                self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["CREDITS.md", "whoosh-fast-12345678.mp3"])
                self.assertEqual(Path(tmp, "CREDITS.md").read_text().count("by Ana"), 1)
        finally:
            openverse.fetch = original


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
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=40x80,format=rgba", "-frames:v", "1", str(self.dir / "c.png")],
                       check=True)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def call(self, script: Path, *args: str) -> dict:
        result = subprocess.run([sys.executable, str(script), *args], cwd=self.dir, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, f"{args}\n{result.stdout}{result.stderr}")
        return montage.probe(self.dir / "out.mp4")

    def test_every_custom_transition_keeps_timing(self) -> None:
        for name in [*transitions.RECIPES, *transitions.LUMA]:
            with self.subTest(name):
                matte = ["--matte", "b.mp4"] if transitions.RECIPES.get(name, ("",))[0] == "subject" else []
                info = self.call(TRANSITIONS, "join", "a.mp4", "b.mp4", "-o", "out.mp4", "--name", name, "--duration", "0.4", *matte)
                self.assertAlmostEqual(info["duration"], 2.6, delta=0.08)
                self.assertTrue(info["audio"])

    def test_effects_render(self) -> None:
        for args, duration in (
            (["glitch", "a.mp4", "--at", "0.2-0.6"], 1.5), (["freeze", "a.mp4", "--at", "0.7", "--hold", "1", "--text", "L'IA : 100%"], 2.5),
            (["ramp", "a.mp4", "--start", "0.3", "--end", "1.2", "--speed", "3"], None), (["punch", "a.mp4", "--beats", "0.5"], 1.5),
            (["datamosh", "a.mp4", "b.mp4", "--recover", "0.5"], 2.97), (["datamosh", "a.mp4", "b.mp4", "--cut-a", "1"], 2.47), (["pip", "a.mp4", "b.mp4"], 1.5),
            (["clones", "a.mp4", "b.mp4"], 1.5), (["text-behind", "a.mp4", "--matte", "b.mp4", "--text", "IA"], 1.5),
            (["bloom", "a.mp4", "--at", "0.5"], 1.5), (["ghost", "a.mp4", "--gap", "0.1"], 1.5), (["thirds", "a.mp4"], 1.5),
            (["grade", "a.mp4", "--look", "moody"], 1.5), (["glow", "a.mp4", "--matte", "b.mp4", "--at", "0.4,0.9"], 1.5),
            (["pop", "a.mp4", "--cutout", "c.png", "--place", "0.5,0.5,0.3@0.4"], 1.5),
        ):
            with self.subTest(args[0]):
                info = self.call(EFFECTS, *args, "-o", "out.mp4")
                if duration:
                    self.assertAlmostEqual(info["duration"], duration, delta=0.1)

    def test_titles_and_layouts_render(self) -> None:
        titles, layouts = EFFECTS.with_name("titles.py"), EFFECTS.with_name("layouts.py")
        for script, args in (
            (titles, ["stack", "a.mp4", "--line", "thin:L'été@0", "--line", "accent:100% {vrai}@0.4"]),
            (titles, ["swap", "a.mp4", "--word", "UN@0", "--word", "DEUX@0.5", "--matte", "b.mp4"]),
            (titles, ["letters", "a.mp4", "--text", "PARIS|VLOG"]), (titles, ["wide", "a.mp4", "--text", "AGENT|SETUP", "--details", "A,B,C"]),
            (titles, ["highlight", "a.mp4", "--text", "Comment|faire"]), (titles, ["hud", "a.mp4", "--right", "IA", "--blink"]),
            (layouts, ["card", "a.mp4", "--title", "Un|deux", "--step", "Brut@0", "--step", "Son@1", "--size", "360x640"]),
            (layouts, ["card", "a.mp4", "--compare", "b.mp4", "--labels", "AVANT,APRES", "--style", "blueprint", "--size", "360x640"]),
            (layouts, ["screen", "a.mp4", "b.mp4", "--start", "0.3", "--caption", "l'écran@0.4"]),
            (layouts, ["wall", "a.mp4", "b.mp4", "--every", "0.1"]),
        ):
            with self.subTest(args[0]):
                info = self.call(script, *args, "-o", "out.mp4")
                self.assertAlmostEqual(info["duration"], 1.5, delta=0.1)
                self.assertTrue(info["audio"])

    def test_sounds_land_on_the_video(self) -> None:
        info = self.call(EFFECTS.with_name("sound.py"), "add", "b.mp4", "--sfx", "pop@0.5", "--sfx", "whoosh@0.1:0.8", "-o", "out.mp4")
        self.assertTrue(info["audio"])
        self.assertAlmostEqual(info["duration"], 1.5, delta=0.1)

    def test_study_writes_its_report(self) -> None:
        subprocess.run([sys.executable, str(EFFECTS.with_name("study.py")), "a.mp4", "-o", "study", "--around", "0.5"], cwd=self.dir, check=True,
                       capture_output=True)
        self.assertTrue(all((self.dir / "study" / n).exists() for n in ("report.json", "shots.png", "around-0.5.png")))

    def test_check_reports_faults(self) -> None:
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=320x180:r=30:d=3", "-pix_fmt", "yuv420p", str(self.dir / "k.mp4")],
                       check=True)
        out = subprocess.run([sys.executable, str(MONTAGE), "check", "k.mp4"], cwd=self.dir, capture_output=True, text=True).stdout
        self.assertIn("still picture", out)
        self.assertIn("no sound track", out)

    def frame_colour(self, name: str, time: float) -> list:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(time), "-i", str(self.dir / name), "-frames:v", "1",
                              "-vf", "scale=1:1,format=yuv444p", "-f", "rawvideo", "-"], capture_output=True).stdout
        return list(raw)

    def test_colours_survive_rgb_processing(self) -> None:
        for name, colour in (("c1", "0x3060C0"), ("c2", "0x40A050")):
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color={colour}:s=320x180:r=30:d=1.5", "-vf",
                            "scale=out_color_matrix=bt709,format=yuv420p", "-colorspace", "bt709", "-color_primaries",
                            "bt709", "-color_trc", "bt709", str(self.dir / f"{name}.mp4")], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=320x180", "-frames:v", "1", str(self.dir / "black.png")],
                       check=True)
        first, second = self.frame_colour("c1.mp4", 0.5), self.frame_colour("c2.mp4", 0.5)
        for name in ("ink", "flash", "burn", "glitch", "cube-left", "whip-left", "x-fade", "silhouette", "cutout"):
            with self.subTest(name):
                self.call(TRANSITIONS, "join", "c1.mp4", "c2.mp4", "-o", "out.mp4", "--name", name, "--matte", "black.png")
                times = ((0.5, first), (2.2, second))
                if name in ("ink", "whip-left", "cube-left", "silhouette", "cutout"):  # First frame of the transition.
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

    def test_windowed_blends_keep_every_frame(self) -> None:
        for name in ("ghost", "echo"):
            self.call(EFFECTS, name, "a.mp4", "--at", "0.5-0.8", "-o", "out.mp4")
            count = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v", "-show_entries", "stream=nb_read_frames", "-of",
                                    "csv=p=0", str(self.dir / "out.mp4")], capture_output=True, text=True).stdout.strip().strip(",")
            self.assertEqual(count, "45", name)

    def test_plan_with_a_transition_gives_parts(self) -> None:
        plan = {"segments": [{"file": "a.mp4", "start": 0, "end": 1, "overlap": 0.3}, {"file": "b.mp4", "start": 0, "end": 1}]}
        (self.dir / "plan.json").write_text(json.dumps(plan))
        subprocess.run([sys.executable, str(MONTAGE), "cut", "plan.json", "-o", "p.mp4", "--preview"], cwd=self.dir, check=True, capture_output=True)
        info = self.call(TRANSITIONS, "join", "p-1.mp4", "p-2.mp4", "-o", "out.mp4", "--name", "x-fade", "--duration", "0.3")
        self.assertAlmostEqual(info["duration"], 1.7, delta=0.05)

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
