"""Render a chunk of the demo animation with Blender (headless).

Usage:
    blender --background --factory-startup --python render_chunk.py -- \
        --start 1 --end 12 --output renders/chunk_01.mp4 \
        [--width 1280] [--height 720] [--samples 16]

The scene is rebuilt from scratch on every run so chunks are deterministic
and can be rendered in parallel on different machines.
"""

import argparse
import math
import os
import sys

import bpy
from mathutils import Vector

TOTAL_FRAMES = 120
FPS = 30

# Cube rests with its bottom on the ground plane (plane at z=0).
REST_Z = 1.0


def parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="Render an animation chunk")
    parser.add_argument("--start", type=int, default=1, help="First frame")
    parser.add_argument("--end", type=int, default=TOTAL_FRAMES, help="Last frame")
    parser.add_argument("--output", default="/tmp/animation.mp4", help="Output video path")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--samples", type=int, default=16, help="EEVEE render samples")
    args = parser.parse_args(argv)

    if args.start < 1 or args.end < args.start:
        parser.error(f"invalid frame range {args.start}-{args.end}")
    return args


def aim_at(obj: bpy.types.Object, target) -> None:
    """Point an object's -Z axis at a world-space target."""
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def set_bsdf_input(bsdf, name: str, value) -> None:
    """Set a Principled BSDF input if it exists (names change between versions)."""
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


def build_scene(args: argparse.Namespace) -> None:
    # Start from a completely empty file: no default cube/camera/light/world.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    # ---------------------------------------------------------------- world
    world = bpy.data.worlds.new("World")
    world.use_nodes = True
    scene.world = world
    background = world.node_tree.nodes.get("Background")
    if background is not None:
        background.inputs["Color"].default_value = (0.015, 0.02, 0.035, 1.0)
        background.inputs["Strength"].default_value = 0.8

    # --------------------------------------------------------------- ground
    bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, 0))
    ground = bpy.context.active_object
    ground.name = "Ground"
    ground.data.materials.append(
        make_material("GroundMaterial", (0.035, 0.04, 0.05, 1.0), roughness=0.65)
    )

    # ----------------------------------------------------------------- cube
    bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, REST_Z))
    cube = bpy.context.active_object
    cube.name = "AnimatedCube"
    cube.data.materials.append(
        make_material("CubeMaterial", (0.02, 0.35, 1.0, 1.0), roughness=0.22, metallic=0.15)
    )

    bevel = cube.modifiers.new(name="Bevel", type="BEVEL")
    bevel.width = 0.07
    bevel.segments = 4
    bevel.limit_method = "ANGLE"
    bevel.use_clamp_overlap = True

    # ---------------------------------------------------------------- lights
    bpy.ops.object.light_add(type="SUN", location=(4, -4, 9))
    sun = bpy.context.active_object
    sun.name = "Sun"
    sun.data.energy = 2.5
    sun.data.angle = math.radians(6)
    aim_at(sun, (0, 0, 1))

    bpy.ops.object.light_add(type="AREA", location=(4.5, -5.0, 6.0))
    key = bpy.context.active_object
    key.name = "KeyLight"
    key.data.energy = 900.0
    key.data.size = 5.0
    key.data.color = (1.0, 0.95, 0.88)
    aim_at(key, (0, 0, 1))

    bpy.ops.object.light_add(type="AREA", location=(-5.0, 4.0, 4.0))
    rim = bpy.context.active_object
    rim.name = "RimLight"
    rim.data.energy = 700.0
    rim.data.size = 4.0
    rim.data.color = (0.55, 0.75, 1.0)
    aim_at(rim, (0, 0, 1.4))

    # ---------------------------------------------------------------- camera
    bpy.ops.object.camera_add(location=(8.0, -8.0, 6.0))
    camera = bpy.context.active_object
    camera.name = "Camera"
    camera.data.lens = 52.0
    aim_at(camera, (0, 0, 1.6))
    scene.camera = camera

    # ------------------------------------------------------------- animation
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    scene.frame_start = 1
    scene.frame_end = TOTAL_FRAMES

    # Continuous spin over the whole clip (linear => constant speed).
    cube.rotation_mode = "XYZ"
    cube.rotation_euler = (0.0, 0.0, 0.0)
    keyframe(cube, "rotation_euler", 1, "LINEAR")
    cube.rotation_euler = (0.0, 0.0, math.radians(360))
    keyframe(cube, "rotation_euler", TOTAL_FRAMES, "LINEAR")

    # Bounce: (frame, height above rest position).
    cube.location = (0, 0, REST_Z)
    keyframe(cube, "location", 1)
    for frame, height in [
        (20, 1.5),
        (40, 0.0),
        (55, 1.0),
        (70, 0.0),
        (82, 0.55),
        (94, 0.0),
        (TOTAL_FRAMES, 0.0),
    ]:
        cube.location = (0, 0, REST_Z + height)
        keyframe(cube, "location", frame)

    # Squash and stretch on each landing.
    cube.scale = (1.0, 1.0, 1.0)
    keyframe(cube, "scale", 1)
    for impact in (40, 70, 94):
        cube.scale = (1.06, 1.06, 0.90)
        keyframe(cube, "scale", impact)
        cube.scale = (1.0, 1.0, 1.0)
        keyframe(cube, "scale", impact + 4)
    cube.scale = (1.0, 1.0, 1.0)
    keyframe(cube, "scale", TOTAL_FRAMES)

    # ------------------------------------------------------------- rendering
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

    # Filmic/AgX colour management keeps highlights from clipping.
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

    # Blender 5.x needs media_type=VIDEO before FFMPEG; older versions don't
    # have the property at all.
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
