"""Fog: a heterogeneous scattering volume filling the room.

A box enclosing the scene mesh (padded by ``padding_*`` metres) carries a
Principled Volume whose density is a 3-D noise texture passed through a
colour ramp from ``ramp_dark`` to ``ramp_bright``:

    density(x) = lerp(ramp_dark, ramp_bright, noise(x))

``ramp_bright`` is the severity knob (higher = denser fog). Light from the
scene's emitters and the world scatters inside the volume (2 volume bounces),
so fog brightens towards lamps and windows and veils distant surfaces more
than near ones. Clean and fog renders share everything else.
"""
from __future__ import annotations

import bpy
from mathutils import Vector

from .. import env

NAME = "fog"
DEFAULTS = {
    "ramp_dark": 0.0,
    "noise_scale": 2.0,
    "noise_detail": 8.0,
    "noise_roughness": 0.5,
    "noise_distortion": 0.0,
    "color": [0.95, 0.95, 0.95],
    "anisotropy": 0.0,
    "padding_xy": 0.5,
    "padding_z_top": 0.3,
    "padding_z_bottom": 0.2,
}
LEVEL_KEYS = ("ramp_bright",)

OBJECT_NAME = "D3D_Fog"
MATERIAL_NAME = "D3D_Fog"


def remove_fog() -> None:
    obj = bpy.data.objects.get(OBJECT_NAME)
    if obj is not None:
        bpy.data.objects.remove(obj, do_unlink=True)
    mat = bpy.data.materials.get(MATERIAL_NAME)
    if mat is not None and mat.users == 0:
        bpy.data.materials.remove(mat, do_unlink=True)


def _fog_box(mesh_obj, p):
    corners = [mesh_obj.matrix_world @ Vector(c) for c in mesh_obj.bound_box]
    lo = Vector((min(c.x for c in corners), min(c.y for c in corners), min(c.z for c in corners)))
    hi = Vector((max(c.x for c in corners), max(c.y for c in corners), max(c.z for c in corners)))
    lo.x -= p["padding_xy"]; lo.y -= p["padding_xy"]; lo.z -= p["padding_z_bottom"]
    hi.x += p["padding_xy"]; hi.y += p["padding_xy"]; hi.z += p["padding_z_top"]
    bpy.ops.mesh.primitive_cube_add(location=(lo + hi) * 0.5)
    box = bpy.context.active_object
    box.name = OBJECT_NAME
    box.scale = (hi - lo) / 2.0
    box.display_type = "WIRE"
    return box


def _fog_material(box, p):
    mat = bpy.data.materials.get(MATERIAL_NAME) or bpy.data.materials.new(MATERIAL_NAME)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    texcoord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mapping.vector_type = "POINT"
    noise.noise_dimensions = "3D"
    noise.inputs["Scale"].default_value = p["noise_scale"]
    noise.inputs["Detail"].default_value = p["noise_detail"]
    noise.inputs["Roughness"].default_value = p["noise_roughness"]
    noise.inputs["Distortion"].default_value = p["noise_distortion"]
    ramp.color_ramp.interpolation = "LINEAR"
    while len(ramp.color_ramp.elements) > 2:
        ramp.color_ramp.elements.remove(ramp.color_ramp.elements[-1])
    e0, e1 = ramp.color_ramp.elements[0], ramp.color_ramp.elements[1]
    e0.position, e1.position = 0.0, 1.0
    d0, d1 = float(p["ramp_dark"]), float(p["ramp_bright"])
    e0.color = (d0, d0, d0, 1.0)
    e1.color = (d1, d1, d1, 1.0)
    vol.inputs["Color"].default_value = (*p["color"], 1.0)
    vol.inputs["Anisotropy"].default_value = p["anisotropy"]
    vol.inputs["Emission Strength"].default_value = 0.0
    nt.links.new(texcoord.outputs["Object"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], vol.inputs["Density"])
    nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])
    box.data.materials.clear()
    box.data.materials.append(mat)


def prepare(ctx):
    return {}


def begin_level(ctx, state, params, level):
    remove_fog()
    box = _fog_box(ctx.mesh, params)
    _fog_material(box, params)


def render_frame(ctx, state, params, level, frame, out_path):
    ctx.set_camera(frame)
    env.render_still(out_path)
    return {}


def finish(ctx, state):
    remove_fog()
