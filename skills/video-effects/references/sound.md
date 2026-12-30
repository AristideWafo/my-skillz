# Sound

## Contents

- The tools and who does what
- Full workflow
- Openverse: find
- real-sfx: place
- earshot: listen and make
- Built-in sounds
- Cutting on the music
- Taste

## The tools and who does what

| Need | First choice | Installed as |
|---|---|---|
| Words with timestamps | [Whisper](https://github.com/openai/whisper) | `pip install -U openai-whisper` |
| Find a real sound or picture that may be used | [Openverse](https://openverse.org) through `scripts/openverse.py` | nothing to install |
| Put real recordings on the exact frame | official skill `real-sfx`, from [Clipwing/skills](https://github.com/Clipwing/skills/tree/main/skills/real-sfx) | folder copied to `~/.claude/skills/real-sfx` |
| Hear the result, or make a missing sound | official skills `earshot` and `real-sound`, from [Leonxlnx/earshot](https://github.com/Leonxlnx/earshot) | `npx skills add Leonxlnx/earshot`, plus its Python tool |
| Quick draft with no library | `scripts/sound.py add` | nothing to install |

When one of these skills is installed, load it and follow its own instructions: they are maintained by their authors and outrank this page. The commands below were read on 30 December 2026. These are third-party projects, so show the user what will be installed and ask first. The listening models of earshot are about 1.1 GB to download.

`real-sfx` and `real-sound` both build a full soundtrack. Choose one: `real-sfx` for a finished video and a personal library, `real-sound` for a film made in code (Remotion, HyperFrames) with strict licence checks.

## Full workflow

1. **Whisper** gives the words: cut and caption with the video-montage skill.
2. **Finish the picture first.** Moving a cut moves every sound.
3. List the moments that deserve a sound, with their times: text arriving, picture changing, object landing, switch, reveal.
4. **Openverse** fills a `sounds/` folder with what is missing, and its `CREDITS.md`.
5. **real-sfx** places the sounds from that folder.
6. **earshot** checks timing and loudness, compares candidates, and makes what could not be found.
7. The user listens once, on a phone. No tool judges taste.

## Openverse: find

Openverse has no official skill; this script calls its public API. By default it returns CC0, public domain, and CC BY only, which fit an edited, monetised video.

```bash
V=<skill>/scripts/openverse.py
python3 $V search "camera shutter"
python3 $V search "whoosh" --license cc0 --count 20
python3 $V get <id> <id> -o sounds
python3 $V search "server room" --kind images
```

- Copy the lines of `CREDITS.md` into the video description. CC BY requires it.
- Openverse gathers licences from other sites and does not verify them. Open the source page before a commercial or sponsored video.
- Search in English, with the name of the thing that makes the sound.
- Without an account: about 20 requests a minute and 200 a day.
- For Freesound results, the file is often a compressed preview. That is fine under music.

## real-sfx: place

It reads the video, proposes the moments, takes real recordings from your library, and returns a new video and a separate sound track. It ships without a sound library.

```bash
git clone https://github.com/Clipwing/skills.git clipwing-skills
mkdir -p ~/.claude/skills && cp -R clipwing-skills/skills/real-sfx ~/.claude/skills/
```

Restart Claude Code, then ask for "sound design for this render" and name the library folder. The first setup, run from the skill's folder:

```bash
python scripts/setup.py init --library NAME="/path/to/sounds" --index
python scripts/setup.py check
```

- On a face-camera video, ask for its voice-safe mode (`mix.py --voice-safe`). When music leads, use `--duck`.
- Its result is already mixed. Do not run `montage.py finish` with music afterwards; add captions before.
- Name the files in the library by what they are (`shutter-soft.wav`), since names are used to choose.

## earshot: listen and make

```bash
npx skills add Leonxlnx/earshot
pip install "earshot[listen,mcp] @ git+https://github.com/Leonxlnx/earshot"
claude mcp add earshot --scope user -- earshot mcp
```

Install it from GitHub: the `earshot` package on PyPI is another project.

```bash
earshot measure final.wav                       # loudness, peaks, tempo; no model needed
earshot timeline final.wav --video final.mp4    # events, and whether sounds meet the picture
earshot rank "soft paper slide" sounds/*.wav    # best candidate among files
earshot critique final.wav --video final.mp4    # list of points to fix
earshot make "a soft click of a switch" -o sounds/switch.wav
```

Extract the sound with `ffmpeg -i final.mp4 -vn final.wav`. Its tags in a busy mix are hints, and it does not judge emotion, licences, or speech.

## Built-in sounds

`sound.py` synthesises thirteen simple sounds, useful for a draft or to test timing. Prefer real recordings for the final.

```bash
python3 <skill>/scripts/sound.py list
python3 <skill>/scripts/sound.py add video.mp4 -o out.mp4 --sfx pop@1.2 --sfx whoosh@2.4:0.6 --sfx sounds/shutter.wav@3.1
```

Built-in sounds share the same loudness: 0.5, the default, sits a little under a normal voice. Lower it under speech, raise it in a gap. The peak of a built-in sound lands on the given time, so a whoosh starts earlier. A file starts at the given time.

## Cutting on the music

```bash
python3 <skill>/scripts/sound.py beats track.mp3 -o beats.json
python3 <skill>/scripts/sound.py pace a.mp4 b.mp4@3.5 c.mp4 --music track.mp3 --pattern 4,2,1,1 -o plan.json
```

`pace` writes a plan for `montage.py cut`. Trim the music by the printed amount so that both start on the first beat. Tempo detection can find half or two thirds of the real tempo: check that it feels right, and ask the user to tap along if not. Vary the pattern, since one length repeated becomes mechanical.

## Taste

- Text gets low, short sounds. Picture changes get brighter, airy ones. Reveals get a low hit.
- Start under the voice by 6 to 10 dB. If a sound is noticed for itself, lower it.
- Not every cut needs one. Three to nine events in ten seconds is a common range under voice or music.
- Use two or three variants of a repeated sound.
- A short silence before a reveal does more than a louder effect.
