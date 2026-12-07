# Orbital — a Blender animation rendered on GitHub Actions

A 6-second, 60 fps, 1080p procedural short made entirely in Python: a pulsing
sun, three planets on tilted orbits (one with a ring), orbital guide rings, a
seeded starfield and a slow camera drift with depth of field. No `.blend` file
to keep in sync — every chunk rebuilds the identical scene.

The 360 frames are split into parallel matrix jobs, each rendering an MP4, then
stitched into a single video with ffmpeg.

## Run it

Actions → **Render Blender Animation** → *Run workflow*:

| Input | Meaning |
| --- | --- |
| `chunks` | Number of parallel render jobs (more = faster, more runner minutes) |
| `resolution` | `1920x1080` (default) or `1280x720` for quicker previews |
| `samples` | EEVEE render samples (higher = cleaner, slower) |

When the run finishes, download the **final-animation** artifact from the run
summary.

## Run locally

```bash
blender --background --factory-startup --python render_chunk.py -- \
  --start 1 --end 360 --width 1920 --height 1080 --samples 32 \
  --output renders/orbital.mp4
```

## Files

- `render_chunk.py` — builds the scene and renders a frame range to an MP4.
- `.github/workflows/render.yml` — plans chunks, renders them in parallel,
  stitches and uploads the final video.
