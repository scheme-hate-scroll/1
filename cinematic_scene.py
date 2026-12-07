"""RELAY 07 - a photorealistic cinematic still generated with Blender.

Concept
-------
A colossal alien relay ring, half-buried in a vast dust basin at last light.
A low, backlit sun rakes across wind-carved dunes; warm beacons mark a path to
the structure; distant mesas dissolve into atmospheric haze.

Pipeline
--------
1. Procedural terrain (layered displacement) with ray-cast ground queries so
   nothing floats or clips.
2. Hand-built megastructure with worn metal, panel seams, greebles, an emissive
   inner ring and practical lights.
3. Physically based materials: sand, rock strata, oxidized metal.
4. Cycles (CPU) with AgX, adaptive sampling, OIDN denoise, volumetrics.
5. Saves a .blend and renders a 2.39:1 cinematic still.

Usage
-----
    blender --background --factory-startup --python cinematic_scene.py -- \
        --width 1920 --height 804 --samples 96 \
        --output output/relay07.png --blend output/relay07.blend

    # build + save the .blend only (no render)
    blender --background --factory-startup --python cinematic_scene.py -- --build-only
"""

import argparse
import math
import os
import random
import sys

import bpy
from mathutils import Vector, noise

RNG_SEED = 7
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def parse_args() -> argparse.Namespace:
    argv = []
    if "--" in sys.argv:
        argv = sys.argv[sys.argv.index("--") + 1:]

    p = argparse.ArgumentParser(description="Render the RELAY 07 cinematic still")
    p.add_argument("--width", type=int, default=1920)
    p.add_argument("--height", type=int, default=804)
    p.add_argument("--samples", type=int, default=96)
    p.add_argument("--output", default=os.path.join(BASE_DIR, "output", "relay07.png"))
    p.add_argument("--blend", default=os.path.join(BASE_DIR, "output", "relay07.blend"))
    p.add_argument("--build-only", action="store_true", help="Save the .blend without rendering")
    return p.parse_args(argv)


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
def move_to(obj, collection) -> None:
    for coll in list(obj.users_collection):
        coll.objects.unlink(obj)
    collection.objects.link(obj)


def aim_at(obj, target) -> None:
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def smooth(obj) -> None:
    for poly in obj.data.polygons:
        poly.use_smooth = True


def add_ramp(nt, stops, interpolation="LINEAR"):
    node = nt.nodes.new("ShaderNodeValToRGB")
    ramp = node.color_ramp
    ramp.interpolation = interpolation
    elements = ramp.elements
    elements[0].position = stops[0][0]
    elements[0].color = stops[0][1]
    elements[1].position = stops[1][0]
    elements[1].color = stops[1][1]
    for position, color in stops[2:]:
        element = elements.new(position)
        element.color = color
    return node


def add_bump(nt, height_socket, strength, distance, normal_socket=None):
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = distance
    nt.links.new(height_socket, bump.inputs["Height"])
    if normal_socket is not None:
        nt.links.new(normal_socket, bump.inputs["Normal"])
    return bump


def set_input(node, name, value) -> None:
    if name in node.inputs:
        node.inputs[name].default_value = value


# --------------------------------------------------------------------------
# Materials
# --------------------------------------------------------------------------
def new_material(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat, nt, bsdf


def add_coord(nt):
    texcoord = nt.nodes.new("ShaderNodeTexCoord")
    return texcoord.outputs["Object"]


def make_sand_material():
    mat, nt, bsdf = new_material("Sand")
    coord = add_coord(nt)

    # Large-scale colour variation: pale sand vs darker mineral streaks.
    noise_big = nt.nodes.new("ShaderNodeTexNoise")
    noise_big.inputs["Scale"].default_value = 0.035
    noise_big.inputs["Detail"].default_value = 7.0
    noise_big.inputs["Roughness"].default_value = 0.62
    nt.links.new(coord, noise_big.inputs["Vector"])
    color = add_ramp(nt, [
        (0.20, (0.075, 0.045, 0.024, 1.0)),
        (0.55, (0.24, 0.145, 0.075, 1.0)),
        (0.82, (0.48, 0.315, 0.175, 1.0)),
    ])
    nt.links.new(noise_big.outputs["Fac"], color.inputs["Fac"])

    # Smaller dark patches / compacted sand.
    noise_patch = nt.nodes.new("ShaderNodeTexNoise")
    noise_patch.inputs["Scale"].default_value = 0.35
    noise_patch.inputs["Detail"].default_value = 5.0
    nt.links.new(coord, noise_patch.inputs["Vector"])
    patch = add_ramp(nt, [
        (0.35, (1.0, 1.0, 1.0, 1.0)),
        (0.62, (0.55, 0.45, 0.36, 1.0)),
    ])
    nt.links.new(noise_patch.outputs["Fac"], patch.inputs["Fac"])
    tint = nt.nodes.new("ShaderNodeMixRGB")
    tint.blend_type = "MULTIPLY"
    tint.inputs["Fac"].default_value = 0.55
    nt.links.new(color.outputs["Color"], tint.inputs["Color1"])
    nt.links.new(patch.outputs["Color"], tint.inputs["Color2"])
    nt.links.new(tint.outputs["Color"], bsdf.inputs["Base Color"])

    # Roughness variation.
    noise_rough = nt.nodes.new("ShaderNodeTexNoise")
    noise_rough.inputs["Scale"].default_value = 9.0
    noise_rough.inputs["Detail"].default_value = 4.0
    nt.links.new(coord, noise_rough.inputs["Vector"])
    rough = nt.nodes.new("ShaderNodeMapRange")
    rough.inputs["From Min"].default_value = 0.0
    rough.inputs["From Max"].default_value = 1.0
    rough.inputs["To Min"].default_value = 0.82
    rough.inputs["To Max"].default_value = 0.97
    nt.links.new(noise_rough.outputs["Fac"], rough.inputs["Value"])
    nt.links.new(rough.outputs["Result"], bsdf.inputs["Roughness"])
    set_input(bsdf, "Specular IOR Level", 0.35)

    # Micro grain + wind ripples.
    noise_fine = nt.nodes.new("ShaderNodeTexNoise")
    noise_fine.inputs["Scale"].default_value = 55.0
    noise_fine.inputs["Detail"].default_value = 8.0
    nt.links.new(coord, noise_fine.inputs["Vector"])
    bump = add_bump(nt, noise_fine.outputs["Fac"], 0.35, 0.05)

    ripple = nt.nodes.new("ShaderNodeTexWave")
    ripple.wave_type = "BANDS"
    ripple.bands_direction = "X"
    ripple.inputs["Scale"].default_value = 1.1
    ripple.inputs["Distortion"].default_value = 6.0
    ripple.inputs["Detail"].default_value = 3.0
    nt.links.new(coord, ripple.inputs["Vector"])
    add_bump(nt, ripple.outputs["Fac"], 0.35, 0.08, normal_socket=bump.outputs["Normal"])

    return mat


def make_rock_material(name="Rock"):
    mat, nt, bsdf = new_material(name)
    coord = add_coord(nt)

    # Sedimentary strata: tilted bands with distortion.
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Rotation"].default_value = (0.0, 0.20, 0.35)
    mapping.inputs["Scale"].default_value = (0.12, 0.12, 0.55)
    nt.links.new(coord, mapping.inputs["Vector"])
    strata = nt.nodes.new("ShaderNodeTexWave")
    strata.wave_type = "BANDS"
    strata.bands_direction = "Z"
    strata.inputs["Scale"].default_value = 1.6
    strata.inputs["Distortion"].default_value = 9.0
    strata.inputs["Detail"].default_value = 6.0
    nt.links.new(mapping.outputs["Vector"], strata.inputs["Vector"])
    color = add_ramp(nt, [
        (0.22, (0.060, 0.045, 0.035, 1.0)),
        (0.55, (0.160, 0.115, 0.080, 1.0)),
        (0.82, (0.280, 0.210, 0.150, 1.0)),
    ])
    nt.links.new(strata.outputs["Fac"], color.inputs["Fac"])
    nt.links.new(color.outputs["Color"], bsdf.inputs["Base Color"])

    grit = nt.nodes.new("ShaderNodeTexNoise")
    grit.inputs["Scale"].default_value = 32.0
    grit.inputs["Detail"].default_value = 9.0
    nt.links.new(coord, grit.inputs["Vector"])
    bump = add_bump(nt, grit.outputs["Fac"], 0.55, 0.06)
    add_bump(nt, strata.outputs["Fac"], 0.10, 0.15, normal_socket=bump.outputs["Normal"])

    rough = nt.nodes.new("ShaderNodeMapRange")
    rough.inputs["To Min"].default_value = 0.72
    rough.inputs["To Max"].default_value = 0.92
    nt.links.new(grit.outputs["Fac"], rough.inputs["Value"])
    nt.links.new(rough.outputs["Result"], bsdf.inputs["Roughness"])

    return mat


def make_metal_material():
    mat, nt, bsdf = new_material("RelayMetal")
    coord = add_coord(nt)

    # Base: dark oxidized alloy mottled with rust.
    rust = nt.nodes.new("ShaderNodeTexNoise")
    rust.inputs["Scale"].default_value = 0.55
    rust.inputs["Detail"].default_value = 8.0
    rust.inputs["Roughness"].default_value = 0.65
    nt.links.new(coord, rust.inputs["Vector"])
    base = add_ramp(nt, [
        (0.28, (0.055, 0.052, 0.050, 1.0)),
        (0.50, (0.13, 0.125, 0.115, 1.0)),
        (0.66, (0.30, 0.145, 0.070, 1.0)),
        (0.85, (0.18, 0.080, 0.040, 1.0)),
    ])
    nt.links.new(rust.outputs["Fac"], base.inputs["Fac"])

    # Large filth / weathering stains darken the alloy.
    stain = nt.nodes.new("ShaderNodeTexNoise")
    stain.inputs["Scale"].default_value = 0.06
    stain.inputs["Detail"].default_value = 5.0
    nt.links.new(coord, stain.inputs["Vector"])
    stain_ramp = add_ramp(nt, [
        (0.40, (1.0, 1.0, 1.0, 1.0)),
        (0.70, (0.35, 0.32, 0.30, 1.0)),
    ])
    nt.links.new(stain.outputs["Fac"], stain_ramp.inputs["Fac"])
    mixed = nt.nodes.new("ShaderNodeMixRGB")
    mixed.blend_type = "MULTIPLY"
    mixed.inputs["Fac"].default_value = 0.6
    nt.links.new(base.outputs["Color"], mixed.inputs["Color1"])
    nt.links.new(stain_ramp.outputs["Color"], mixed.inputs["Color2"])

    # Panel seams: sharp bands cut through the base colour.
    seams = nt.nodes.new("ShaderNodeTexWave")
    seams.wave_type = "BANDS"
    seams.bands_direction = "Z"
    seams.inputs["Scale"].default_value = 0.55
    seams.inputs["Distortion"].default_value = 0.4
    nt.links.new(coord, seams.inputs["Vector"])
    seam_mask = add_ramp(nt, [
        (0.46, (1.0, 1.0, 1.0, 1.0)),
        (0.48, (0.25, 0.24, 0.22, 1.0)),
        (0.52, (0.25, 0.24, 0.22, 1.0)),
        (0.54, (1.0, 1.0, 1.0, 1.0)),
    ], interpolation="CONSTANT")
    nt.links.new(seams.outputs["Fac"], seam_mask.inputs["Fac"])
    panels = nt.nodes.new("ShaderNodeMixRGB")
    panels.blend_type = "MULTIPLY"
    panels.inputs["Fac"].default_value = 0.75
    nt.links.new(mixed.outputs["Color"], panels.inputs["Color1"])
    nt.links.new(seam_mask.outputs["Color"], panels.inputs["Color2"])
    nt.links.new(panels.outputs["Color"], bsdf.inputs["Base Color"])

    set_input(bsdf, "Metallic", 0.88)
    rough = nt.nodes.new("ShaderNodeMapRange")
    rough.inputs["To Min"].default_value = 0.32
    rough.inputs["To Max"].default_value = 0.62
    nt.links.new(rust.outputs["Fac"], rough.inputs["Value"])
    nt.links.new(rough.outputs["Result"], bsdf.inputs["Roughness"])

    # Pitting + scratches.
    pits = nt.nodes.new("ShaderNodeTexNoise")
    pits.inputs["Scale"].default_value = 140.0
    pits.inputs["Detail"].default_value = 8.0
    nt.links.new(coord, pits.inputs["Vector"])
    bump = add_bump(nt, pits.outputs["Fac"], 0.22, 0.02)
    add_bump(nt, seams.outputs["Fac"], 0.25, 0.08, normal_socket=bump.outputs["Normal"])

    return mat


def make_mesa_material():
    mat, nt, bsdf = new_material("Mesa")
    coord = add_coord(nt)
    noise_node = nt.nodes.new("ShaderNodeTexNoise")
    noise_node.inputs["Scale"].default_value = 0.012
    noise_node.inputs["Detail"].default_value = 6.0
    nt.links.new(coord, noise_node.inputs["Vector"])
    color = add_ramp(nt, [
        (0.30, (0.075, 0.045, 0.032, 1.0)),
        (0.65, (0.20, 0.115, 0.075, 1.0)),
        (0.85, (0.33, 0.21, 0.14, 1.0)),
    ])
    nt.links.new(noise_node.outputs["Fac"], color.inputs["Fac"])
    nt.links.new(color.outputs["Color"], bsdf.inputs["Base Color"])
    set_input(bsdf, "Roughness", 0.95)
    bump = add_bump(nt, noise_node.outputs["Fac"], 0.4, 0.5)
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_emission_material(name, color, strength):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = color
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


# --------------------------------------------------------------------------
# World
# --------------------------------------------------------------------------
def build_world(scene):
    """Cool ambient fill; the visible sky is an emissive dome mesh."""
    world = bpy.data.worlds.new("NightAmbient")
    world.use_nodes = True
    scene.world = world
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.030, 0.045, 0.080, 1.0)
    bg.inputs["Strength"].default_value = 0.25
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def build_sky_dome(collection):
    """Inward-facing emissive dome with a controlled sunset gradient."""
    mat = bpy.data.materials.new("SkyDome")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emission = nt.nodes.new("ShaderNodeEmission")
    emission.inputs["Strength"].default_value = 1.0

    coord = add_coord(nt)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(coord, sep.inputs["Vector"])
    height = nt.nodes.new("ShaderNodeMapRange")
    height.inputs["From Min"].default_value = -2000.0
    height.inputs["From Max"].default_value = 5000.0
    height.clamp = True
    nt.links.new(sep.outputs["Z"], height.inputs["Value"])

    sky = add_ramp(nt, [
        (0.000, (0.030, 0.022, 0.018, 1.0)),
        (0.260, (0.250, 0.130, 0.070, 1.0)),
        (0.285, (0.720, 0.360, 0.170, 1.0)),
        (0.320, (0.860, 0.470, 0.240, 1.0)),
        (0.420, (0.300, 0.250, 0.280, 1.0)),
        (0.620, (0.080, 0.115, 0.200, 1.0)),
        (1.000, (0.015, 0.030, 0.075, 1.0)),
    ])
    nt.links.new(height.outputs["Result"], sky.inputs["Fac"])
    nt.links.new(sky.outputs["Color"], emission.inputs["Color"])
    nt.links.new(emission.outputs["Emission"], out.inputs["Surface"])

    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=6000.0)
    dome = bpy.context.active_object
    dome.name = "SkyDome"
    dome.data.materials.append(mat)
    smooth(dome)
    if hasattr(dome, "visible_shadow"):
        dome.visible_shadow = False
    move_to(dome, collection)
    return dome


# --------------------------------------------------------------------------
# Terrain + ground queries
# --------------------------------------------------------------------------
def build_terrain(collection, sand_mat):
    bpy.ops.mesh.primitive_grid_add(
        x_subdivisions=320, y_subdivisions=320, size=3200, location=(0, 0, 0)
    )
    terrain = bpy.context.active_object
    terrain.name = "Terrain"
    terrain.data.materials.append(sand_mat)

    dunes_tex = bpy.data.textures.new("DuneTex", type="CLOUDS")
    dunes_tex.noise_scale = 90.0
    dunes_tex.noise_depth = 4
    dunes = terrain.modifiers.new("Dunes", "DISPLACE")
    dunes.texture = dunes_tex
    dunes.strength = 20.0
    dunes.mid_level = 0.5
    dunes.texture_coords = "GLOBAL"

    ridge_tex = bpy.data.textures.new("RidgeTex", type="VORONOI")
    ridge_tex.noise_scale = 200.0
    ridge_tex.distance_metric = "DISTANCE"
    ridges = terrain.modifiers.new("Ridges", "DISPLACE")
    ridges.texture = ridge_tex
    ridges.strength = 9.0
    ridges.mid_level = 0.5
    ridges.texture_coords = "GLOBAL"

    grain_tex = bpy.data.textures.new("GrainTex", type="CLOUDS")
    grain_tex.noise_scale = 5.0
    grain_tex.noise_depth = 2
    grain = terrain.modifiers.new("Grain", "DISPLACE")
    grain.texture = grain_tex
    grain.strength = 0.45
    grain.mid_level = 0.5
    grain.texture_coords = "GLOBAL"

    move_to(terrain, collection)
    bpy.context.view_layer.update()
    return terrain


def ground_height(x, y):
    """Height of the solid ground, skipping the sky dome and haze volume."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    origin = Vector((x, y, 1000.0))
    down = Vector((0.0, 0.0, -1.0))
    for _ in range(4):
        hit = bpy.context.scene.ray_cast(depsgraph, origin, down, distance=2000.0)
        if not hit[0]:
            return 0.0
        hit_object = hit[4]
        if hit_object and hit_object.type == "MESH":
            mat = hit_object.data.materials[0] if hit_object.data.materials else None
            if mat is None or mat.name not in {"DustHaze", "SkyDome"}:
                return hit[1].z
        origin = hit[1] - Vector((0.0, 0.0, 0.05))
    return 0.0


# --------------------------------------------------------------------------
# Rocks
# --------------------------------------------------------------------------
def make_rock(name, height, seed, material, subdivisions=4):
    bpy.ops.mesh.primitive_ico_sphere_add(
        subdivisions=subdivisions, radius=1.0, location=(0, 0, 0)
    )
    rock = bpy.context.active_object
    rock.name = name

    offset = Vector((seed * 12.9, seed * 5.3, seed * 8.7))
    for vert in rock.data.vertices:
        p = vert.co.copy()
        coarse = noise.fractal(p * 1.6 + offset, 1.0, 2.0, 5)
        fine = noise.noise(p * 6.0 + offset)
        vert.co = p * (1.0 + 0.38 * coarse + 0.08 * fine)

    # Non-uniform, slightly tilted blocky proportions.
    rng = random.Random(seed)
    rock.scale = (
        height * rng.uniform(0.55, 0.95),
        height * rng.uniform(0.45, 0.80),
        height * 0.5,
    )
    rock.rotation_euler = (
        math.radians(rng.uniform(-8, 8)),
        math.radians(rng.uniform(-12, 12)),
        math.radians(rng.uniform(0, 360)),
    )
    rock.data.materials.append(material)
    smooth(rock)
    return rock


def scatter_rocks(collection, rock_mat):
    rng = random.Random(RNG_SEED + 11)
    specs = [
        # name, x, y, height (m), bury fraction
        ("ForegroundBoulder", -8.0, -76.0, 5.6, 0.35),
        ("ForegroundRockB", -18.0, -66.0, 3.2, 0.45),
        ("MidRockA", 34.0, -36.0, 4.5, 0.30),
        ("MidRockB", -38.0, -20.0, 5.5, 0.30),
        ("MidRockC", 62.0, 12.0, 6.0, 0.35),
        ("MidRockD", -54.0, 26.0, 4.0, 0.35),
        ("BaseRockA", 46.0, 44.0, 7.0, 0.45),
        ("BaseRockB", -32.0, 52.0, 8.0, 0.45),
        ("BaseRockC", 70.0, 62.0, 5.5, 0.45),
        ("RockE", -24.0, -44.0, 2.0, 0.40),
        ("RockF", 14.0, -54.0, 1.5, 0.45),
        ("RockG", 26.0, -46.0, 1.2, 0.45),
        ("RockH", -46.0, 8.0, 2.6, 0.40),
        ("RockI", 50.0, -10.0, 3.0, 0.40),
        ("RockJ", 20.0, 34.0, 1.8, 0.45),
    ]
    rocks = []
    for name, x, y, height, bury in specs:
        seed = rng.randint(1, 100000)
        rock = make_rock(name, height, seed, rock_mat)
        z = ground_height(x, y)
        rock.location = (x, y, z + height * (0.5 - bury))
        move_to(rock, collection)
        rocks.append(rock)
    return rocks


def scatter_pebbles(collection, rock_mat):
    """Small foreground stones so the sand rewards close inspection."""
    rng = random.Random(RNG_SEED + 31)
    for i in range(80):
        x = rng.uniform(-58.0, 78.0)
        y = rng.uniform(-88.0, -8.0)
        height = rng.uniform(0.08, 0.45)
        if rng.random() < 0.12:
            height = rng.uniform(0.5, 0.8)
        seed = rng.randint(1, 100000)
        pebble = make_rock(f"Pebble.{i:03d}", height, seed, rock_mat, subdivisions=2)
        z = ground_height(x, y)
        pebble.rotation_euler[2] = rng.uniform(0.0, math.tau)
        pebble.location = (x, y, z + height * 0.05)
        move_to(pebble, collection)



# --------------------------------------------------------------------------
# Megastructure
# --------------------------------------------------------------------------
def build_relay(collection, light_collection, metal_mat, glow_mat):
    rng = random.Random(RNG_SEED + 3)
    center_x, center_y = 8.0, 60.0
    ground = ground_height(center_x, center_y)
    radius = 42.0
    tube = 3.6
    center_z = ground + 15.0

    bpy.ops.mesh.primitive_torus_add(
        major_radius=radius,
        minor_radius=tube,
        major_segments=256,
        minor_segments=48,
        location=(center_x, center_y, center_z),
        rotation=(math.radians(90), 0, 0),
    )
    ring = bpy.context.active_object
    ring.name = "RelayRing"
    ring.data.materials.append(metal_mat)
    smooth(ring)
    move_to(ring, collection)

    # Greebles / maintenance pods around the outer circumference.
    for i in range(56):
        theta = 2.0 * math.pi * i / 56.0 + rng.uniform(-0.02, 0.02)
        radial = Vector((math.cos(theta), 0.0, math.sin(theta)))
        pos = Vector((center_x, center_y, center_z)) + radial * (radius + tube * 0.85)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=pos)
        greeble = bpy.context.active_object
        greeble.name = f"RelayPod.{i:02d}"
        greeble.rotation_euler = radial.to_track_quat("Z", "Y").to_euler()
        greeble.scale = (
            rng.uniform(0.5, 1.8),
            rng.uniform(0.8, 2.6),
            rng.uniform(0.4, 1.4),
        )
        greeble.data.materials.append(metal_mat)
        move_to(greeble, collection)

    # Large radial fins break up the silhouette.
    for i in range(12):
        theta = 2.0 * math.pi * i / 12.0
        radial = Vector((math.cos(theta), 0.0, math.sin(theta)))
        pos = Vector((center_x, center_y, center_z)) + radial * (radius + tube * 1.25)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=pos)
        fin = bpy.context.active_object
        fin.name = f"RelayFin.{i:02d}"
        fin.rotation_euler = radial.to_track_quat("Z", "Y").to_euler()
        fin.scale = (
            rng.uniform(1.4, 2.4),
            rng.uniform(0.9, 1.7),
            rng.uniform(1.0, 2.0),
        )
        fin.data.materials.append(metal_mat)
        move_to(fin, collection)

    # Emissive inner ring.
    bpy.ops.mesh.primitive_torus_add(
        major_radius=radius - tube * 0.92,
        minor_radius=0.22,
        major_segments=192,
        minor_segments=8,
        location=(center_x, center_y, center_z),
        rotation=(math.radians(90), 0, 0),
    )
    inner = bpy.context.active_object
    inner.name = "RelayInnerGlow"
    inner.data.materials.append(glow_mat)
    smooth(inner)
    move_to(inner, collection)

    # Practical lights around the inner rim.
    for i in range(8):
        theta = 2.0 * math.pi * i / 8.0
        pos = Vector((
            center_x + (radius - tube) * math.cos(theta),
            center_y,
            center_z + (radius - tube) * math.sin(theta),
        ))
        bpy.ops.object.light_add(type="POINT", location=pos)
        light = bpy.context.active_object
        light.name = f"RelayLamp.{i}"
        light.data.energy = 3500.0
        light.data.color = (1.0, 0.55, 0.24)
        light.data.shadow_soft_size = 1.2
        move_to(light, light_collection)

    # Half-buried landing ring around the base.
    bpy.ops.mesh.primitive_torus_add(
        major_radius=radius + 12.0,
        minor_radius=1.4,
        major_segments=160,
        minor_segments=10,
        location=(center_x, center_y, ground + 0.6),
    )
    landing = bpy.context.active_object
    landing.name = "LandingRing"
    landing.data.materials.append(metal_mat)
    smooth(landing)
    move_to(landing, collection)

    return Vector((center_x, center_y, center_z)), ground


def build_beacons(collection, metal_mat, glow_mat):
    rng = random.Random(RNG_SEED + 5)
    positions = []
    for i in range(7):
        t = i / 6.0
        x = 24.0 - 6.0 * t + rng.uniform(-1.0, 1.0)
        y = -46.0 + 72.0 * t + rng.uniform(-2.0, 2.0)
        positions.append((x, y))

    for i, (x, y) in enumerate(positions):
        z = ground_height(x, y)
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=12, radius=0.16, depth=3.0, location=(x, y, z + 1.5)
        )
        post = bpy.context.active_object
        post.name = f"BeaconPost.{i}"
        post.data.materials.append(metal_mat)
        move_to(post, collection)

        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.13, location=(x, y, z + 3.05))
        bulb = bpy.context.active_object
        bulb.name = f"BeaconLight.{i}"
        bulb.data.materials.append(glow_mat)
        smooth(bulb)
        move_to(bulb, collection)


# --------------------------------------------------------------------------
# Distant landscape
# --------------------------------------------------------------------------
def build_mesas(collection, mesa_mat):
    rng = random.Random(RNG_SEED + 21)
    specs = [
        # x, y, radius, height
        (250, 430, 60, 80),
        (-300, 480, 75, 100),
        (620, 560, 90, 115),
        (-620, 700, 110, 150),
        (120, 820, 140, 170),
        (-160, 980, 190, 200),
        (420, 1050, 220, 190),
        (-520, 1120, 240, 220),
        (760, 1250, 280, 240),
        (40, 1350, 320, 260),
        (-900, 1450, 300, 260),
        (1000, 1600, 360, 300),
        (-180, 1700, 380, 320),
    ]

    for i, (x, y, radius, height) in enumerate(specs):
        base_z = -35.0
        cliff_height = height * 0.68
        seed = i * 7.3 + 3.1

        # Flat-topped cliff core.
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=48,
            radius=1.0,
            depth=1.0,
            location=(x, y, base_z + cliff_height * 0.5),
        )
        cliff = bpy.context.active_object
        cliff.name = f"ButteCliff.{i:02d}"
        for vert in cliff.data.vertices:
            angle = math.atan2(vert.co.y, vert.co.x)
            n = noise.noise(Vector((
                math.cos(angle) * 2.4 + seed,
                math.sin(angle) * 2.4,
                vert.co.z * 3.0 + seed,
            )))
            vert.co.x *= 1.0 + 0.16 * n
            vert.co.y *= 1.0 + 0.16 * n
        cliff.scale = (radius, radius * rng.uniform(0.70, 0.95), cliff_height)
        cliff.rotation_euler = (0.0, 0.0, math.radians(rng.uniform(0, 360)))
        cliff.data.materials.append(mesa_mat)
        move_to(cliff, collection)

        # Talus apron at the base.
        apron_height = height * 0.32
        bpy.ops.mesh.primitive_cone_add(
            vertices=40,
            radius1=radius * rng.uniform(1.35, 1.55),
            radius2=radius * 1.02,
            depth=apron_height,
            location=(x, y, base_z + apron_height * 0.5),
        )
        apron = bpy.context.active_object
        apron.name = f"ButteApron.{i:02d}"
        apron.rotation_euler = (0.0, 0.0, math.radians(rng.uniform(0, 360)))
        apron.data.materials.append(mesa_mat)
        move_to(apron, collection)


# --------------------------------------------------------------------------
# Atmosphere
# --------------------------------------------------------------------------
def build_volume_material():
    mat = bpy.data.materials.new("DustHaze")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    volume = nt.nodes.new("ShaderNodeVolumePrincipled")
    volume.inputs["Color"].default_value = (1.0, 0.86, 0.72, 1.0)
    volume.inputs["Anisotropy"].default_value = 0.55
    nt.links.new(volume.outputs["Volume"], out.inputs["Volume"])

    coord = add_coord(nt)
    noise_node = nt.nodes.new("ShaderNodeTexNoise")
    noise_node.inputs["Scale"].default_value = 0.0025
    noise_node.inputs["Detail"].default_value = 3.0
    noise_node.inputs["Roughness"].default_value = 0.55
    nt.links.new(coord, noise_node.inputs["Vector"])

    variation = nt.nodes.new("ShaderNodeMapRange")
    variation.inputs["To Min"].default_value = 0.50
    variation.inputs["To Max"].default_value = 1.40
    nt.links.new(noise_node.outputs["Fac"], variation.inputs["Value"])

    # Height falloff: dense near the basin floor, thin higher up.
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(coord, sep.inputs["Vector"])
    height = nt.nodes.new("ShaderNodeMapRange")
    height.inputs["From Min"].default_value = -300.0
    height.inputs["From Max"].default_value = 500.0
    height.inputs["To Min"].default_value = 1.0
    height.inputs["To Max"].default_value = 0.15
    nt.links.new(sep.outputs["Z"], height.inputs["Value"])

    combine = nt.nodes.new("ShaderNodeMath")
    combine.operation = "MULTIPLY"
    nt.links.new(variation.outputs["Result"], combine.inputs[0])
    nt.links.new(height.outputs["Result"], combine.inputs[1])

    # Radial fade so the finite volume box leaves no visible seam.
    x_sq = nt.nodes.new("ShaderNodeMath")
    x_sq.operation = "POWER"
    x_sq.inputs[1].default_value = 2.0
    nt.links.new(sep.outputs["X"], x_sq.inputs[0])
    y_sq = nt.nodes.new("ShaderNodeMath")
    y_sq.operation = "POWER"
    y_sq.inputs[1].default_value = 2.0
    nt.links.new(sep.outputs["Y"], y_sq.inputs[0])
    radius_sq = nt.nodes.new("ShaderNodeMath")
    radius_sq.operation = "ADD"
    nt.links.new(x_sq.outputs["Value"], radius_sq.inputs[0])
    nt.links.new(y_sq.outputs["Value"], radius_sq.inputs[1])
    radius = nt.nodes.new("ShaderNodeMath")
    radius.operation = "SQRT"
    nt.links.new(radius_sq.outputs["Value"], radius.inputs[0])
    fade = nt.nodes.new("ShaderNodeMapRange")
    fade.inputs["From Min"].default_value = 700.0
    fade.inputs["From Max"].default_value = 1250.0
    fade.inputs["To Min"].default_value = 1.0
    fade.inputs["To Max"].default_value = 0.0
    nt.links.new(radius.outputs["Value"], fade.inputs["Value"])

    shaped = nt.nodes.new("ShaderNodeMath")
    shaped.operation = "MULTIPLY"
    nt.links.new(combine.outputs["Value"], shaped.inputs[0])
    nt.links.new(fade.outputs["Result"], shaped.inputs[1])

    density = nt.nodes.new("ShaderNodeMath")
    density.operation = "MULTIPLY"
    density.inputs[1].default_value = 0.0007
    nt.links.new(shaped.outputs["Value"], density.inputs[0])
    nt.links.new(density.outputs["Value"], volume.inputs["Density"])

    return mat


def build_atmosphere(collection):
    mat = build_volume_material()
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 300))
    volume = bpy.context.active_object
    volume.name = "Atmosphere"
    volume.scale = (2600.0, 2600.0, 1300.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    volume.data.materials.append(mat)
    move_to(volume, collection)


# --------------------------------------------------------------------------
# Lights
# --------------------------------------------------------------------------
SUN_POS = Vector((-600.0, 1500.0, 260.0))


def build_lights(light_collection):
    bpy.ops.object.light_add(type="SUN", location=SUN_POS)
    sun = bpy.context.active_object
    sun.name = "KeySun"
    sun.data.energy = 5.0
    sun.data.angle = math.radians(1.2)
    sun.data.color = (1.0, 0.62, 0.32)
    aim_at(sun, (0, 0, 0))
    move_to(sun, light_collection)

    # Broad cool fill from behind the camera to reveal metal and sand detail
    # without flattening the backlit key.
    bpy.ops.object.light_add(type="AREA", location=(-70.0, -150.0, 75.0))
    fill = bpy.context.active_object
    fill.name = "SkyFill"
    fill.data.energy = 160000.0
    fill.data.size = 90.0
    fill.data.color = (0.50, 0.65, 1.0)
    aim_at(fill, (8.0, 60.0, 20.0))
    move_to(fill, light_collection)

    # Warm bounce off the sand into the structure's underside.
    bpy.ops.object.light_add(type="AREA", location=(18.0, -25.0, 2.0))
    bounce = bpy.context.active_object
    bounce.name = "SandBounce"
    bounce.data.energy = 70000.0
    bounce.data.size = 120.0
    bounce.data.color = (1.0, 0.58, 0.30)
    aim_at(bounce, (8.0, 60.0, 18.0))
    move_to(bounce, light_collection)

    # Visible setting sun: emission disc + haze scattering.
    sun_mat = make_emission_material("SunDisc", (1.0, 0.55, 0.22, 1.0), 30.0)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=34.0, location=SUN_POS)
    disc = bpy.context.active_object
    disc.name = "SunDisc"
    disc.data.materials.append(sun_mat)
    smooth(disc)
    move_to(disc, light_collection)


# --------------------------------------------------------------------------
# Camera
# --------------------------------------------------------------------------
def build_camera(scene, focus_point, aim_point, ground, collection):
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=focus_point)
    focus = bpy.context.active_object
    focus.name = "FocusTarget"
    move_to(focus, collection)

    bpy.ops.object.empty_add(type="PLAIN_AXES", location=aim_point)
    aim = bpy.context.active_object
    aim.name = "AimTarget"
    move_to(aim, collection)

    bpy.ops.object.camera_add(location=(0.0, -90.0, ground + 2.2))
    camera = bpy.context.active_object
    camera.name = "HeroCamera"
    camera.data.lens = 24.0
    camera.data.sensor_width = 36.0
    camera.data.clip_end = 12000.0
    camera.data.dof.use_dof = True
    camera.data.dof.focus_object = focus
    camera.data.dof.aperture_fstop = 8.0
    camera.data.dof.aperture_blades = 9

    aim_at(camera, aim_point)
    scene.camera = camera
    move_to(camera, collection)
    return camera


# --------------------------------------------------------------------------
# Render configuration
# --------------------------------------------------------------------------
def configure_cycles(scene, args):
    scene.render.engine = "CYCLES"
    cycles = scene.cycles
    cycles.device = "CPU"
    cycles.samples = args.samples
    cycles.use_adaptive_sampling = True
    cycles.adaptive_threshold = 0.012
    cycles.adaptive_min_samples = 0
    cycles.use_denoising = True
    try:
        cycles.denoiser = "OPENIMAGEDENOISE"
    except TypeError:
        pass
    cycles.max_bounces = 8
    cycles.diffuse_bounces = 3
    cycles.glossy_bounces = 3
    cycles.transmission_bounces = 4
    cycles.volume_bounces = 2
    cycles.transparent_max_bounces = 8
    cycles.caustics_reflective = False
    cycles.caustics_refractive = False
    cycles.sample_clamp_indirect = 8.0
    cycles.volume_step_rate = 3.0
    cycles.volume_max_steps = 512
    cycles.use_light_tree = True

    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.use_motion_blur = False

    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "16"
    scene.render.filepath = os.path.abspath(args.output)
    os.makedirs(os.path.dirname(scene.render.filepath), exist_ok=True)

    try:
        scene.view_settings.view_transform = "AgX"
    except TypeError:
        pass
    for look in ("AgX - Medium High Contrast", "AgX - Punchy"):
        try:
            scene.view_settings.look = look
            break
        except TypeError:
            continue
    scene.view_settings.exposure = 0.0


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main():
    args = parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    collections = {}
    for name in ("Environment", "Megastructure", "Rocks", "Atmosphere", "Lights", "Camera"):
        coll = bpy.data.collections.new(name)
        scene.collection.children.link(coll)
        collections[name] = coll

    build_world(scene)
    build_sky_dome(collections["Environment"])

    sand_mat = make_sand_material()
    rock_mat = make_rock_material("RockStrata")
    metal_mat = make_metal_material()
    mesa_mat = make_mesa_material()
    glow_mat = make_emission_material("BeaconGlow", (1.0, 0.38, 0.14, 1.0), 22.0)

    build_terrain(collections["Environment"], sand_mat)
    scatter_rocks(collections["Rocks"], rock_mat)
    scatter_pebbles(collections["Rocks"], rock_mat)
    ring_focus, ring_ground = build_relay(
        collections["Megastructure"], collections["Lights"], metal_mat, glow_mat
    )
    build_beacons(collections["Megastructure"], metal_mat, glow_mat)
    build_mesas(collections["Environment"], mesa_mat)
    build_atmosphere(collections["Atmosphere"])
    build_lights(collections["Lights"])

    aim_point = Vector((ring_focus.x - 14.0, ring_focus.y, ring_focus.z))
    camera_ground = ground_height(0.0, -90.0)
    build_camera(scene, ring_focus, aim_point, camera_ground, collections["Camera"])

    configure_cycles(scene, args)

    blend_path = os.path.abspath(args.blend)
    os.makedirs(os.path.dirname(blend_path), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    print(f"Saved project: {blend_path}")

    if args.build_only:
        print("Build-only mode: skipping render")
        return

    print(f"Rendering {args.width}x{args.height} @ {args.samples} samples (Cycles CPU)...")
    bpy.ops.render.render(write_still=True)
    print(f"Rendered still: {scene.render.filepath}")


if __name__ == "__main__":
    main()
