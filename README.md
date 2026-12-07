# Blender animation test

A small headless-Blender demo rendered on GitHub Actions. The scene is built
entirely in Python (no `.blend` file to keep in sync): a beveled, spinning cube
bounces on a ground plane with three-point lighting and AgX colour management.

The 120-frame clip (4 s @ 30 fps) is split into chunks that render in parallel
matrix jobs, then stitched into a single MP4 with ffmpeg.

## Run it

Actions → **Render Blender Animation** → *Run workflow*:

| Input | Meaning |
| --- | --- |
| `chunks` | Number of parallel render jobs (more = faster, more runner minutes) |
| `resolution` | `1280x720` or `1920x1080` |
| `samples` | EEVEE render samples (higher = cleaner, slower) |

When the run finishes, download the **final-animation** artifact from the run
summary.

## Run locally

```bash
blender --background --factory-startup --python render_chunk.py -- \
  --start 1 --end 120 --width 1280 --height 720 --samples 16 \
  --output renders/animation.mp4
```

## Files

- `render_chunk.py` — builds the scene and renders a frame range to an MP4.
- `.github/workflows/render.yml` — plans chunks, renders them in parallel,
  stitches and uploads the final video.
