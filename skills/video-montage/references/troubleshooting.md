# Troubleshooting

## Phone footage

- **`variable_fps: true`:** common in screen recordings. `cut` converts to a constant rate, so use its output in other tools.
- **`hdr: true`:** the default on many phones. `cut` converts to ordinary colours when FFmpeg has the `zscale` filter, and warns when it does not. The effects scripts do not convert HDR, so `cut` first. Compare skin tones with the original; for the next shoot, suggest turning HDR video off.
- **Mixed frame rates:** use `--fps 25` or `--fps 30` to match most of the footage. Slow motion needs footage shot at 50 frames per second or more.

## Sound

- **Steady background noise:** try `-af "highpass=f=80,afftdn=nf=-25"` on the voice. Stronger settings sound metallic.
- **Separate microphone:** align on a clap or the first loud syllable, then trim one track. Check again at the end of the clip for drift.
- **Music too loud:** raise `--music-gap` (default 14 dB below the voice) before changing anything else.
- **No music heard:** the file may be nearly silent for its first seconds. Trim it.

## Captions

- **Boxes or missing accents:** the font lacks the glyphs. Choose another with `--font`, using the family name.
- **Captions drift:** they still have the timestamps of the rushes. Pass `--plan`, or transcribe the cut file.
- **Wrong technical terms:** edit `word` in the JSON and keep the timestamps.

## Rendering

- Try the look on a five-second extract before rendering everything.
- Re-encoding repeatedly softens the picture. Go back to the originals rather than editing an export.
