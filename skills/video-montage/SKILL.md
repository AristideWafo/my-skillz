---
name: video-montage
description: Edit real footage into YouTube vlogs, talking-head videos, TikToks, Reels, and Shorts with FFmpeg - review rushes, plan the story, cut silences and bad takes, reframe to vertical, add word-by-word captions, mix music, and export. Use whenever the user has video files to edit, cut, caption, shorten, or repurpose (montage, vlog, rushes, sous-titres). Use the video-effects skill for stylised transitions and visual effects.
---

# Video Montage

Turn raw footage into a video people keep watching. Cutting is mechanical; choosing what stays is the job. Spend the effort on the plan, and let the script do the cutting.

`scripts/montage.py` needs Python 3.9+ and FFmpeg only. Run `python3 <skill>/scripts/montage.py doctor` first. If a filter is missing on macOS, install a fuller FFmpeg build.

## Workflow

1. **Look at the material.** `probe` every file, then make a `sheet` for each and open it. The sheet is the only way to judge footage without speech, framing, and light. Never describe a shot you have not looked at.
2. **Transcribe** speech with word timestamps, using the transcription tool that is installed. With Whisper: `whisper rush.mp4 --model turbo --language fr --word_timestamps True --output_format json`. If there is none, say so and ask before installing one: it downloads a model.
3. **Plan before cutting.** Show the user a short table: order, source and timecodes, what happens, why it stays, plus two or three opening options. Wait for approval, because a re-edit costs them more than a reply. Skip the wait when they asked for a direct result, and state the choices made.
4. **Cut.** `silences` drafts a plan for talking-head footage. Edit that JSON by hand to drop repeated takes and reorder, then run `cut --preview` and check it. Once approved, `cut` again without `--preview`: that file is the one to finish.
5. **Style only where it helps.** Punch-ins, text, and transitions come after the cut works without them.
6. **Caption the cut.** Rush timestamps are wrong once anything has moved. With one source, `captions --plan` moves them for you. With several, transcribe the cut version again. Fix names and technical terms in the JSON before rendering.
7. **Finish** with captions, music, and loudness, then verify.

Keep originals untouched and write everything to a separate folder.

## Commands

```bash
M=<skill>/scripts/montage.py
python3 $M probe rushes/*.mp4
python3 $M sheet rushes/a.mp4 -o work/a.png
python3 $M silences rushes/a.mp4 -o work/plan.json --noise -35 --min-silence 0.5
python3 $M cut work/plan.json -o work/preview.mp4 --format tiktok --preview   # to check, never to export
python3 $M cut work/plan.json -o work/cut.mp4 --format tiktok
python3 $M captions work/words.json --plan work/plan.json -o work/captions.ass --format tiktok --upper
python3 $M finish work/cut.mp4 -o exports/final.mp4 --captions work/captions.ass --music music/bed.mp3
python3 $M check exports/final.mp4 --captions work/captions.ass
```

A plan is `{"segments": [{"file", "start", "end", "zoom", "focus_x", "focus_y"}]}`. Times are in seconds and paths are relative to the plan. `zoom` (1 to 1.3) and `focus_x`/`focus_y` (0 to 1, where the subject is) are optional.

- **A transition between two segments:** add `"overlap": 0.35` to the segment before it. `cut` then writes one file per part, to join with the video-effects skill and `--duration 0.35`. `captions --plan` with the same plan stays in sync. Leave that much silence on both sides.
- **Vertical from horizontal:** read the face position from the sheet and set `focus_x` for each segment. The centre crop cuts people who sit to one side.
- **Hiding a jump cut:** alternate `zoom` 1 and 1.12 between neighbouring segments.
- **Captions:** use the same `--format` for `cut` and `captions`. `--style` chooses `bold` (word highlighted), `single` (one or two small words), `mono` (technical capitals), or `accent` (words marked `"accent": true` in the JSON become large and coloured). `--upper`, `--size`, `--y`, `--font`, and `--highlight` refine it. Use `--after 3.2` when an animated title already shows the first words. For vertical video, start with `--upper` and a heavy font (`fc-list : family` shows what is installed).
- **"A cut goes through" warning:** transcription times are often 0.1 to 0.3 s off. If the boundary came from `silences`, the audio is the better witness and nothing needs changing. If you typed the boundary yourself, move it into the nearest silence.
- **No speech:** `sound.py pace` in the video-effects skill writes a plan whose cuts fall on the beat.
- **Silence threshold:** `-35` suits a quiet room. If a noisy clip yields one long segment, raise it towards `-25`. If words are clipped, lower it or raise `--pad`.

## No slop

Read [references/no-slop.md](references/no-slop.md) before writing a script or a plan. The short version:

- Build on something only this person has: a fact, a number, a failure, a real screen. If the footage has none, ask for it rather than hiding the hole under effects.
- Never invent a figure, quote, result, or testimony, and never make the speaker say something else by cutting.
- Remove announcements, empty superlatives, and conclusions that repeat.
- Set the style budget in the plan: one signature transition, two or three effects, one accent colour, two typefaces, each effect with its reason.
- Say no to a request that adds noise, once and with a reason, then follow the user's choice. When they asked for direct delivery, hold the budget, deliver, and say what more is possible.

## Editing judgement

- **The opening** shows the result, the problem, or the tension at once. Greetings and logos come later or never.
- **Every segment** must inform, advance the story, or make people feel something. If it does none, cut it, even if it was hard to film.
- **Pace** comes from contrast. Tighten the talking, then let a strong image or a reaction breathe. Removing every pause makes a person sound robotic.
- **Cut on** movement, the end of a thought, or sound. Let audio lead the picture when changing scene.
- **The ending** pays off the opening. Stop when it is delivered.

Read [references/formats.md](references/formats.md) for the structure and settings of a vlog, a demo, or a short, and when turning a long video into shorts. Read [references/troubleshooting.md](references/troubleshooting.md) for phone footage, sync, colour, or sound problems.

## Rights and people

Use music and clips the user has rights to; a platform's trending sound is best added in its app. Point out faces of bystanders, screens, and badges that show private or employer data before export.

## Validation and done

The edit is done when:

- `probe` shows the expected size, duration, and audio, and `check` reports nothing unexplained;
- a `sheet` of the **final file** has been opened, with captions readable, on-screen, and off the face;
- each join was checked for clipped words, with no unexplained warning from `captions --plan`;
- the first three seconds make sense without sound;
- the style budget was held, and every remaining effect has a reason.

Report the file, its duration, what was removed, and what was not checked. You can see frames but not hear the mix, so ask the user to listen to it once.
