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


def add_dust_layer(nt, bsdf, coord, dust_color, dust_roughness=0.92):
    """Coat upward-facing surfaces with wind-blown dust."""
    base_link = bsdf.inputs["Base Color"].links[0]
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], sep.inputs["Vector"])
    facing = nt.nodes.new("ShaderNodeMapRange")
    facing.inputs["From Min"].default_value = 0.15
    facing.inputs["From Max"].default_value = 0.85
    facing.clamp = True
    nt.links.new(sep.outputs["Z"], facing.inputs["Value"])

    break_up = nt.nodes.new("ShaderNodeTexNoise")
    break_up.inputs["Scale"].default_value = 5.5
    break_up.inputs["Detail"].default_value = 7.0
    break_up.inputs["Roughness"].default_value = 0.6
    nt.links.new(coord, break_up.inputs["Vector"])
    modulate = nt.nodes.new("ShaderNodeMapRange")
    modulate.inputs["From Min"].default_value = 0.30
    modulate.inputs["From Max"].default_value = 0.62
    modulate.inputs["To Min"].default_value = 0.15
    modulate.inputs["To Max"].default_value = 1.0
    nt.links.new(break_up.outputs["Fac"], modulate.inputs["Value"])

    mask = nt.nodes.new("ShaderNodeMath")
    mask.operation = "MULTIPLY"
    nt.links.new(facing.outputs["Result"], mask.inputs[0])
    nt.links.new(modulate.outputs["Result"], mask.inputs[1])

    mix = nt.nodes.new("ShaderNodeMixRGB")
    mix.blend_type = "MIX"
    nt.links.new(mask.outputs["Value"], mix.inputs["Fac"])
    nt.links.new(base_link.from_socket, mix.inputs["Color1"])
    mix.inputs["Color2"].default_value = dust_color
    nt.links.new(mix.outputs["Color"], bsdf.inputs["Base Color"])

    rough_source = bsdf.inputs["Roughness"].links[0].from_socket if bsdf.inputs["Roughness"].links else None
    rough_value = 0.75
    inverse = nt.nodes.new("ShaderNodeMath")
    inverse.operation = "SUBTRACT"
    inverse.inputs[0].default_value = 1.0
    nt.links.new(mask.outputs["Value"], inverse.inputs[1])
    keep = nt.nodes.new("ShaderNodeMath")
    keep.operation = "MULTIPLY"
    if rough_source is not None:
        nt.links.new(rough_source, keep.inputs[0])
    else:
        keep.inputs[0].default_value = rough_value
    nt.links.new(inverse.outputs["Value"], keep.inputs[1])
    dust = nt.nodes.new("ShaderNodeMath")
    dust.operation = "MULTIPLY"
    dust.inputs[1].default_value = dust_roughness
    nt.links.new(mask.outputs["Value"], dust.inputs[0])
    total = nt.nodes.new("ShaderNodeMath")
    total.operation = "ADD"
    nt.links.new(keep.outputs["Value"], total.inputs[0])
    nt.links.new(dust.outputs["Value"], total.inputs[1])
    nt.links.new(total.outputs["Value"], bsdf.inputs["Roughness"])
    return mix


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
        (0.18, (0.105, 0.062, 0.034, 1.0)),
        (0.50, (0.320, 0.195, 0.105, 1.0)),
        (0.78, (0.560, 0.365, 0.200, 1.0)),
        (0.95, (0.680, 0.470, 0.290, 1.0)),
    ])
    nt.links.new(noise_big.outputs["Fac"], color.inputs["Fac"])

    # Smaller dark patches / compacted sand.
    noise_patch = nt.nodes.new("ShaderNodeTexNoise")
    noise_patch.inputs["Scale"].default_value = 0.35
    noise_patch.inputs["Detail"].default_value = 5.0
    nt.links.new(coord, noise_patch.inputs["Vector"])
    patch = add_ramp(nt, [
        (0.35, (1.0, 1.0, 1.0, 1.0)),
        (0.62, (0.50, 0.46, 0.42, 1.0)),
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

    # Micro grain + large wind-driven ripples. Ripples are stretched along X so
    # they read as sand waves rather than a regular stripe pattern.
    noise_fine = nt.nodes.new("ShaderNodeTexNoise")
    noise_fine.inputs["Scale"].default_value = 30.0
    noise_fine.inputs["Detail"].default_value = 10.0
    noise_fine.inputs["Roughness"].default_value = 0.72
    nt.links.new(coord, noise_fine.inputs["Vector"])
    bump = add_bump(nt, noise_fine.outputs["Fac"], 0.9, 0.08)

    ripple_map = nt.nodes.new("ShaderNodeMapping")
    ripple_map.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(18.0))
    ripple_map.inputs["Scale"].default_value = (0.55, 2.6, 1.0)
    nt.links.new(coord, ripple_map.inputs["Vector"])
    ripple = nt.nodes.new("ShaderNodeTexWave")
    ripple.wave_type = "BANDS"
    ripple.bands_direction = "X"
    ripple.wave_profile = "SIN"
    ripple.inputs["Scale"].default_value = 1.3
    ripple.inputs["Distortion"].default_value = 12.0
    ripple.inputs["Detail"].default_value = 7.0
    ripple.inputs["Detail Scale"].default_value = 1.6
    nt.links.new(ripple_map.outputs["Vector"], ripple.inputs["Vector"])
    bump = add_bump(nt, ripple.outputs["Fac"], 0.9, 0.10, normal_socket=bump.outputs["Normal"])

    # Broad wind waves (several metres across) for silhouette detail.
    swell_map = nt.nodes.new("ShaderNodeMapping")
    swell_map.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(-8.0))
    swell_map.inputs["Scale"].default_value = (0.35, 1.4, 1.0)
    nt.links.new(coord, swell_map.inputs["Vector"])
    swell = nt.nodes.new("ShaderNodeTexWave")
    swell.wave_type = "BANDS"
    swell.bands_direction = "X"
    swell.inputs["Scale"].default_value = 0.075
    swell.inputs["Distortion"].default_value = 9.0
    swell.inputs["Detail"].default_value = 5.0
    nt.links.new(swell_map.outputs["Vector"], swell.inputs["Vector"])
    bump = add_bump(nt, swell.outputs["Fac"], 0.65, 0.45, normal_socket=bump.outputs["Normal"])

    # Fine secondary ripples with a different wind angle.
    ripple2_map = nt.nodes.new("ShaderNodeMapping")
    ripple2_map.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(-27.0))
    ripple2_map.inputs["Scale"].default_value = (1.2, 0.9, 1.0)
    nt.links.new(coord, ripple2_map.inputs["Vector"])
    ripple2 = nt.nodes.new("ShaderNodeTexWave")
    ripple2.wave_type = "BANDS"
    ripple2.bands_direction = "Y"
    ripple2.inputs["Scale"].default_value = 4.0
    ripple2.inputs["Distortion"].default_value = 8.0
    nt.links.new(ripple2_map.outputs["Vector"], ripple2.inputs["Vector"])
    bump = add_bump(nt, ripple2.outputs["Fac"], 0.35, 0.04, normal_socket=bump.outputs["Normal"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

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
        (0.18, (0.095, 0.068, 0.050, 1.0)),
        (0.52, (0.235, 0.170, 0.115, 1.0)),
        (0.82, (0.390, 0.300, 0.210, 1.0)),
    ])
    nt.links.new(strata.outputs["Fac"], color.inputs["Fac"])
    nt.links.new(color.outputs["Color"], bsdf.inputs["Base Color"])

    grit = nt.nodes.new("ShaderNodeTexNoise")
    grit.inputs["Scale"].default_value = 38.0
    grit.inputs["Detail"].default_value = 10.0
    nt.links.new(coord, grit.inputs["Vector"])
    bump = add_bump(nt, grit.outputs["Fac"], 0.60, 0.07)
    bump = add_bump(nt, strata.outputs["Fac"], 0.12, 0.18, normal_socket=bump.outputs["Normal"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    rough = nt.nodes.new("ShaderNodeMapRange")
    rough.inputs["To Min"].default_value = 0.68
    rough.inputs["To Max"].default_value = 0.90
    nt.links.new(grit.outputs["Fac"], rough.inputs["Value"])
    nt.links.new(rough.outputs["Result"], bsdf.inputs["Roughness"])

    add_dust_layer(nt, bsdf, coord, (0.44, 0.315, 0.195, 1.0), 0.93)

    return mat


def make_metal_material():
    mat, nt, bsdf = new_material("RelayMetal")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    coord = geo.outputs["Position"]

    # Base: dark oxidized alloy mottled with rust.
    rust = nt.nodes.new("ShaderNodeTexNoise")
    rust.inputs["Scale"].default_value = 0.55
    rust.inputs["Detail"].default_value = 8.0
    rust.inputs["Roughness"].default_value = 0.65
    nt.links.new(coord, rust.inputs["Vector"])
    base = add_ramp(nt, [
        (0.25, (0.100, 0.096, 0.092, 1.0)),
        (0.48, (0.220, 0.210, 0.196, 1.0)),
        (0.66, (0.340, 0.195, 0.110, 1.0)),
        (0.86, (0.210, 0.130, 0.085, 1.0)),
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
    seams.inputs["Scale"].default_value = 0.22
    seams.inputs["Distortion"].default_value = 0.6
    nt.links.new(coord, seams.inputs["Vector"])
    seam_mask = add_ramp(nt, [
        (0.470, (1.0, 1.0, 1.0, 1.0)),
        (0.484, (0.08, 0.075, 0.07, 1.0)),
        (0.516, (0.08, 0.075, 0.07, 1.0)),
        (0.530, (1.0, 1.0, 1.0, 1.0)),
    ], interpolation="CONSTANT")
    nt.links.new(seams.outputs["Fac"], seam_mask.inputs["Fac"])
    panels = nt.nodes.new("ShaderNodeMixRGB")
    panels.blend_type = "MULTIPLY"
    panels.inputs["Fac"].default_value = 0.85
    nt.links.new(mixed.outputs["Color"], panels.inputs["Color1"])
    nt.links.new(seam_mask.outputs["Color"], panels.inputs["Color2"])
    nt.links.new(panels.outputs["Color"], bsdf.inputs["Base Color"])

    set_input(bsdf, "Metallic", 0.50)
    rough = nt.nodes.new("ShaderNodeMapRange")
    rough.inputs["To Min"].default_value = 0.42
    rough.inputs["To Max"].default_value = 0.78
    nt.links.new(rust.outputs["Fac"], rough.inputs["Value"])
    nt.links.new(rough.outputs["Result"], bsdf.inputs["Roughness"])

    # Pitting + scratches.
    pits = nt.nodes.new("ShaderNodeTexNoise")
    pits.inputs["Scale"].default_value = 140.0
    pits.inputs["Detail"].default_value = 8.0
    nt.links.new(coord, pits.inputs["Vector"])
    bump = add_bump(nt, pits.outputs["Fac"], 0.22, 0.02)
    bump = add_bump(nt, seams.outputs["Fac"], 0.32, 0.07, normal_socket=bump.outputs["Normal"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    add_dust_layer(nt, bsdf, coord, (0.380, 0.280, 0.180, 1.0), 0.88)

    return mat


def make_suit_material():
    mat, nt, bsdf = new_material("FieldSuit")
    coord = add_coord(nt)
    noise_node = nt.nodes.new("ShaderNodeTexNoise")
    noise_node.inputs["Scale"].default_value = 18.0
    noise_node.inputs["Detail"].default_value = 6.0
    nt.links.new(coord, noise_node.inputs["Vector"])
    color = add_ramp(nt, [
        (0.30, (0.055, 0.058, 0.062, 1.0)),
        (0.70, (0.130, 0.128, 0.122, 1.0)),
    ])
    nt.links.new(noise_node.outputs["Fac"], color.inputs["Fac"])
    nt.links.new(color.outputs["Color"], bsdf.inputs["Base Color"])
    set_input(bsdf, "Roughness", 0.82)
    set_input(bsdf, "Metallic", 0.0)
    set_input(bsdf, "Specular IOR Level", 0.3)
    add_dust_layer(nt, bsdf, coord, (0.30, 0.21, 0.13, 1.0), 0.92)
    return mat


def make_mesa_material():
    mat, nt, bsdf = new_material("Mesa")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    coord = geo.outputs["Position"]

    # Horizontal strata: the read that makes distant rock look sedimentary.
    strata = nt.nodes.new("ShaderNodeTexWave")
    strata.wave_type = "BANDS"
    strata.bands_direction = "Z"
    strata.inputs["Scale"].default_value = 0.055
    strata.inputs["Distortion"].default_value = 5.0
    strata.inputs["Detail"].default_value = 6.0
    strata.inputs["Detail Scale"].default_value = 2.2
    nt.links.new(coord, strata.inputs["Vector"])
    color = add_ramp(nt, [
        (0.16, (0.080, 0.072, 0.068, 1.0)),
        (0.46, (0.235, 0.215, 0.205, 1.0)),
        (0.70, (0.380, 0.350, 0.330, 1.0)),
        (0.88, (0.480, 0.445, 0.420, 1.0)),
    ])
    nt.links.new(strata.outputs["Fac"], color.inputs["Fac"])
    nt.links.new(color.outputs["Color"], bsdf.inputs["Base Color"])

    # Vertical erosion gullies run down the cliffs.
    gully_map = nt.nodes.new("ShaderNodeMapping")
    gully_map.inputs["Scale"].default_value = (5.0, 5.0, 0.28)
    nt.links.new(coord, gully_map.inputs["Vector"])
    gullies = nt.nodes.new("ShaderNodeTexNoise")
    gullies.inputs["Scale"].default_value = 0.6
    gullies.inputs["Detail"].default_value = 7.0
    gullies.inputs["Roughness"].default_value = 0.62
    nt.links.new(gully_map.outputs["Vector"], gullies.inputs["Vector"])
    gully_ramp = add_ramp(nt, [
        (0.30, (0.55, 0.50, 0.46, 1.0)),
        (0.62, (1.0, 1.0, 1.0, 1.0)),
    ])
    nt.links.new(gullies.outputs["Fac"], gully_ramp.inputs["Fac"])
    tint = nt.nodes.new("ShaderNodeMixRGB")
    tint.blend_type = "MULTIPLY"
    tint.inputs["Fac"].default_value = 0.7
    nt.links.new(color.outputs["Color"], tint.inputs["Color1"])
    nt.links.new(gully_ramp.outputs["Color"], tint.inputs["Color2"])
    nt.links.new(tint.outputs["Color"], bsdf.inputs["Base Color"])

    bump = add_bump(nt, strata.outputs["Fac"], 0.22, 0.45)
    bump = add_bump(nt, gullies.outputs["Fac"], 0.35, 0.20, normal_socket=bump.outputs["Normal"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    set_input(bsdf, "Roughness", 0.95)
    add_dust_layer(nt, bsdf, coord, (0.47, 0.360, 0.260, 1.0), 0.95)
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
def sky_radiance(nt, direction, sun_dir):
    """Twilight gradient plus a layered sun halo from a world direction."""
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(direction, sep.inputs["Vector"])
    elevation = nt.nodes.new("ShaderNodeMapRange")
    elevation.inputs["From Min"].default_value = 0.0
    elevation.inputs["From Max"].default_value = 1.0
    elevation.clamp = True
    nt.links.new(sep.outputs["Z"], elevation.inputs["Value"])

    sky = add_ramp(nt, [
        (0.000, (0.60, 0.240, 0.085, 1.0)),
        (0.010, (0.94, 0.440, 0.160, 1.0)),
        (0.032, (0.76, 0.370, 0.230, 1.0)),
        (0.075, (0.36, 0.240, 0.310, 1.0)),
        (0.135, (0.135, 0.155, 0.330, 1.0)),
        (0.220, (0.055, 0.090, 0.240, 1.0)),
        (0.400, (0.024, 0.048, 0.140, 1.0)),
        (0.700, (0.010, 0.022, 0.072, 1.0)),
        (1.000, (0.004, 0.010, 0.036, 1.0)),
    ])
    nt.links.new(elevation.outputs["Result"], sky.inputs["Fac"])

    sun_dir = sun_dir.normalized()
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = sun_dir
    nt.links.new(direction, dot.inputs[0])
    positive = nt.nodes.new("ShaderNodeMath")
    positive.operation = "MAXIMUM"
    positive.inputs[1].default_value = 0.0
    nt.links.new(dot.outputs["Value"], positive.inputs[0])

    def glow(power, gain):
        node = nt.nodes.new("ShaderNodeMath")
        node.operation = "POWER"
        node.inputs[1].default_value = power
        nt.links.new(positive.outputs["Value"], node.inputs[0])
        gain_node = nt.nodes.new("ShaderNodeMath")
        gain_node.operation = "MULTIPLY"
        gain_node.inputs[1].default_value = gain
        nt.links.new(node.outputs["Value"], gain_node.inputs[0])
        return gain_node.outputs["Value"]

    wide = glow(7.0, 0.11)
    halo = glow(300.0, 1.4)
    core = glow(26000.0, 26.0)

    warm = nt.nodes.new("ShaderNodeMixRGB")
    warm.blend_type = "ADD"
    nt.links.new(wide, warm.inputs["Fac"])
    warm.inputs["Color1"].default_value = (0.0, 0.0, 0.0, 1.0)
    warm.inputs["Color2"].default_value = (0.98, 0.42, 0.13, 1.0)

    hot = nt.nodes.new("ShaderNodeMixRGB")
    hot.blend_type = "ADD"
    nt.links.new(warm.outputs["Color"], hot.inputs["Color1"])
    hot.inputs["Color2"].default_value = (1.0, 0.60, 0.28, 1.0)
    nt.links.new(halo, hot.inputs["Fac"])

    bloom = nt.nodes.new("ShaderNodeMixRGB")
    bloom.blend_type = "ADD"
    nt.links.new(hot.outputs["Color"], bloom.inputs["Color1"])
    nt.links.new(core, bloom.inputs["Fac"])
    bloom.inputs["Color2"].default_value = (1.0, 0.90, 0.70, 1.0)

    add = nt.nodes.new("ShaderNodeMixRGB")
    add.blend_type = "ADD"
    add.inputs["Fac"].default_value = 1.0
    nt.links.new(sky.outputs["Color"], add.inputs["Color1"])
    nt.links.new(bloom.outputs["Color"], add.inputs["Color2"])
    return add.outputs["Color"]


def build_world(scene):
    """Cool sky ambient; the visible sky is a camera-only backdrop dome."""
    world = bpy.data.worlds.new("DustAmbient")
    world.use_nodes = True
    scene.world = world
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.030, 0.050, 0.095, 1.0)
    bg.inputs["Strength"].default_value = 0.30
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def build_sky_dome(collection, center):
    """Backdrop only: visible to camera, but does not light the scene."""
    mat = bpy.data.materials.new("RelaySky")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emission = nt.nodes.new("ShaderNodeEmission")
    emission.inputs["Strength"].default_value = 1.0

    coord = add_coord(nt)
    direction = nt.nodes.new("ShaderNodeVectorMath")
    direction.operation = "NORMALIZE"
    nt.links.new(coord, direction.inputs[0])
    sun_dir = (SUN_POS - Vector(center)).normalized()
    color = sky_radiance(nt, direction.outputs["Vector"], sun_dir)
    nt.links.new(color, emission.inputs["Color"])
    nt.links.new(emission.outputs["Emission"], out.inputs["Surface"])

    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=128, ring_count=64, radius=9000.0, location=center
    )
    dome = bpy.context.active_object
    dome.name = "SkyDome"
    dome.data.materials.append(mat)
    smooth(dome)
    for attr in (
        "visible_diffuse",
        "visible_glossy",
        "visible_transmission",
        "visible_volume_scatter",
        "visible_shadow",
    ):
        if hasattr(dome, attr):
            setattr(dome, attr, False)
    move_to(dome, collection)
    return dome


# --------------------------------------------------------------------------
# Terrain + ground queries
# --------------------------------------------------------------------------
def build_terrain(collection, sand_mat):
    bpy.ops.mesh.primitive_grid_add(
        x_subdivisions=512, y_subdivisions=512, size=3200, location=(0, 0, 0)
    )
    terrain = bpy.context.active_object
    terrain.name = "Terrain"
    terrain.data.materials.append(sand_mat)

    dunes_tex = bpy.data.textures.new("DuneTex", type="CLOUDS")
    dunes_tex.noise_scale = 130.0
    dunes_tex.noise_depth = 4
    dunes = terrain.modifiers.new("Dunes", "DISPLACE")
    dunes.texture = dunes_tex
    dunes.strength = 20.0
    dunes.mid_level = 0.5
    dunes.texture_coords = "GLOBAL"

    swell_tex = bpy.data.textures.new("SwellTex", type="CLOUDS")
    swell_tex.noise_scale = 620.0
    swell_tex.noise_depth = 3
    swells = terrain.modifiers.new("Swells", "DISPLACE")
    swells.texture = swell_tex
    swells.strength = 28.0
    swells.mid_level = 0.5
    swells.texture_coords = "GLOBAL"

    ridge_tex = bpy.data.textures.new("RidgeTex", type="VORONOI")
    ridge_tex.noise_scale = 320.0
    ridge_tex.distance_metric = "DISTANCE"
    ridges = terrain.modifiers.new("Ridges", "DISPLACE")
    ridges.texture = ridge_tex
    ridges.strength = 14.0
    ridges.mid_level = 0.5
    ridges.texture_coords = "GLOBAL"

    grain_tex = bpy.data.textures.new("GrainTex", type="CLOUDS")
    grain_tex.noise_scale = 7.0
    grain_tex.noise_depth = 2
    grain = terrain.modifiers.new("Grain", "DISPLACE")
    grain.texture = grain_tex
    grain.strength = 0.4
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
            if mat is None or mat.name not in {"DustHaze", "RelaySky"}:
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
        ("ForegroundBoulder", -13.0, -56.0, 3.6, 0.42),
        ("ForegroundRockB", -19.5, -51.0, 2.3, 0.45),
        ("ForegroundRockC", -7.5, -47.0, 1.5, 0.45),
        ("ForegroundRockD", 12.0, -50.0, 1.2, 0.48),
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
    radius = 46.0
    tube = 4.6
    center_z = ground + 6.0

    bpy.ops.mesh.primitive_torus_add(
        major_radius=radius,
        minor_radius=tube,
        major_segments=320,
        minor_segments=64,
        location=(center_x, center_y, center_z),
        rotation=(math.radians(90), 0, 0),
    )
    ring = bpy.context.active_object
    ring.name = "RelayRing"
    ring.data.materials.append(metal_mat)
    smooth(ring)
    move_to(ring, collection)

    # Armor ribs wrapping the main tube: they make the 92 m diameter legible.
    for i in range(46):
        theta = 2.0 * math.pi * i / 46.0
        radial = Vector((math.cos(theta), 0.0, math.sin(theta)))
        pos = Vector((center_x, center_y, center_z)) + radial * radius
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=pos)
        rib = bpy.context.active_object
        rib.name = f"RelayRib.{i:02d}"
        rib.rotation_euler = radial.to_track_quat("Z", "Y").to_euler()
        rib.scale = (1.5, tube * 2.02, tube * 2.02)
        rib.data.materials.append(metal_mat)
        move_to(rib, collection)

    # Second, smaller ring set deep behind the main one: gives the portal
    # interior real parallax and reads as a machine rather than a hoop.
    inner_radius = 31.0
    inner_y = center_y + 30.0
    bpy.ops.mesh.primitive_torus_add(
        major_radius=inner_radius,
        minor_radius=1.8,
        major_segments=192,
        minor_segments=24,
        location=(center_x, inner_y, center_z),
        rotation=(math.radians(90), 0, 0),
    )
    inner_ring = bpy.context.active_object
    inner_ring.name = "RelayInnerRing"
    inner_ring.data.materials.append(metal_mat)
    smooth(inner_ring)
    move_to(inner_ring, collection)

    # Diagonal trusses tying the two rings together.
    for i in range(16):
        theta = 2.0 * math.pi * i / 16.0 + 0.1
        start = Vector((
            center_x + radius * math.cos(theta),
            center_y,
            center_z + radius * math.sin(theta),
        ))
        end = Vector((
            center_x + inner_radius * math.cos(theta),
            inner_y,
            center_z + inner_radius * math.sin(theta),
        ))
        direction = end - start
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=10,
            radius=0.55,
            depth=direction.length,
            location=(start + end) * 0.5,
        )
        truss = bpy.context.active_object
        truss.name = f"RelayTruss.{i:02d}"
        truss.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
        truss.data.materials.append(metal_mat)
        smooth(truss)
        move_to(truss, collection)

    # Maintenance pods around the outer circumference.
    for i in range(64):
        theta = 2.0 * math.pi * i / 64.0 + rng.uniform(-0.02, 0.02)
        radial = Vector((math.cos(theta), 0.0, math.sin(theta)))
        pos = Vector((center_x, center_y, center_z)) + radial * (radius + tube * 0.82)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=pos)
        greeble = bpy.context.active_object
        greeble.name = f"RelayPod.{i:02d}"
        greeble.rotation_euler = radial.to_track_quat("Z", "Y").to_euler()
        greeble.scale = (
            rng.uniform(0.7, 2.2),
            rng.uniform(1.2, 3.6),
            rng.uniform(0.6, 1.8),
        )
        greeble.data.materials.append(metal_mat)
        move_to(greeble, collection)

    # Eight heavy service modules: the strongest scale cue on the ring.
    for i in range(8):
        theta = 2.0 * math.pi * i / 8.0 + math.radians(22.5)
        radial = Vector((math.cos(theta), 0.0, math.sin(theta)))
        pos = Vector((center_x, center_y, center_z)) + radial * (radius + tube * 1.15)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=pos)
        module = bpy.context.active_object
        module.name = f"RelayModule.{i:02d}"
        module.rotation_euler = radial.to_track_quat("Z", "Y").to_euler()
        module.scale = (
            rng.uniform(7.0, 9.5),
            rng.uniform(6.0, 8.5),
            rng.uniform(5.0, 7.0),
        )
        module.data.materials.append(metal_mat)
        move_to(module, collection)

        # A pair of vent caps on each module.
        for side in (-1.0, 1.0):
            cap_pos = pos + radial * 4.2 + Vector((0.0, side * 2.4, 0.0))
            bpy.ops.mesh.primitive_cylinder_add(
                vertices=16, radius=1.15, depth=0.8, location=cap_pos
            )
            cap = bpy.context.active_object
            cap.name = f"RelayVent.{i:02d}.{0 if side < 0 else 1}"
            cap.rotation_euler = radial.to_track_quat("Z", "Y").to_euler()
            cap.data.materials.append(metal_mat)
            smooth(cap)
            move_to(cap, collection)

    # Large radial fins break up the silhouette.
    for i in range(12):
        theta = 2.0 * math.pi * i / 12.0
        radial = Vector((math.cos(theta), 0.0, math.sin(theta)))
        pos = Vector((center_x, center_y, center_z)) + radial * (radius + tube * 1.45)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=pos)
        fin = bpy.context.active_object
        fin.name = f"RelayFin.{i:02d}"
        fin.rotation_euler = radial.to_track_quat("Z", "Y").to_euler()
        fin.scale = (
            rng.uniform(1.8, 3.0),
            rng.uniform(1.1, 2.0),
            rng.uniform(1.4, 2.6),
        )
        fin.data.materials.append(metal_mat)
        move_to(fin, collection)

    # Emissive inner rim: a thin hot line that catches the eye at distance.
    bpy.ops.mesh.primitive_torus_add(
        major_radius=radius - tube * 0.92,
        minor_radius=0.24,
        major_segments=256,
        minor_segments=8,
        location=(center_x, center_y, center_z),
        rotation=(math.radians(90), 0, 0),
    )
    inner = bpy.context.active_object
    inner.name = "RelayInnerGlow"
    inner.data.materials.append(glow_mat)
    smooth(inner)
    move_to(inner, collection)

    # Navigation beacons along the outer arc.
    for i in range(22):
        theta = math.radians(-18.0) + math.radians(216.0) * i / 21.0
        pos = Vector((
            center_x + (radius + tube * 1.05) * math.cos(theta),
            center_y - 1.2,
            center_z + (radius + tube * 1.05) * math.sin(theta),
        ))
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.33, location=pos)
        marker = bpy.context.active_object
        marker.name = f"RelayMarker.{i:02d}"
        marker.data.materials.append(glow_mat)
        smooth(marker)
        move_to(marker, collection)

    # Practical lights around the inner rim.
    for i in range(8):
        theta = 2.0 * math.pi * i / 8.0
        pos = Vector((
            center_x + (radius - tube) * math.cos(theta),
            center_y - 2.5,
            center_z + (radius - tube) * math.sin(theta),
        ))
        bpy.ops.object.light_add(type="POINT", location=pos)
        light = bpy.context.active_object
        light.name = f"RelayLamp.{i}"
        light.data.energy = 2200.0
        light.data.color = (1.0, 0.55, 0.24)
        light.data.shadow_soft_size = 1.2
        move_to(light, light_collection)

    # Collapsed foundation slabs where the ring cuts the sand.
    for side in (-1.0, 1.0):
        for i in range(5):
            bx = center_x + side * (radius + rng.uniform(-9.0, 12.0))
            by = center_y + rng.uniform(-10.0, 10.0)
            bz = ground_height(bx, by)
            bpy.ops.mesh.primitive_cube_add(
                size=1.0,
                location=(bx, by, bz - rng.uniform(0.5, 1.8)),
            )
            slab = bpy.context.active_object
            slab.name = f"RelaySlab.{0 if side < 0 else 1}.{i}"
            slab.rotation_euler = (
                math.radians(rng.uniform(-6, 6)),
                math.radians(rng.uniform(-6, 6)),
                math.radians(rng.uniform(0, 60)),
            )
            slab.scale = (
                rng.uniform(7.0, 14.0),
                rng.uniform(4.0, 9.0),
                rng.uniform(2.0, 4.0),
            )
            slab.data.materials.append(metal_mat)
            move_to(slab, collection)

    return Vector((center_x, center_y, center_z + 12.0)), ground


def build_beacons(collection, light_collection, metal_mat, glow_mat):
    rng = random.Random(RNG_SEED + 5)
    positions = []
    for i in range(6):
        t = i / 5.0
        x = 20.0 - 7.0 * t + rng.uniform(-0.8, 0.8)
        y = -58.0 + 50.0 * t + rng.uniform(-1.5, 1.5)
        positions.append((x, y))

    for i, (x, y) in enumerate(positions):
        z = ground_height(x, y)
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=12, radius=0.17, depth=3.2, location=(x, y, z + 1.6)
        )
        post = bpy.context.active_object
        post.name = f"BeaconPost.{i}"
        post.data.materials.append(metal_mat)
        move_to(post, collection)

        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.15, location=(x, y, z + 3.28))
        bulb = bpy.context.active_object
        bulb.name = f"BeaconLight.{i}"
        bulb.data.materials.append(glow_mat)
        smooth(bulb)
        move_to(bulb, collection)

        if i % 2 == 0:
            bpy.ops.object.light_add(type="POINT", location=(x, y, z + 3.3))
            lamp = bpy.context.active_object
            lamp.name = f"BeaconLamp.{i}"
            lamp.data.energy = 90.0
            lamp.data.color = (1.0, 0.48, 0.18)
            lamp.data.shadow_soft_size = 0.25
            move_to(lamp, light_collection)


def build_survey_team(collection, light_collection, metal_mat, suit_mat, glow_mat):
    """A rover and two figures: the human-scale counterweight to the relay."""
    rng = random.Random(RNG_SEED + 41)
    x, y = 23.0, -36.0
    z = ground_height(x, y)

    def box(name, size, offset, material, rotation=(0.0, 0.0, 0.0)):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(x + offset[0], y + offset[1], z + offset[2]))
        obj = bpy.context.active_object
        obj.name = name
        obj.scale = size
        obj.rotation_euler = rotation
        obj.data.materials.append(material)
        move_to(obj, collection)
        return obj

    def cylinder(name, radius, depth, offset, material, rotation=(0.0, 0.0, 0.0), vertices=16):
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=vertices, radius=radius, depth=depth,
            location=(x + offset[0], y + offset[1], z + offset[2]),
        )
        obj = bpy.context.active_object
        obj.name = name
        obj.rotation_euler = rotation
        obj.data.materials.append(material)
        smooth(obj)
        move_to(obj, collection)
        return obj

    box("RoverChassis", (4.7, 2.3, 1.15), (0.0, 0.0, 1.35), metal_mat)
    box("RoverCab", (2.3, 2.0, 1.25), (-0.5, -0.3, 2.35), metal_mat,
        (0.0, 0.0, math.radians(-4.0)))
    box("RoverSolar", (3.0, 1.9, 0.08), (0.5, 0.4, 3.08), metal_mat,
        (math.radians(6.0), 0.0, 0.0))
    box("RoverBumper", (4.9, 0.4, 0.35), (0.0, -1.25, 0.95), metal_mat)

    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cylinder(
                f"RoverWheel.{0 if sx < 0 else 1}.{0 if sy < 0 else 1}",
                0.78, 0.52, (sx * 1.65, sy * 1.05, 0.78), metal_mat,
                (math.radians(90.0), 0.0, 0.0), vertices=20,
            )

    cylinder("RoverMast", 0.09, 2.6, (1.4, 0.6, 4.1), metal_mat)
    box("RoverCamera", (0.55, 0.4, 0.4), (1.4, 0.6, 5.45), metal_mat)
    box("RoverAntenna", (0.05, 0.05, 1.6), (1.75, 0.9, 4.3), metal_mat)

    for sx in (-1.0, 1.0):
        bpy.ops.mesh.primitive_uv_sphere_add(
            radius=0.16, location=(x + sx * 0.75, y - 1.42, z + 1.55)
        )
        lamp = bpy.context.active_object
        lamp.name = f"RoverHeadlight.{0 if sx < 0 else 1}"
        lamp.data.materials.append(glow_mat)
        smooth(lamp)
        move_to(lamp, collection)

        bpy.ops.object.light_add(type="SPOT", location=(x + sx * 0.75, y - 1.5, z + 1.55))
        spot = bpy.context.active_object
        spot.name = f"RoverBeam.{0 if sx < 0 else 1}"
        spot.data.energy = 450.0
        spot.data.color = (1.0, 0.82, 0.58)
        spot.data.spot_size = math.radians(38.0)
        spot.data.spot_blend = 0.5
        spot.data.shadow_soft_size = 0.08
        aim_at(spot, (x + sx * 5.0, y - 26.0, z + 0.2))
        move_to(spot, light_collection)

    # Two field figures beside the rover.
    for i, (fx, fy, heading) in enumerate((
        (19.6, -33.2, math.radians(150.0)),
        (21.0, -34.4, math.radians(205.0)),
    )):
        fz = ground_height(fx, fy)

        def suit_part(name, radius, depth, dz, material, rotation=(0.0, 0.0, 0.0)):
            bpy.ops.mesh.primitive_cylinder_add(
                vertices=14, radius=radius, depth=depth, location=(fx, fy, fz + dz)
            )
            obj = bpy.context.active_object
            obj.name = name
            obj.rotation_euler = (0.0, 0.0, heading)
            obj.data.materials.append(material)
            smooth(obj)
            move_to(obj, collection)
            return obj

        suit_part(f"FigureLegs.{i}", 0.32, 0.95, 0.50, suit_mat)
        suit_part(f"FigureTorso.{i}", 0.30, 1.05, 1.48, suit_mat)
        bpy.ops.mesh.primitive_uv_sphere_add(
            radius=0.23, location=(fx, fy, fz + 2.16)
        )
        helmet = bpy.context.active_object
        helmet.name = f"FigureHelmet.{i}"
        helmet.scale = (1.0, 0.92, 1.05)
        helmet.data.materials.append(metal_mat)
        smooth(helmet)
        move_to(helmet, collection)

        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(fx, fy + 0.30, fz + 1.52))
        pack = bpy.context.active_object
        pack.name = f"FigurePack.{i}"
        pack.scale = (0.42, 0.24, 0.66)
        pack.rotation_euler = (0.0, 0.0, heading)
        pack.data.materials.append(suit_mat)
        move_to(pack, collection)

        bpy.ops.mesh.primitive_uv_sphere_add(
            radius=0.09, location=(fx + 0.35, fy - 0.15, fz + 1.55)
        )
        hand_lamp = bpy.context.active_object
        hand_lamp.name = f"FigureLamp.{i}"
        hand_lamp.data.materials.append(glow_mat)
        smooth(hand_lamp)
        move_to(hand_lamp, collection)

        if i == 0:
            bpy.ops.object.light_add(type="POINT", location=(fx + 0.35, fy - 0.15, fz + 1.55))
            glow_light = bpy.context.active_object
            glow_light.name = "FigureLampLight"
            glow_light.data.energy = 28.0
            glow_light.data.color = (1.0, 0.55, 0.22)
            glow_light.data.shadow_soft_size = 0.15
            move_to(glow_light, light_collection)


# --------------------------------------------------------------------------
# Distant landscape
# --------------------------------------------------------------------------
def build_mesas(collection, mesa_mat):
    rng = random.Random(RNG_SEED + 21)
    specs = [
        # x, y, radius, height
        (-900, 1500, 220, 320),
        (1100, 1450, 260, 360),
        (-1500, 2200, 320, 380),
        (1600, 2100, 350, 400),
        (0, 2400, 420, 460),
        (-700, 3000, 480, 520),
        (1200, 2800, 460, 500),
    ]

    for i, (x, y, radius, height) in enumerate(specs):
        base_z = -35.0
        cliff_height = height * 0.68
        seed = i * 7.3 + 3.1

        # Flat-topped cliff core, slightly tapered and eroded.
        bpy.ops.mesh.primitive_cone_add(
            vertices=64,
            radius1=1.0,
            radius2=0.88,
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
            m = noise.noise(Vector((
                math.cos(angle) * 7.0 + seed,
                math.sin(angle) * 7.0,
                vert.co.z * 9.0 + seed,
            )))
            vert.co.x *= 1.0 + 0.22 * n + 0.06 * m
            vert.co.y *= 1.0 + 0.22 * n + 0.06 * m
        cliff.scale = (radius, radius * rng.uniform(0.70, 0.95), cliff_height)
        cliff.rotation_euler = (0.0, 0.0, math.radians(rng.uniform(0, 360)))
        cliff.data.materials.append(mesa_mat)
        smooth(cliff)
        move_to(cliff, collection)

        # Eroded ribs / buttresses on the cliff face.
        for k in range(3):
            theta = rng.uniform(0.0, math.tau)
            radial = Vector((math.cos(theta), math.sin(theta), 0.0))
            bpy.ops.mesh.primitive_cube_add(
                size=1.0,
                location=(
                    x + radial.x * radius * 0.92,
                    y + radial.y * radius * 0.92,
                    base_z + cliff_height * rng.uniform(0.25, 0.65),
                ),
            )
            spur = bpy.context.active_object
            spur.name = f"ButteSpur.{i:02d}.{k}"
            spur.rotation_euler = radial.to_track_quat("Z", "Y").to_euler()
            spur.scale = (
                rng.uniform(0.10, 0.22) * radius,
                rng.uniform(0.06, 0.12) * radius,
                rng.uniform(0.18, 0.32) * cliff_height,
            )
            spur.data.materials.append(mesa_mat)
            move_to(spur, collection)

        # Hard caprock slab at the rim.
        cap_height = height * 0.03
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=64,
            radius=radius * 1.0,
            depth=cap_height,
            location=(x, y, base_z + cliff_height - cap_height * 0.35),
        )
        cap = bpy.context.active_object
        cap.name = f"ButteCap.{i:02d}"
        cap.rotation_euler = (0.0, 0.0, math.radians(rng.uniform(0, 360)))
        cap.data.materials.append(mesa_mat)
        move_to(cap, collection)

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
    volume.inputs["Color"].default_value = (0.94, 0.90, 0.86, 1.0)
    volume.inputs["Anisotropy"].default_value = 0.78
    nt.links.new(volume.outputs["Volume"], out.inputs["Volume"])

    geo = nt.nodes.new("ShaderNodeNewGeometry")
    coord = geo.outputs["Position"]
    noise_node = nt.nodes.new("ShaderNodeTexNoise")
    noise_node.inputs["Scale"].default_value = 0.004
    noise_node.inputs["Detail"].default_value = 4.0
    noise_node.inputs["Roughness"].default_value = 0.6
    nt.links.new(coord, noise_node.inputs["Vector"])

    variation = nt.nodes.new("ShaderNodeMapRange")
    variation.inputs["To Min"].default_value = 0.45
    variation.inputs["To Max"].default_value = 1.55
    nt.links.new(noise_node.outputs["Fac"], variation.inputs["Value"])

    # Height falloff: dusty near the basin floor, thinning with altitude.
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(coord, sep.inputs["Vector"])
    height = nt.nodes.new("ShaderNodeMapRange")
    height.inputs["From Min"].default_value = -50.0
    height.inputs["From Max"].default_value = 420.0
    height.inputs["To Min"].default_value = 1.0
    height.inputs["To Max"].default_value = 0.06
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
    fade.inputs["From Min"].default_value = 1500.0
    fade.inputs["From Max"].default_value = 2150.0
    fade.inputs["To Min"].default_value = 1.0
    fade.inputs["To Max"].default_value = 0.0
    nt.links.new(radius.outputs["Value"], fade.inputs["Value"])

    shaped = nt.nodes.new("ShaderNodeMath")
    shaped.operation = "MULTIPLY"
    nt.links.new(combine.outputs["Value"], shaped.inputs[0])
    nt.links.new(fade.outputs["Result"], shaped.inputs[1])

    density = nt.nodes.new("ShaderNodeMath")
    density.operation = "MULTIPLY"
    density.inputs[1].default_value = 0.00018
    nt.links.new(shaped.outputs["Value"], density.inputs[0])
    nt.links.new(density.outputs["Value"], volume.inputs["Density"])

    return mat


def build_atmosphere(collection):
    mat = build_volume_material()
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 350))
    volume = bpy.context.active_object
    volume.name = "Atmosphere"
    volume.scale = (4400.0, 4400.0, 1300.0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    volume.data.materials.append(mat)
    move_to(volume, collection)


# --------------------------------------------------------------------------
# Lights
# --------------------------------------------------------------------------
SUN_POS = Vector((-800.0, 1500.0, 430.0))


def build_lights(light_collection):
    bpy.ops.object.light_add(type="SUN", location=SUN_POS)
    sun = bpy.context.active_object
    sun.name = "KeySun"
    sun.data.energy = 16.0
    sun.data.angle = math.radians(0.9)
    sun.data.color = (1.0, 0.58, 0.28)
    aim_at(sun, (0, 0, 0))
    move_to(sun, light_collection)

    # Broad cool fill from behind the camera to reveal metal and sand detail
    # without flattening the backlit key.
    bpy.ops.object.light_add(type="AREA", location=(-70.0, -150.0, 75.0))
    fill = bpy.context.active_object
    fill.name = "SkyFill"
    fill.data.energy = 110000.0
    fill.data.size = 110.0
    fill.data.color = (0.40, 0.58, 1.0)
    aim_at(fill, (8.0, 60.0, 20.0))
    move_to(fill, light_collection)

    # Warm bounce off the sand into the structure's underside.
    bpy.ops.object.light_add(type="AREA", location=(18.0, -25.0, 2.0))
    bounce = bpy.context.active_object
    bounce.name = "SandBounce"
    bounce.data.energy = 40000.0
    bounce.data.size = 120.0
    bounce.data.color = (1.0, 0.58, 0.30)
    aim_at(bounce, (8.0, 60.0, 18.0))
    move_to(bounce, light_collection)

    # Visible setting sun: a small resolving disc inside the shader halo.
    sun_mat = make_emission_material("SunDisc", (1.0, 0.62, 0.30, 1.0), 40.0)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=16.0, location=SUN_POS)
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

    bpy.ops.object.camera_add(location=(0.0, -90.0, ground + 4.5))
    camera = bpy.context.active_object
    camera.name = "HeroCamera"
    camera.data.lens = 24.0
    camera.data.sensor_width = 36.0
    camera.data.clip_end = 12000.0
    camera.data.dof.use_dof = True
    camera.data.dof.focus_object = focus
    camera.data.dof.aperture_fstop = 11.0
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
    for look in ("AgX - Punchy", "AgX - Medium High Contrast"):
        try:
            scene.view_settings.look = look
            break
        except TypeError:
            continue
    scene.view_settings.exposure = -0.3


def configure_compositor(scene):
    """Fog-glow bloom so the sun and practicals bloom like a real lens."""
    try:
        scene.use_nodes = True
        if hasattr(scene, "compositing_node_group"):
            tree = bpy.data.node_groups.new("RelayCompositor", "CompositorNodeTree")
            scene.compositing_node_group = tree
            output = tree.nodes.new("NodeGroupOutput")
            tree.interface.new_socket(
                name="Image", in_out="OUTPUT", socket_type="NodeSocketColor"
            )
            layers = tree.nodes.new("CompositorNodeRLayers")
            glare = tree.nodes.new("CompositorNodeGlare")
            glare.inputs["Type"].default_value = "Fog Glow"
            glare.inputs["Quality"].default_value = "High"
            glare.inputs["Threshold"].default_value = 2.0
            glare.inputs["Size"].default_value = 0.7
            glare.inputs["Strength"].default_value = 0.25
            tree.links.new(layers.outputs["Image"], glare.inputs["Image"])
            tree.links.new(glare.outputs["Image"], output.inputs["Image"])
        else:
            tree = scene.node_tree
            tree.nodes.clear()
            layers = tree.nodes.new("CompositorNodeRLayers")
            glare = tree.nodes.new("CompositorNodeGlare")
            glare.glare_type = "FOG_GLOW"
            glare.quality = "HIGH"
            glare.threshold = 1.1
            glare.size = 8
            glare.mix = -0.55
            comp = tree.nodes.new("CompositorNodeComposite")
            tree.links.new(layers.outputs["Image"], glare.inputs["Image"])
            tree.links.new(glare.outputs["Image"], comp.inputs["Image"])
    except Exception as exc:  # compositor layout changes between versions
        print(f"Compositor setup skipped: {exc}")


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

    sand_mat = make_sand_material()
    rock_mat = make_rock_material("RockStrata")
    metal_mat = make_metal_material()
    suit_mat = make_suit_material()
    mesa_mat = make_mesa_material()
    glow_mat = make_emission_material("BeaconGlow", (1.0, 0.42, 0.16, 1.0), 40.0)

    build_terrain(collections["Environment"], sand_mat)
    scatter_rocks(collections["Rocks"], rock_mat)
    scatter_pebbles(collections["Rocks"], rock_mat)
    ring_focus, ring_ground = build_relay(
        collections["Megastructure"], collections["Lights"], metal_mat, glow_mat
    )
    build_beacons(collections["Megastructure"], collections["Lights"], metal_mat, glow_mat)
    build_survey_team(
        collections["Megastructure"], collections["Lights"], metal_mat, suit_mat, glow_mat
    )
    build_mesas(collections["Environment"], mesa_mat)
    build_atmosphere(collections["Atmosphere"])
    build_lights(collections["Lights"])

    aim_point = Vector((ring_focus.x - 14.0, ring_focus.y, ring_focus.z - 1.0))
    camera_ground = ground_height(0.0, -90.0)
    camera = build_camera(scene, ring_focus, aim_point, camera_ground, collections["Camera"])
    build_sky_dome(collections["Environment"], camera.location)

    configure_cycles(scene, args)
    configure_compositor(scene)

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
