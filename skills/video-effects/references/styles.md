# Style studies

Ten short videos, studied frame by frame. Each entry gives the idea, what was measured, and how to rebuild the technique with your own footage. Borrow a technique, not a video: do not reuse their footage, music, name, or exact composition.

Measurements come from compressed copies. Cut counts are approximate, because flashes and moving panels can count as cuts.

## Contents

- Choosing a style
- What they share
- 1. City diary with camera markers
- 2. Technical tutorial with wide title
- 3. Word behind the person
- 4. Red serif city vlog
- 5. Coloured set, paper labels, one-word captions
- 6. Silhouettes and objects of light
- 7. Changing tiles
- 8. The edit explained by switches
- 9. Stacked words and veiled screen
- Studying a new reference

## Choosing a style

| The video is | Start from | Median shot |
|---|---|---|
| Face camera, explaining a tool | 9, then 2 for the demo parts | 2 s, with a zoom change in between |
| Teaching a method or a list | 5 | 2 s |
| Before and after, comparison | 8, or the page in 2 | 5 s and more |
| Day or trip, no speech | 1 or 4 | 0.3 to 2 s |
| Sport, work, shopping, energy | 6 or 7 | 0.5 to 0.7 s |

## What they share

- **One accent colour**, most often red, on white text. Nothing else is coloured.
- **Two typographic voices** at most: a heavy one and a thin, script, or monospaced one.
- **The effect lasts 2 to 6 frames.** Pale flashes last 1 to 3 frames, grids 0.5 to 0.8 s in total, a picture-in-frame zoom about 0.3 s.
- **Pale blue-white, not pure white**, for flashes and silhouettes.
- **A repeated signature.** Each creator reuses the same two or three effects through the whole video.
- **A sound for each visual event.** One reference plays the same intro without and with effects: about 12 sounds appear in 6 seconds. Those under text sit low (1 to 2 kHz on average), those under picture changes are brighter (3.5 to 4.5 kHz).

## 1. City diary with camera markers

Studied from @ghostrideghostride. About 40 shots in 14.7 s, median 0.33 s. Wide lens held close to people and objects, warm film colours, two small markers that never move and hold the fast cuts together.

- Markers through the whole edit: `titles.py hud --left REC --right CITY`
- Light bursting in for one frame inside a shot: `effects.py bloom --at 1.2`
- The next shot opening in three strips: `transitions.py join --name bands`
- Several moments of one place at once: `effects.py ghost --at 2-2.6`
- Colour: `effects.py grade --look warm-film`
- Hands and objects crossing the lens hide the cuts. This is made while filming.

## 2. Technical tutorial with wide title

Studied from @ghostrideghostride. One static close shot for a minute, so the information carries it. Small monospaced capitals at the bottom, no highlight.

- Title: `titles.py wide --text "AGENT|SETUP" --details "CLAUDE,CODE,MCP"`
- Captions: `montage.py captions --style mono`
- Comparison on a blueprint page: `layouts.py card --compare b.mp4 --labels "BEFORE,AFTER" --style blueprint`

## 3. Word behind the person

One static mirror shot. A red capital word fills the wall behind the person and changes with each spoken word for 3 s, then the vlog starts on a shot already full of motion blur.

- `titles.py swap --matte matte.mp4 --word LIFE@0 --word LATELY@0.3`
- Keep the person still and off to one side of the letters that matter.

## 4. Red serif city vlog

13 cuts in 22 s, median near 2 s: slower, darker, one signature move per change. The title leaves room for the subject in the middle.

- Title: `titles.py letters --text "PARIS|VLOG"`, over a dark shot with a central shape
- Halves turning pale before the change: `--name half-flash`
- The next shot arriving in a frame that grows: `--name frame-zoom --duration 0.35`
- Plain push: `--name x-slideleft --duration 0.25`
- Colour: `effects.py grade --look moody`

## 5. Coloured set, paper labels, one-word captions

Studied from @naomiedavinci. Two shots alternate: the speaker in a blue and coral set, and a desk seen from above where a hand lays down handwritten labels. Each label is the spoken idea.

- Captions, one or two small words in the middle: `montage.py captions --style single`
- Emphasis line: `titles.py stack --line "thin:tu gagnes déjà@0" --line "accent:énormément@0.3" --line "thin:de temps@0.7" --accent A00000`
- A document appearing above the head, behind the hair: `effects.py pop --cutout page.png --place 0.5,0.22,0.2@1`
- Film the labels for real: paper, scissors, marker. The hand entering the frame is the transition.
- Colour: `effects.py grade --look blue-coral`

## 6. Silhouettes and objects of light

Studied from @caleb_studio16. Median shot 0.6 to 0.7 s. The next subject appears as a pale shape on the current shot, then the picture follows.

- Announcing the next shot: `transitions.py join --name silhouette --matte matte_b.mp4`
- The next object landing first, on a hand or a table: `--name cutout --matte matte_b.mp4`
- A person or object flashing in place: `effects.py glow --matte matte.mp4 --at 0.3,1.1`
- The same person several times: `effects.py clones`, from tripod takes
- Inverted frames for an instant: `--name negative --duration 0.25`

Mattes are the hard part. See [techniques.md](techniques.md).

## 7. Changing tiles

Studied from @caleb_studio16. A 3 by 3 grid whose windows change one after another, each with a pale flash, on the beat. Median shot about 0.5 s.

- Between two shots: `--name grid` or `--name grid-dark`, 0.5 to 0.8 s
- Several shots at once: `layouts.py wall main.mp4 b.mp4 c.mp4 d.mp4 --every 0.15`
- Grid lines alone, as a design element: `effects.py thirds`
- Objects appearing in a row: `effects.py pop` with several `--place`
- Cuts on the music: `sound.py pace --music track.mp3 --pattern 2,1,1,2`

## 8. The edit explained by switches

Studied from @theyoungzeyy. The same 6 seconds are replayed, adding one layer each time: raw, colour, zooms, text, animation, sound. A switch turns on at each step. It fits any "how it is built" subject, including software.

- `layouts.py card video.mp4 --title "How to build|the perfect agent" --step Prompt@0 --step Tools@6 --step Memory@12`
- For the raw version, use `effects.py grade --look flat`.

## 9. Stacked words and veiled screen

Studied from @theyoungzeyy. The most useful style for a face-camera channel about software.

- Opening line in stacked words, each arriving when spoken: `titles.py stack --line thin:Tu@0 --line bold:perds@0.15 --line "thin:énormément@0.4" --line "accent:de temps@0.85"`
- Thin captions, key word in red: `montage.py captions --style accent --highlight D40000`
- Zoom level changing every sentence: alternate `zoom` 1, 1.15, and 1.35 in the cut plan
- A screen recording in front of the speaker, who stays visible under a dotted veil: `layouts.py screen face.mp4 screen.mp4 --start 9.4 --end 12.8 --caption "in this folder@9.6"`

## Studying a new reference

```bash
python3 <skill>/scripts/study.py reference.mp4 -o study --around 3.5
```

Open `shots.png` for the structure and `around-3.5.png` for one effect frame by frame. Then answer, in this order: what stays the same through the video, what happens at the cuts, how text arrives, where sounds fall. Describe the technique, rebuild it on the user's footage, and add it here only if it differs from what exists.
