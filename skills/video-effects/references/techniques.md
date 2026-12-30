# Techniques that depend on the footage

## Contents

- Mattes, and text behind a person
- Silhouettes and cut-out objects
- Clones
- Match cut
- Whip pan from real footage
- Tracking a subject
- Datamosh
- Infinite zoom
- Not achievable in the edit
- Adding a technique

## Mattes, and text behind a person

`text-behind`, `glow`, `titles.py --matte`, `silhouette`, and `cutout` need a matte: a white subject on black, as a video of the same length, or as a still when neither camera nor person moves.

1. Use a short clip with a clear outline. Busy hair and motion blur give rough edges.
2. If `rembg` is installed, make the matte frame by frame. Otherwise ask before installing it, since it downloads a model:

   ```bash
   mkdir -p frames masks
   ffmpeg -i in.mp4 frames/%05d.png
   rembg p -om frames masks
   ffmpeg -framerate 30 -i masks/%05d.png -c:v libx264 -crf 12 -pix_fmt yuv420p matte.mp4
   ```

   Set `-framerate` to the clip's own rate, or the matte drifts.
3. The text must cross the silhouette, but stay readable: cover one or two letters, not the word. Adjust with `--y` and `--size`.

## Silhouettes and cut-out objects

- `silhouette` and `cutout` need the matte of clip **B**, starting on the same frame as B. Only its first second is used, so shorten B's copy before making it.
- `pop` needs a PNG with a transparent background, cropped to the object: `rembg i photo.jpg object.png`. Use a photo of the user's own object, with light from the same side as the scene.
- An object looks placed, not pasted, when its base rests on a surface of the shot and its size respects the distance. Two or three sizes are worth testing.

## Clones

Film with a tripod, locked exposure, focus, and white balance. The person stays in a different zone in each take and never crosses the split line, shadows included. Put the split over a plain area with `--edges 0.45`. Takes are ordered from left to right.

If the camera moved even slightly, the background will not line up. Ask for a new take.

## Match cut

Two shots share a shape, position, or movement. Extract the last frame of A and the first of B, measure the subject in both as `x,y,w,h` in pixels, and pass them as `--box-a` and `--box-b`. Clip B is only ever enlarged, so choose the larger subject for B when possible, and trim both clips to the exact frame of the matching gesture first. If the script had to stop at the frame edge, the subjects will not align: compare the frames on both sides of the cut.

## Whip pan from real footage

The best version is filmed: end A with a fast pan, start B with a fast pan in the same direction, and cut in the blur with a plain cut or a very short `x-fade`. Use `whip-*` when it was not filmed.

## Tracking a subject

`lock` takes a JSON list of `{"t", "x", "y"}`: the subject's centre in seconds and pixels. Get it from any tracker that is available, or read positions from frames every half second and interpolate. Smooth the values, since jitter in the track becomes jitter in the picture. `--zoom` sets the room to move and costs resolution.

## Datamosh

The motion of B drags the last image of A. Only the moving areas of B melt, so the result depends on where you join:

1. Open frames of both clips. Find a moment of A with a face or bold shape, and a stretch of B whose movement crosses the same place.
2. Set those times with `--cut-a` and `--start-b`. With fixed cameras this is essential: otherwise B's subject moves in one corner while A stays frozen, which looks like a bug.
3. A moving camera in B (a pan, handheld walking) melts the whole frame and gives the strongest effect.
4. `--strength` goes from 2 to 31. Higher values smear more and look blockier.
5. `--recover` snaps back to a clean B after that many seconds. Without it, B stays corrupted to the end. One to two seconds is usually enough.

Report any part of the clips that these options leave out.

## Infinite zoom

`zoom` links still images that share a centre. For a convincing result, each image should contain the next one small in the middle, so plan the pictures together.

## Not achievable in the edit

Bullet time, a real camera move through space, true shallow focus, underwater light, and lens effects such as probe or tilt-shift need equipment, a 3D scene, or generated video. Say so, then propose the nearest honest option.

## Adding a technique

New transitions go into `RECIPES` in `transitions.py`. A recipe receives width, height, frame count, and frame rate, reads the streams `[a]` and `[b]`, and ends with `[out]`. A new wipe only needs a function in `luma_values` and its name in `LUMA`. Render a `demo`, open the frames, then keep it.
