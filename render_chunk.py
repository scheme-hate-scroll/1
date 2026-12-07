import bpy
import math
import sys
from bpy_extras.anim_utils import action_get_channelbag_for_slot

# Parse frame range from command line
argv = sys.argv
if "--" in argv:
    argv = argv[argv.index("--") + 1:]
else:
    argv = []

if len(argv) >= 2:
    frame_start = int(argv[0])
    frame_end = int(argv[1])
else:
    frame_start = 1
    frame_end = 120

print(f"Rendering frames {frame_start} to {frame_end}")

# Clear existing scene
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()

# Create a cube
bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 0))
cube = bpy.context.active_object
cube.name = "AnimatedCube"

# Create a material with color
mat = bpy.data.materials.new(name="CubeMaterial")
mat.use_nodes = True
nodes = mat.node_tree.nodes
bsdf = nodes.get("Principled BSDF")
bsdf.inputs["Base Color"].default_value = (0.2, 0.6, 1.0, 1.0)  # Blue
bsdf.inputs["Roughness"].default_value = 0.3
bsdf.inputs["Metallic"].default_value = 0.0
cube.data.materials.append(mat)

# Create a plane for ground
bpy.ops.mesh.primitive_plane_add(size=20, location=(0, 0, -1))
plane = bpy.context.active_object
plane.name = "Ground"
ground_mat = bpy.data.materials.new(name="GroundMaterial")
ground_mat.use_nodes = True
g_nodes = ground_mat.node_tree.nodes
g_bsdf = g_nodes.get("Principled BSDF")
g_bsdf.inputs["Base Color"].default_value = (0.1, 0.1, 0.1, 1.0)  # Dark gray
g_bsdf.inputs["Roughness"].default_value = 0.8
plane.data.materials.append(ground_mat)

# Add camera
bpy.ops.object.camera_add(location=(7, -7, 5))
camera = bpy.context.active_object
camera.rotation_euler = (math.radians(60), 0, math.radians(45))
bpy.context.scene.camera = camera

# Add lighting - Sun
bpy.ops.object.light_add(type='SUN', location=(0, 0, 10))
sun = bpy.context.active_object
sun.data.energy = 3.0

# Add area light for fill
bpy.ops.object.light_add(type='AREA', location=(5, 5, 5))
area = bpy.context.active_object
area.data.energy = 50.0
area.data.size = 3.0

# Animation settings
scene = bpy.context.scene
scene.frame_start = 1
scene.frame_end = 120
scene.render.fps = 30

# Animate cube rotation
cube.rotation_mode = 'XYZ'

# Insert keyframes - rotation
cube.keyframe_insert(data_path="rotation_euler", frame=1)
cube.rotation_euler = (0, 0, math.radians(360))
cube.keyframe_insert(data_path="rotation_euler", frame=120)

# Insert keyframes - location (bounce)
cube.keyframe_insert(data_path="location", frame=1)
cube.location = (0, 0, 2)
cube.keyframe_insert(data_path="location", frame=30)
cube.location = (0, 0, 0)
cube.keyframe_insert(data_path="location", frame=60)
cube.location = (0, 0, 1.5)
cube.keyframe_insert(data_path="location", frame=90)
cube.location = (0, 0, 0)
cube.keyframe_insert(data_path="location", frame=120)

# Set interpolation for all fcurves using new API
action = cube.animation_data.action
if action:
    for slot in action.slots:
        cb = action_get_channelbag_for_slot(action, slot)
        if cb:
            for fc in cb.fcurves:
                for kf in fc.keyframe_points:
                    if fc.data_path == "rotation_euler":
                        kf.interpolation = 'LINEAR'
                    else:
                        kf.interpolation = 'BEZIER'

# Render settings - set media_type FIRST
scene.render.image_settings.media_type = 'VIDEO'
scene.render.image_settings.file_format = 'FFMPEG'

scene.render.engine = 'BLENDER_EEVEE'
scene.render.resolution_x = 1280
scene.render.resolution_y = 720
scene.render.filepath = f"/tmp/animation_chunk_{frame_start:03d}_{frame_end:03d}.mp4"
scene.render.image_settings.color_mode = 'RGB'
scene.render.ffmpeg.format = 'MPEG4'
scene.render.ffmpeg.codec = 'H264'
scene.render.ffmpeg.constant_rate_factor = 'HIGH'
scene.render.ffmpeg.ffmpeg_preset = 'GOOD'

# Eevee settings for faster render
scene.eevee.taa_render_samples = 16
scene.eevee.use_raytracing = True

# Set frame range for this chunk
scene.frame_start = frame_start
scene.frame_end = frame_end

print(f"Starting render for frames {frame_start}-{frame_end}...")
bpy.ops.render.render(animation=True)
print(f"Chunk {frame_start}-{frame_end} complete!")