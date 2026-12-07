"""Render a chunk of the "Orbital" demo with Blender (headless).

Usage:
    blender --background --factory-startup --python render_chunk.py -- \
        --start 1 --end 18 --output renders/chunk_01.mp4 \
        [--width 1920] [--height 1080] [--samples 32]

The scene is a small glowing solar system: a pulsing sun, three planets on
tilted orbits (one with rings), an orbital guide ring per planet, a seeded
starfield and a slowly drifting camera with depth of field. Everything is
rebuilt deterministically per chunk, so parallel renders stitch seamlessly.
"""

import argparse
import math
import os
import random
import sys

import bpy
from mathutils import Vector

TOTAL_FRAMES = 360  # 6 seconds at 60 fps
FPS = 60
RNG_SEED = 7


def parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in sys.argv:
        argv = sys.argv[sys.argv.index("--") + 1:]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="Render an animation chunk")
    parser.add_argument("--start", type=int, default=1, help="First frame")
    parser.add_argument("--end", type=int, default=TOTAL_FRAMES, help="Last frame")
    parser.add_argument("--output", default="/tmp/animation.mp4", help="Output video path")
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--samples", type=int, default=32, help="EEVEE render samples")
    args = parser.parse_args(argv)

    if args.start < 1 or args.end < args.start:
        parser.error(f"invalid frame range {args.start}-{args.end}")
    return args


def aim_at(obj: bpy.types.Object, target) -> None:
    """Point an object's -Z axis at a world-space target."""
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def set_bsdf_input(bsdf, name: str, value) -> None:
    socket = bsdf.inputs.get(name)
    if socket is not None:
        socket.default_value = value


def make_material(name, base_color, roughness=0.4, metallic=0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        set_bsdf_input(bsdf, "Base Color", base_color)
        set_bsdf_input(bsdf, "Roughness", roughness)
        set_bsdf_input(bsdf, "Metallic", metallic)
    return mat


def make_emission(name, color, strength):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    output = nodes.new("ShaderNodeOutputMaterial")
    emission = nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = color
    emission.inputs["Strength"].default_value = strength
    mat.node_tree.links.new(emission.outputs["Emission"], output.inputs["Surface"])
    return mat


def disable_shadow(obj) -> None:
    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = False


def keyframe(obj, data_path: str, frame: int, interp: str = "BEZIER") -> None:
    obj.keyframe_insert(data_path=data_path, frame=frame)
    action = obj.animation_data.action if obj.animation_data else None
    if action is None:
        return
    for fc in iter_fcurves(action):
        if fc.data_path != data_path:
            continue
        for kf in fc.keyframe_points:
            if abs(kf.co.x - frame) < 0.5:
                kf.interpolation = interp


def iter_fcurves(action):
    """Support both legacy actions and Blender 4.4+ slotted actions."""
    try:
        from bpy_extras.anim_utils import action_get_channelbag_for_slot

        curves = []
        for slot in action.slots:
            channelbag = action_get_channelbag_for_slot(action, slot)
            if channelbag is not None:
                curves.extend(channelbag.fcurves)
        if curves:
            return curves
    except Exception:
        pass
    return list(getattr(action, "fcurves", []))


def add_sphere(name, radius, location, material, segments=48, rings=24):
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=segments, ring_count=rings, radius=radius, location=location
    )
    obj = bpy.context.active_object
    obj.name = name
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    obj.data.materials.append(material)
    return obj


def add_orbit(name, radius, inclination, revolutions):
    """Empty at the origin whose local Z rotation carries a planet around."""
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=(0, 0, 0))
    orbit = bpy.context.active_object
    orbit.name = name
    orbit.rotation_mode = "XYZ"
    orbit.rotation_euler = (0.0, math.radians(inclination), 0.0)
    keyframe(orbit, "rotation_euler", 1, "LINEAR")
    orbit.rotation_euler = (0.0, math.radians(inclination), math.radians(360.0 * revolutions))
    keyframe(orbit, "rotation_euler", TOTAL_FRAMES, "LINEAR")
    return orbit


def add_orbit_ring(name, radius, material):
    bpy.ops.mesh.primitive_torus_add(
        major_radius=radius,
        minor_radius=0.012,
        major_segments=160,
        minor_segments=8,
        location=(0, 0, 0),
    )
    ring = bpy.context.active_object
    ring.name = name
    ring.data.materials.append(material)
    disable_shadow(ring)
    return ring


def build_scene(args: argparse.Namespace) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    # ---------------------------------------------------------------- world
    world = bpy.data.worlds.new("Space")
    world.use_nodes = True
    scene.world = world
    background = world.node_tree.nodes.get("Background")
    if background is not None:
        background.inputs["Color"].default_value = (0.006, 0.010, 0.025, 1.0)
        background.inputs["Strength"].default_value = 1.0

    # ------------------------------------------------------------------ sun
    sun_mat = make_emission("SunMaterial", (1.0, 0.42, 0.10, 1.0), 22.0)
    sun = add_sphere("Sun", 1.0, (0, 0, 0), sun_mat, segments=64, rings=32)
    disable_shadow(sun)
    sun.scale = (1.0, 1.0, 1.0)
    keyframe(sun, "scale", 1)
    for frame, scale in [(90, 1.035), (180, 1.0), (270, 1.035), (TOTAL_FRAMES, 1.0)]:
        sun.scale = (scale, scale, scale)
        keyframe(sun, "scale", frame)

    # --------------------------------------------------------------- lights
    # Point light inside the sun; shadows disabled so the emissive shell
    # cannot block the light that illuminates the planets.
    bpy.ops.object.light_add(type="POINT", location=(0, 0, 0))
    sunlight = bpy.context.active_object
    sunlight.name = "SunLight"
    sunlight.data.energy = 420.0
    sunlight.data.color = (1.0, 0.72, 0.5)
    sunlight.data.shadow_soft_size = 1.0
    sunlight.data.use_shadow = False

    bpy.ops.object.light_add(type="POINT", location=(-4.0, -7.0, 6.0))
    fill = bpy.context.active_object
    fill.name = "FillLight"
    fill.data.energy = 220.0
    fill.data.color = (0.45, 0.65, 1.0)
    fill.data.shadow_soft_size = 4.0
    fill.data.use_shadow = False

    # -------------------------------------------------------------- planets
    ring_guide_mat = make_emission("OrbitRing", (0.25, 0.5, 1.0, 1.0), 2.0)
    planet_specs = [
        # name, orbit radius, planet radius, inclination, revolutions, color
        ("Aqua", 3.3, 0.40, 0.0, 2, (0.02, 0.55, 0.62, 1.0)),
        ("Violet", 4.6, 0.28, 6.0, 3, (0.42, 0.16, 0.85, 1.0)),
        ("Amber", 6.0, 0.52, -8.0, 1, (0.95, 0.52, 0.12, 1.0)),
    ]

    for name, orbit_radius, planet_radius, inclination, revolutions, color in planet_specs:
        orbit = add_orbit(f"{name}Orbit", orbit_radius, inclination, revolutions)

        guide = add_orbit_ring(f"{name}OrbitRing", orbit_radius, ring_guide_mat)
        guide.parent = orbit

        planet = add_sphere(
            name,
            planet_radius,
            (orbit_radius, 0, 0),
            make_material(f"{name}Material", color, roughness=0.32, metallic=0.15),
            segments=48,
            rings=24,
        )
        planet.parent = orbit

        if name == "Amber":
            bpy.ops.mesh.primitive_torus_add(
                major_radius=planet_radius * 1.9,
                minor_radius=planet_radius * 0.10,
                major_segments=96,
                minor_segments=8,
                location=(orbit_radius, 0, 0),
            )
            ring = bpy.context.active_object
            ring.name = "AmberRing"
            ring.rotation_euler = (math.radians(20), 0, 0)
            ring.data.materials.append(
                make_material("AmberRingMaterial", (0.75, 0.68, 0.55, 1.0), roughness=0.55)
            )
            ring.parent = orbit

    # ------------------------------------------------------------- starfield
    rng = random.Random(RNG_SEED)
    star_mats = [
        make_emission("StarWhite", (1.0, 1.0, 1.0, 1.0), 5.0),
        make_emission("StarBlue", (0.55, 0.72, 1.0, 1.0), 4.0),
        make_emission("StarWarm", (1.0, 0.78, 0.55, 1.0), 3.5),
    ]
    for i in range(140):
        direction = Vector(
            (rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1))
        ).normalized()
        distance = rng.uniform(19.0, 32.0)
        radius = rng.uniform(0.03, 0.09)
        star = add_sphere(
            f"Star.{i:03d}",
            radius,
            direction * distance,
            star_mats[rng.randrange(len(star_mats))],
            segments=8,
            rings=6,
        )
        disable_shadow(star)

    # ---------------------------------------------------------------- camera
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=(0, 0, 0.2))
    target = bpy.context.active_object
    target.name = "CameraTarget"

    bpy.ops.object.camera_add(location=(13.5, -10.5, 6.2))
    camera = bpy.context.active_object
    camera.name = "Camera"
    camera.data.lens = 38.0
    camera.data.dof.use_dof = True
    camera.data.dof.focus_object = target
    camera.data.dof.aperture_fstop = 3.2

    track = camera.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    scene.camera = camera

    # Slow ~70 degree orbital drift.
    keyframe(camera, "location", 1)
    camera.location = (15.0, -3.0, 5.0)
    keyframe(camera, "location", 180)
    camera.location = (12.5, 7.5, 7.2)
    keyframe(camera, "location", TOTAL_FRAMES)

    # -------------------------------------------------------------- render
    scene.render.fps = FPS
    scene.render.fps_base = 1.0

    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.use_motion_blur = False

    try:
        scene.eevee.taa_render_samples = args.samples
        scene.eevee.use_raytracing = True
        scene.eevee.use_shadows = True
    except AttributeError:
        pass

    try:
        scene.view_settings.view_transform = "AgX"
    except TypeError:
        pass
    for look in ("AgX - Punchy", "AgX - Medium High Contrast"):
        try:
            scene.view_settings.look = look
            break
        except TypeError:
            continue

    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "VIDEO"
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.image_settings.color_mode = "RGB"

    ffmpeg = scene.render.ffmpeg
    ffmpeg.format = "MPEG4"
    ffmpeg.codec = "H264"
    ffmpeg.constant_rate_factor = "HIGH"
    ffmpeg.ffmpeg_preset = "GOOD"
    try:
        ffmpeg.audio_codec = "NONE"
    except TypeError:
        pass

    scene.render.filepath = os.path.abspath(args.output)
    os.makedirs(os.path.dirname(scene.render.filepath), exist_ok=True)

    scene.frame_start = args.start
    scene.frame_end = args.end


def main() -> None:
    args = parse_args()
    print(f"Rendering frames {args.start}-{args.end} -> {args.output}")
    build_scene(args)
    print(f"Starting render ({args.width}x{args.height}, {args.samples} samples)...")
    bpy.ops.render.render(animation=True)
    print(f"Chunk {args.start}-{args.end} complete: {args.output}")


if __name__ == "__main__":
    main()
