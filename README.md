# Blender renders on GitHub Actions

Two procedural projects, no `.blend` files to keep in sync:

## RELAY 07 — cinematic still

`cinematic_scene.py` builds a photoreal backlit desert basin: layered displaced
terrain, a half-buried alien relay ring with oxidized metal, panel seams and
greebles, emissive beacons, distant mesas dissolving into volumetric haze, and
Cycles/AgX lighting with OIDN denoising. It saves a `.blend` and renders a
2.39:1 still.

Run **Actions → Cinematic Still → Run workflow** with the desired width, height
and sample count. The `relay07-*` artifact contains:

- `relay07.png` — the rendered still
- `relay07.blend` — the finished project
- `render.log` — full Blender output

Local:

```bash
# full render
blender --background --factory-startup --python cinematic_scene.py -- \
  --width 1920 --height 804 --samples 96 \
  --output output/relay07.png --blend output/relay07.blend

# build and save the project only
blender --background --factory-startup --python cinematic_scene.py -- --build-only
```

## Orbital — 6 s animation

`render_chunk.py` builds a small solar system (pulsing sun, ringed planet,
orbits, starfield, drifting camera) and renders a frame range. The workflow
splits the 360 frames at 60 fps into parallel chunks and stitches the final
video.

Run **Actions → Render Blender Animation → Run workflow** (chunks, resolution,
samples). Download the **final-animation** artifact.

Local:

```bash
blender --background --factory-startup --python render_chunk.py -- \
  --start 1 --end 360 --width 1920 --height 1080 --samples 32 \
  --output renders/orbital.mp4
```
