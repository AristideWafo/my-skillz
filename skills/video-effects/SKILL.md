---
name: video-effects
description: Style real footage with FFmpeg - over 100 transitions (whip, zoom, 3D, film burn, 3x3 grid, silhouette, glitch), animated titles, text behind a person, screen demos over a face, title cards, before and after, colour looks, datamosh, freeze, speed ramp, sound effects, cuts on the beat, and study of a reference video. Use whenever the user wants a transition, visual effect, animated text, sound design, a TikTok or vlog style, an Eyecandy-style technique, or to imitate the style of a video. Use the video-montage skill for story, cutting, captions, and export.
---

# Video Effects

Recreate a visual technique on the user's own footage. An effect works when it carries meaning or energy that is already in the shot, so find the reason first and the filter second.

The scripts need Python 3.9+ and FFmpeg only. Run `python3 <skill>/scripts/effects.py doctor` first.

| Script | For |
|---|---|
| `transitions.py` | joining two clips |
| `effects.py` | changing one clip: time, light, colour, camera, illusions |
| `titles.py` | animated text |
| `layouts.py` | putting videos on a page, a screen in front of a face, a wall of tiles |
| `sound.py` | placing sounds, finding beats, cutting to music |
| `openverse.py` | finding sounds and pictures that may be used |
| `study.py` | measuring a reference video |

## Workflow

1. **Name the intent:** surprise, passing time, linking two places, directing the eye, or energy on a beat. If the user sends a reference, run `study.py` on it and describe the technique in a sentence. If they want an overall style, choose from [references/styles.md](references/styles.md) and keep to one.
2. **Look at the footage.** Extract frames around the join and open them. Direction of movement, subject position, and background decide what will work.
3. **Check feasibility.** Some techniques are made while filming. Read [references/techniques.md](references/techniques.md) for clones, match cuts, text behind a person, tracking, or anything not listed below. Say so plainly when footage cannot support an effect, and tell the user what to film.
4. **Render a short extract**, open frames from the middle of the effect, and adjust.
5. **Render the final**, keeping the source untouched.

Recreate the technique, not another creator's specific shot, and do not use their footage.

## Transitions

```bash
T=<skill>/scripts/transitions.py
python3 $T list
python3 $T demo a.mp4 b.mp4 -o demo.mp4 --names whip-left,zoom-in,ink,burn
python3 $T join a.mp4 b.mp4 -o out.mp4 --name whip-left --duration 0.5 --whoosh 0.5
```

`join` overlaps the clips: the result is shorter than both by `--duration`. Output takes the size and frame rate of the first clip.

| Intent | Try | Duration |
|---|---|---|
| Same energy, new place | `whip-*`, see below for the side | 0.3-0.5 |
| Go deeper, or step back | `zoom-in`, `zoom-out` | 0.4-0.6 |
| Playful, music on the beat | `spin`, `vortex`, `impact`, `flash` | 0.3-0.6 |
| Two sides, before and after | `flip`, `cube-left`, `cube-right`, `curtain` | 0.6-0.9 |
| Memory, dream, travel | `burn`, `smoke`, `blur`, `ink` | 0.8-1.2 |
| Tech, failure, interruption | `glitch`, `static`, `negative` | 0.2-0.5 |
| Fast vlog, several details of one place | `grid`, `grid-dark`, `bands`, `half-flash` | 0.3-0.8 |
| Opening a new scene like a picture | `frame-zoom`, `whiteout` | 0.3-0.5 |
| Announcing the next subject | `silhouette`, `cutout`, with `--matte` of clip B | 0.5-0.8 |
| Chapter, light humour | `clock`, `brush`, `star`, `blinds`, `mosaic` | 0.6-1.0 |
| Time has passed | `x-fadeblack`, `x-dissolve` | 0.5-1.0 |

- A whip is named after the side the **picture** leaves towards. A subject walking right goes with `whip-right`: they exit right and re-enter from the left. A camera panning right pushes the picture left, so it goes with `whip-left`.
- `x-` names are FFmpeg's own transitions; the list depends on the installed version.
- `--luma image.png` turns any grey image into a wipe: dark areas change first. `--soft` sets the edge.
- When the user cannot choose, render a `demo` of four to six candidates on their clips and let them pick.
- Offer a plain cut as the default. One signature transition reused at chapter changes looks deliberate; a different one at each cut looks like a template.
- `strobe` is limited to two soft flashes. Do not stack or repeat flashing looks: more than three flashes a second can trigger seizures.

## Effects

```bash
E=<skill>/scripts/effects.py
python3 $E freeze in.mp4 -o out.mp4 --at 3.2 --hold 1.5 --text "Agent IA"
python3 $E ramp in.mp4 -o out.mp4 --start 2 --end 5 --speed 4
python3 $E focus screen.mp4 -o out.mp4 --box 200,100,640,360 --start 4 --end 9
python3 $E datamosh a.mp4 b.mp4 -o out.mp4 --cut-a 2.5 --start-b 1 --recover 1.5   # join where the two subjects overlap
```

| Goal | Commands |
|---|---|
| Explain | `freeze`, `focus` (zoom into a screen area), `pip` (round camera over a screen), `split` |
| Energy | `punch --beats`, `shake`, `ramp`, `echo`, `bloom`, `ghost` |
| Look | `grade`, `film`, `vhs`, `thirds`, `glitch`, `duotone`, `mirror`, `stopmotion`, `trails` |
| Illusion | `glow`, `pop`, `text-behind`, `clones`, `matchcut`, `datamosh`, `zoom` (through stills) |
| Camera | `stabilize`, `lock` (keep a tracked subject centred) |

Run any command with `-h` for its options. `--at 1.0-1.5` limits a look to a moment and can be repeated.

## Titles and layouts

```bash
D=<skill>/scripts
python3 $D/titles.py stack face.mp4 -o out.mp4 --line thin:Tu@0 --line bold:perds@0.2 --line "accent:du temps@0.7" --end 2
python3 $D/titles.py swap mirror.mp4 -o out.mp4 --matte matte.mp4 --word LIFE@0 --word LATELY@0.4
python3 $D/layouts.py screen face.mp4 screen.mp4 -o out.mp4 --start 9 --end 13 --caption "in this folder@9.3"
python3 $D/layouts.py card demo.mp4 -o out.mp4 --title "How to build|an agent" --step Prompt@0 --step Tools@4
```

- `titles.py`: `stack` for a spoken hook, `swap` behind a person, `letters` for a place, `wide` for a tutorial, `highlight` for a list title, `hud` through a whole diary.
- Run `titles.py fonts` first. The result depends on the fonts installed; `--fonts-dir` uses a folder of font files, and `--font-bold "Name"` picks one.
- `join` shortens the video and moves everything after it. Join first, then place screens, titles, sounds, and captions.
- With captions, use `screen --y 0.42` so that the card stays above them.
- Take word times from the transcript. A word that arrives before it is spoken feels wrong.
- One accent colour and two typographic voices for the whole video.

## Sound

Read [references/sound.md](references/sound.md) before adding sound. If the `real-sfx` or `earshot` skill is installed, use it for the final sound; `sound.py` is for drafts and for cutting on the beat.

## No slop

These tools make excess easy, so restraint is part of the job.

- **Start from a plain cut.** Add an effect only when you can finish the sentence "it is here because...". "More dynamic" does not finish it.
- **Budget for one video:** one signature transition, two or three kinds of effects, one accent colour, two typefaces, one emphasised word per sentence. Repeating a choice is style; collecting effects is slop.
- **Never cover a weak shot.** If the picture says nothing, propose another shot or a shorter video.
- **Use real material:** the user's screen, objects, handwriting, and room sound before stock footage, generic icons, or generated pictures. Never present a generated picture as evidence.
- **No default look.** Default fonts, neon gradients, floating particles, emoji, and a whoosh on every cut are signs that nobody chose.
- **Final test:** remove each effect in turn. Keep it only if the video gets worse.

When the user asks for "as many effects as possible" on one video, show a `demo` and propose two to keep. If they also asked for direct delivery, choose for them within the budget and say so.

## Craft

- Choose the frame of the join before choosing the effect. Trimming a clip so that subjects, shapes, or movements meet at the cut improves the result more than any setting.
- Put the peak of the effect on the cut, the beat, or the key word, within a frame or two.
- Sound carries half of a transition: `--whoosh` for a draft, a real recording for the final.
- After an intense effect, leave a calm shot. Never cover a sentence people must understand.
- Speech under a `ramp` or `freeze` is damaged. Apply them where nobody speaks.
- Apply effects before captions and final loudness, so text stays clean.

## Validation and done

Done means frames from before, inside, and after the effect have been opened and look right; duration, size, and audio match expectations; no black, frozen, or duplicated frame sits at the joins; and speech outside the effect is intact. Report the command used, so the look can be repeated, and anything not checked, such as sound you could not hear.
