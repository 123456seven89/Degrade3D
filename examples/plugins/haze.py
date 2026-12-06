"""Example scene-side plugin: homogeneous haze (runs inside Blender).

Fills the room with a uniform scattering and absorbing volume. Unlike the
built-in fog (patchy noise density), haze has the same density everywhere,
so its strength depends only on distance. ``density`` (per metre) is the
severity knob.

Use it with:

    blender -b -P blender/render_degradations.py -- --adapter hm3d \
        --scene-path <glb> --clean <clean> --out <out> \
        --config examples/plugins_demo --types haze \
        --plugin examples/plugins/haze.py
"""
import bpy
from mathutils import Vector

from d3d_bpy import env

NAME = "haze"
DEFAULTS = {"color": [0.8, 0.85, 0.95], "absorption": 0.3, "padding": 0.5}
LEVEL_KEYS = ("density",)

BOX = "D3D_Haze"


def _remove():
    obj = bpy.data.objects.get(BOX)
    if obj is not None:
        bpy.data.objects.remove(obj, do_unlink=True)


def prepare(ctx):
    return {}


def begin_level(ctx, state, params, level):
    _remove()
    corners = [ctx.mesh.matrix_world @ Vector(c) for c in ctx.mesh.bound_box]
    lo = Vector([min(c[i] for c in corners) - params["padding"] for i in range(3)])
    hi = Vector([max(c[i] for c in corners) + params["padding"] for i in range(3)])
    bpy.ops.mesh.primitive_cube_add(location=(lo + hi) * 0.5)
    box = bpy.context.active_object
    box.name = BOX
    box.scale = (hi - lo) / 2.0
    mat = bpy.data.materials.new(BOX)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    vol.inputs["Color"].default_value = (*params["color"], 1.0)
    vol.inputs["Density"].default_value = params["density"]
    vol.inputs["Absorption Color"].default_value = (params["absorption"],) * 3 + (1.0,)
    nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])
    box.data.materials.append(mat)


def render_frame(ctx, state, params, level, frame, out_path):
    ctx.set_camera(frame)          # clean pose of this frame
    env.render_still(out_path)     # one 8-bit PNG
    return {}                      # extra per-frame fields for meta.json


def finish(ctx, state):
    _remove()                      # leave the scene as you found it
