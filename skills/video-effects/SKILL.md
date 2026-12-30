---
name: video-effects
description: Add transitions and visual effects to real footage with FFmpeg - about 95 transitions (whip pan, zoom, spin, 3D cube, film burn, ink, glitch, luma wipes), datamosh, match cut, freeze frame, speed ramp, text behind a person, clones, split screen, punch-in, VHS, and film looks. Use whenever the user wants a transition, a visual effect, a cinematic or Eyecandy-style technique, or a more dynamic clip. Use the video-montage skill for story, cutting, captions, and export.
---

# Video Effects

Recreate a visual technique on the user's own footage. An effect works when it carries meaning or energy that is already in the shot, so find the reason first and the filter second.

The scripts need Python 3.9+ and FFmpeg only. Run `python3 <skill>/scripts/effects.py doctor` first.

## Workflow

1. **Name the intent:** surprise, passing time, linking two places, directing the eye, or energy on a beat. If the user names a look or sends a reference, describe the technique in a sentence to confirm it.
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
| Energy | `punch --beats`, `shake`, `ramp`, `echo` |
| Look | `film`, `vhs`, `glitch`, `duotone`, `mirror`, `stopmotion`, `trails` |
| Illusion | `text-behind`, `clones`, `matchcut`, `datamosh`, `zoom` (through stills) |
| Camera | `stabilize`, `lock` (keep a tracked subject centred) |

Run any command with `-h` for its options. `--at 1.0-1.5` limits a look to a moment and can be repeated.

## Craft

- Choose the frame of the join before choosing the effect. Trimming a clip so that subjects, shapes, or movements meet at the cut improves the result more than any setting.
- Put the peak of the effect on the cut, the beat, or the key word, within a frame or two.
- Sound carries half of a transition. Use `--whoosh`, or better, a real recorded sound the user owns.
- After an intense effect, leave a calm shot. Never cover a sentence people must understand.
- Speech under a `ramp` or `freeze` is damaged. Apply them where nobody speaks.
- Apply effects before captions and final loudness, so text stays clean.

## Validation and done

Done means frames from before, inside, and after the effect have been opened and look right; duration, size, and audio match expectations; no black, frozen, or duplicated frame sits at the joins; and speech outside the effect is intact. Report the command used, so the look can be repeated, and anything not checked, such as sound you could not hear.
