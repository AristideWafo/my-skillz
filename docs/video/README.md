# Video guide

Two skills turn raw footage into YouTube videos and vertical shorts, from Claude Code or Codex. You describe what you want; the agent plans, runs the scripts, and checks the result.

- [`video-montage`](../../skills/video-montage/SKILL.md): story, cuts, vertical framing, captions, music, export.
- [`video-effects`](../../skills/video-effects/SKILL.md): transitions, titles, layouts, effects, sound design.

## Start

1. Install [FFmpeg](https://ffmpeg.org) and Python 3.9 or later. On macOS use `brew install ffmpeg-full`, then follow the path instructions Homebrew prints: the plain formula can lack the text filters.
2. Install the skills: see [Installing or using](../../README.md#installing-or-using).
3. Check the machine:

   ```bash
   python3 skills/video-montage/scripts/montage.py doctor
   python3 skills/video-effects/scripts/effects.py doctor
   python3 skills/video-effects/scripts/titles.py fonts
   ```

4. Put your files in a project folder: `rushes/`, `screens/`, `music/`, `sounds/`, `exports/`.

Then ask, for example:

- "Look at `rushes/`, propose a cut plan for a 45-second TikTok, and wait for my answer."
- "Put `screens/demo.mp4` in front of me when I say *look at this*."
- "Study this reference and tell me which two techniques would suit my video."

## The path of a video

| Step | Tool | Result |
|---|---|---|
| 1. Look and transcribe | `montage.py sheet`, Whisper | contact sheets, words with times |
| 2. Decide | [no-slop.md](../../skills/video-montage/references/no-slop.md), [styles.md](../../skills/video-effects/references/styles.md) | a plan with one style and a budget |
| 3. Cut | `montage.py silences`, `cut` | the video, without effects |
| 4. Dress | `titles.py`, `layouts.py`, `effects.py`, `transitions.py` | a few effects, each with a reason |
| 5. Caption | `montage.py captions`, `finish` | captions, music, loudness |
| 6. Sound | Openverse, `real-sfx`, `earshot`: see [sound.md](../../skills/video-effects/references/sound.md) | sounds on the exact frame, credits |
| 7. Check | `montage.py check`, then your eyes and ears | a file ready to publish |

## Where to find what

```text
skills/video-montage/
├── SKILL.md                     workflow and commands
├── scripts/montage.py           inspect, cut, caption, mix, check
└── references/
    ├── no-slop.md               what to refuse, and the style budget
    ├── formats.md               vlog, demo, short: structure and settings
    └── troubleshooting.md       phone footage, sound, captions
skills/video-effects/
├── SKILL.md                     choosing an effect, all commands
├── scripts/                     one script per family, see below
└── references/
    ├── styles.md                ten short videos studied, and how to rebuild their techniques
    ├── sound.md                 Whisper, Openverse, real-sfx, earshot, cutting on the beat
    └── techniques.md            what must be filmed, mattes, adding a technique
```

## Gallery

Every picture below was made by these scripts from generated shapes.

### Transitions: `transitions.py`

| | | |
|---|---|---|
| ![whip](previews/transition-whip-right.gif)<br>`whip-right` | ![zoom](previews/transition-zoom-in.gif)<br>`zoom-in` | ![spin](previews/transition-spin.gif)<br>`spin` |
| ![grid](previews/transition-grid.gif)<br>`grid` | ![frame zoom](previews/transition-frame-zoom.gif)<br>`frame-zoom` | ![bands](previews/transition-bands.gif)<br>`bands` |
| ![half flash](previews/transition-half-flash.gif)<br>`half-flash` | ![silhouette](previews/transition-silhouette.gif)<br>`silhouette` | ![cutout](previews/transition-cutout.gif)<br>`cutout` |
| ![cube](previews/transition-cube-left.gif)<br>`cube-left` | ![flip](previews/transition-flip.gif)<br>`flip` | ![burn](previews/transition-burn.gif)<br>`burn` |
| ![ink](previews/transition-ink.gif)<br>`ink` | ![glitch](previews/transition-glitch.gif)<br>`glitch` | over 100 in total:<br>`transitions.py list` |

### Titles: `titles.py`

| | | |
|---|---|---|
| ![stack](previews/title-stack.gif)<br>`stack` | ![wide](previews/title-wide.gif)<br>`wide` | ![highlight](previews/title-highlight.gif)<br>`highlight` |
| ![swap](previews/title-swap.gif)<br>`swap` | ![letters](previews/title-letters.gif)<br>`letters` | |

### Layouts: `layouts.py`

| | | |
|---|---|---|
| ![screen](previews/layout-screen.gif)<br>`screen` | ![card](previews/layout-card.gif)<br>`card` with `--step` | ![compare](previews/layout-compare.gif)<br>`card` with `--compare` |
| ![wall](previews/layout-wall.gif)<br>`wall` | | |

### Effects: `effects.py`

| | | |
|---|---|---|
| ![datamosh](previews/effect-datamosh.gif)<br>`datamosh` | ![text behind](previews/effect-text-behind.gif)<br>`text-behind` | ![clones](previews/effect-clones.gif)<br>`clones` |
| ![glow](previews/effect-glow.gif)<br>`glow` | ![pop](previews/effect-pop.gif)<br>`pop` | ![bloom](previews/effect-bloom.gif)<br>`bloom` |
| ![freeze](previews/effect-freeze.gif)<br>`freeze` | ![ghost](previews/effect-ghost.gif)<br>`ghost` | |

Colour looks, with `effects.py grade --look`:

![colour looks](previews/effect-grade.jpg)

## Adding a reference

```bash
python3 skills/video-effects/scripts/study.py reference.mp4 -o study --around 3.5
```

Write what you learn in `references/styles.md`. Do not commit the videos of other creators: this repository is public, and they belong to them. `/references-video/` is ignored by Git, so you can keep local copies there.
