"""Scene loaders ("adapters").

Every loader leaves Blender in the same state: one mesh object named
``mesh`` holding the whole scene (fog sizes its volume from it), materials
that reproduce the scan's appearance, and nothing else rendered. Camera and
render settings are applied afterwards by ``env.setup_render``.

=========  ====================================  ==========================
adapter    input                                  shading
=========  ====================================  ==========================
scannetpp  ``scans/mesh_aligned_0.05.ply``        vertex colours, unlit
hm3d       ``<id>.glb``                           textures, unlit
replica    ``<scene>.blend`` from build_replica   Ptex textures, unlit,
                                                  plus area/point lights
mesh       any .ply/.obj/.glb/.gltf/.fbx          unlit (scans with baked
                                                  light) or lit (CAD/synthetic)
=========  ====================================  ==========================

Scans store baked lighting in their colours, so surfaces are rendered as
emitters ("unlit"). Bright texels (lamps, windows) are boosted into HDR so
that fog scatters light around them; ScanNet++ and HM3D do this per vertex or
per texel, Replica uses explicit light objects instead.
"""
from __future__ import annotations

from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

ADAPTERS = ("scannetpp", "hm3d", "replica", "mesh")

# Per-adapter camera clipping planes used for the paper renders.
CLIP = {"scannetpp": (0.02, 200.0), "hm3d": (0.02, 200.0), "replica": (0.05, 100.0), "mesh": (0.02, 200.0)}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _purge_orphans() -> None:
    for coll in (bpy.data.objects, bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.node_groups):
        for block in list(coll):
            if getattr(block, "users", 1) == 0:
                try:
                    coll.remove(block)
                except Exception:
                    pass


def clear_scene() -> None:
    """Remove meshes and lights (keeps cameras and the world)."""
    for o in list(bpy.context.scene.objects):
        if o.type in ("MESH", "LIGHT", "CURVE", "EMPTY"):
            bpy.data.objects.remove(o, do_unlink=True)
    _purge_orphans()


def _join_meshes(name: str = "mesh"):
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError("the imported file contains no mesh")
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    obj.name = name
    return obj


def _bake_world_transform(obj) -> None:
    """Make local == world so per-vertex edits and ray casts agree."""
    world = obj.matrix_world.copy()
    obj.parent = None
    obj.data.transform(world)
    obj.matrix_world = Matrix.Identity(4)
    bpy.context.view_layer.update()


def _remap_axes(obj, up_axis: str) -> None:
    """Rotate vertex coordinates so that ``up_axis`` becomes +Z."""
    if up_axis.upper() == "Z":
        return
    me = obj.data
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    new = np.empty_like(co)
    if up_axis.upper() == "-Y":       # (x, y, z) -> (x, z, -y)
        new[:, 0], new[:, 1], new[:, 2] = co[:, 0], co[:, 2], -co[:, 1]
    elif up_axis.upper() == "Y":      # (x, y, z) -> (x, -z, y)
        new[:, 0], new[:, 1], new[:, 2] = co[:, 0], -co[:, 2], co[:, 1]
    else:
        raise ValueError(f"up_axis must be Z, Y or -Y, got {up_axis}")
    me.vertices.foreach_set("co", new.reshape(-1))
    me.update()


def materials_to_emission() -> int:
    """Replace each material's surface by an Emission shader fed with the
    material's base colour (texture or constant): the scan is rendered unlit."""
    n = 0
    for mat in bpy.data.materials:
        if not mat.use_nodes:
            continue
        nt = mat.node_tree
        out = next((x for x in nt.nodes if x.type == "OUTPUT_MATERIAL"), None)
        if out is None:
            continue
        bsdf = next((x for x in nt.nodes if x.type == "BSDF_PRINCIPLED"), None)
        src = None
        if bsdf and bsdf.inputs["Base Color"].is_linked:
            src = bsdf.inputs["Base Color"].links[0].from_socket
        if src is None:
            tex = next((x for x in nt.nodes if x.type == "TEX_IMAGE"), None)
            if tex:
                src = tex.outputs["Color"]
        emi = nt.nodes.new("ShaderNodeEmission")
        emi.inputs["Strength"].default_value = 1.0
        if src is not None:
            nt.links.new(src, emi.inputs["Color"])
        elif bsdf is not None:
            emi.inputs["Color"].default_value = bsdf.inputs["Base Color"].default_value
        nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])
        n += 1
    return n


def boost_emission_hdr(threshold: float = 0.82, gain: float = 30.0) -> int:
    """Turn near-white emissive texels (lamp shades, bright openings) into HDR
    emitters: strength = 1 + gain * clamp((lum - threshold) / (1 - threshold)).
    Ordinary texels keep strength 1, so the clean image barely changes, but
    fog now scatters a glow around light sources. (HM3D and generic meshes.)"""
    n = 0
    for mat in bpy.data.materials:
        if not mat.use_nodes:
            continue
        nt = mat.node_tree
        emi = next((x for x in nt.nodes if x.type == "EMISSION"), None)
        if emi is None or not emi.inputs["Color"].is_linked:
            continue
        src = emi.inputs["Color"].links[0].from_socket
        bw = nt.nodes.new("ShaderNodeRGBToBW")
        nt.links.new(src, bw.inputs["Color"])
        sub = nt.nodes.new("ShaderNodeMath"); sub.operation = "SUBTRACT"
        sub.inputs[1].default_value = threshold
        nt.links.new(bw.outputs["Val"], sub.inputs[0])
        dv = nt.nodes.new("ShaderNodeMath"); dv.operation = "DIVIDE"; dv.use_clamp = True
        dv.inputs[1].default_value = max(1e-4, 1.0 - threshold)
        nt.links.new(sub.outputs["Value"], dv.inputs[0])
        ml = nt.nodes.new("ShaderNodeMath"); ml.operation = "MULTIPLY"
        ml.inputs[1].default_value = gain
        nt.links.new(dv.outputs["Value"], ml.inputs[0])
        ad = nt.nodes.new("ShaderNodeMath"); ad.operation = "ADD"
        ad.inputs[1].default_value = 1.0
        nt.links.new(ml.outputs["Value"], ad.inputs[0])
        nt.links.new(ad.outputs["Value"], emi.inputs["Strength"])
        n += 1
    print(f"[scene] HDR emission boost on {n} materials (threshold={threshold}, gain={gain})")
    return n


# ---------------------------------------------------------------------------
# ScanNet++
# ---------------------------------------------------------------------------
def _read_vertex_colors(me, nv):
    ca = me.color_attributes[0]
    n = len(ca.data)
    cols = np.empty(n * 4, np.float32)
    ca.data.foreach_get("color", cols)
    cols = cols.reshape(-1, 4)[:, :3]
    if ca.domain == "POINT" and n == nv:
        return cols
    lv = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", lv)
    acc = np.zeros((nv, 3), np.float64)
    cnt = np.zeros(nv, np.float64)
    np.add.at(acc, lv, cols[: len(lv)])
    np.add.at(cnt, lv, 1.0)
    cnt[cnt == 0] = 1.0
    return (acc / cnt[:, None]).astype(np.float32)


def _vertex_color_emission(name, cattr, strength=1.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emi = nt.nodes.new("ShaderNodeEmission")
    emi.inputs["Strength"].default_value = strength
    if cattr:
        vc = nt.nodes.new("ShaderNodeVertexColor")
        vc.layer_name = cattr
        nt.links.new(vc.outputs["Color"], emi.inputs["Color"])
    else:
        emi.inputs["Color"].default_value = (0.8, 0.8, 0.8, 1.0)
    nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])
    return mat


def bake_vertex_light_boost(obj, gain=30.0, lamp_floor=0.60, win_floor=0.58, lamp_rel=0.06, win_rel=0.10,
                            ceil_frac=0.88, border=0.45, contrast=0.10, face_down=-0.2, cap_frac=0.03):
    """Find light sources among the vertices of a vertex-coloured scan and
    raise them to HDR emission (ScanNet++).

    Lamps: bright, in the top ~12 % of the room, facing down, and brighter
    than their 1 m neighbourhood. Windows: bright, vertical, within
    ``border`` metres of the outer wall, at wall height, local peak. Both
    thresholds float with the scene's median luminance and are raised until
    at most ``cap_frac`` of the vertices qualify. Selected vertices get
    colour * (1 + gain * how much brighter than the median they are).
    """
    me = obj.data
    nv = len(me.vertices)
    co = np.empty(nv * 3, np.float32); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    nr = np.empty(nv * 3, np.float32); me.vertices.foreach_get("normal", nr); nr = nr.reshape(-1, 3)
    rgb = _read_vertex_colors(me, nv)
    lum = 0.2126 * rgb[:, 0] + 0.7152 * rgb[:, 1] + 0.0722 * rgb[:, 2]

    z = co[:, 2]
    zlo, zhi = np.percentile(z, 1.0), np.percentile(z, 99.0)
    H = max(zhi - zlo, 1e-3)
    xlo, xhi = np.percentile(co[:, 0], 1.0), np.percentile(co[:, 0], 99.0)
    ylo, yhi = np.percentile(co[:, 1], 1.0), np.percentile(co[:, 1], 99.0)
    dborder = np.minimum.reduce([co[:, 0] - xlo, xhi - co[:, 0], co[:, 1] - ylo, yhi - co[:, 1]])
    ceil_band = z >= zlo + ceil_frac * H
    wall_band = (z > zlo + 0.12 * H) & (z < zlo + 0.88 * H)
    vertical = np.abs(nr[:, 2]) < 0.6
    near_wall = dborder <= border

    vox = 1.0  # local-peak test on a 1 m voxel grid
    gx = np.floor((co[:, 0] - xlo) / vox).astype(np.int64); gx -= gx.min()
    gy = np.floor((co[:, 1] - ylo) / vox).astype(np.int64); gy -= gy.min()
    gz = np.floor((co[:, 2] - zlo) / vox).astype(np.int64); gz -= gz.min()
    cell = (gz * (gy.max() + 1) + gy) * (gx.max() + 1) + gx
    order = np.argsort(cell)
    cs = cell[order]
    uniq, start = np.unique(cs, return_index=True)
    sums = np.add.reduceat(lum[order], start)
    cnts = np.add.reduceat(np.ones(nv), start)
    cellmean = np.zeros(int(uniq.max()) + 1)
    cellmean[uniq] = sums / cnts
    peak = (lum - cellmean[cell]) >= contrast

    med = float(np.median(lum))
    lamp_gate = max(lamp_floor, med + lamp_rel)
    win_gate = max(win_floor, med + win_rel)
    lamp_geom = ceil_band & (nr[:, 2] < face_down) & peak
    win_geom = near_wall & vertical & wall_band & peak
    lamp = lamp_geom & (lum >= lamp_gate)
    window = win_geom & (lum >= win_gate)
    light = lamp | window
    for _ in range(15):
        if int(light.sum()) <= cap_frac * nv:
            break
        lamp_gate += 0.02
        win_gate += 0.02
        lamp = lamp_geom & (lum >= lamp_gate)
        window = win_geom & (lum >= win_gate)
        light = lamp | window

    norm = np.clip((lum - med) / max(1e-3, 1.0 - med), 0.0, 1.0)
    boost = np.ones(nv, np.float32)
    boost[light] = (1.0 + gain * norm[light]).astype(np.float32)
    emit = (rgb * boost[:, None]).astype(np.float32)

    # The Vertex Color node reads colour attribute slot 0, so replace it with
    # a FLOAT_COLOR attribute of the same name (it can hold values > 1).
    ca0 = me.color_attributes[0]
    cname = ca0.name
    me.color_attributes.remove(ca0)
    at = me.color_attributes.new(name=cname, type="FLOAT_COLOR", domain="POINT")
    rgba = np.ones(nv * 4, np.float32)
    rgba[0::4], rgba[1::4], rgba[2::4] = emit[:, 0], emit[:, 1], emit[:, 2]
    at.data.foreach_set("color", rgba)
    me.update()
    print(f"[scene] light vertices: lamps={int(lamp.sum())} windows={int(window.sum())} "
          f"({100.0 * light.sum() / nv:.2f}% of {nv}), gain={gain}")
    return int(light.sum())


def load_scannetpp(ply_path, emission_boost=30.0, **_):
    """ScanNet++ ``mesh_aligned_0.05.ply`` (already Z-up, metres)."""
    clear_scene()
    bpy.ops.wm.ply_import(filepath=str(ply_path))
    obj = bpy.context.active_object or bpy.context.selected_objects[-1]
    obj.name = "mesh"
    obj.parent = None
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.context.view_layer.update()
    me = obj.data
    cattr = me.color_attributes[0].name if len(me.color_attributes) else None
    if cattr:
        # ScanNet++ marks unobserved vertices in pure magenta; paint them grey.
        ca = me.color_attributes[0]
        cols = np.empty(len(ca.data) * 4, np.float32)
        ca.data.foreach_get("color", cols)
        cols = cols.reshape(-1, 4)
        mask = (cols[:, 0] > 0.8) & (cols[:, 1] < 0.15) & (cols[:, 2] > 0.8)
        if mask.any():
            cols[mask, 0:3] = 0.45
            ca.data.foreach_set("color", cols.reshape(-1))
            me.update()
            print(f"[scene] {int(mask.sum())} unobserved (magenta) vertices painted grey")
    me.materials.clear()
    me.materials.append(_vertex_color_emission("scan_emit", cattr, strength=1.0))
    if emission_boost and emission_boost > 0 and cattr:
        bake_vertex_light_boost(obj, gain=emission_boost)
    return obj


# ---------------------------------------------------------------------------
# HM3D
# ---------------------------------------------------------------------------
def load_hm3d(glb_path, emission_boost=30.0, boost_threshold=0.82, **_):
    """HM3D ``.glb``. After glTF import the scene is -Y up; we remap to Z-up
    with (x, y, z) -> (x, z, -y), as for the paper's trajectories."""
    clear_scene()
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    obj = _join_meshes("mesh")
    obj.parent = None
    obj.matrix_world = Matrix.Identity(4)
    bpy.context.view_layer.update()
    _remap_axes(obj, "-Y")
    materials_to_emission()
    if emission_boost and emission_boost > 0:
        boost_emission_hdr(threshold=boost_threshold, gain=emission_boost)
    bpy.context.view_layer.update()
    return obj


# ---------------------------------------------------------------------------
# Replica (pre-built .blend, see blender/build_replica_blend.py)
# ---------------------------------------------------------------------------
PTEX_GAMMA = 1.6969


def replica_to_srgb() -> int:
    """Replica atlases are stored pre-encoded with ReplicaSDK's 1/1.6969 gamma.
    Insert a Gamma(1.6969) node in front of every Emission colour so the
    shader sees linear radiance; with the Standard view transform the PNG is
    then a regular sRGB image."""
    n = 0
    for mat in bpy.data.materials:
        if not mat.use_nodes or not mat.node_tree:
            continue
        nt = mat.node_tree
        emi = next((x for x in nt.nodes if x.type == "EMISSION"), None)
        if emi is None:
            continue
        ci = emi.inputs.get("Color")
        if ci is None or not ci.is_linked:
            continue
        link = ci.links[0]
        if link.from_node.type == "GAMMA":
            continue
        src = link.from_socket
        g = nt.nodes.new("ShaderNodeGamma")
        g.inputs["Gamma"].default_value = PTEX_GAMMA
        nt.links.remove(link)
        nt.links.new(src, g.inputs["Color"])
        nt.links.new(g.outputs["Color"], ci)
        n += 1
    print(f"[scene] Replica: gamma {PTEX_GAMMA} inserted in {n} materials")
    return n


def load_replica(blend_path, **_):
    if Path(bpy.data.filepath or "").resolve() != Path(blend_path).resolve():
        bpy.ops.wm.open_mainfile(filepath=str(blend_path))
    if bpy.data.objects.get("mesh") is None:
        raise RuntimeError(f"{blend_path} has no object named 'mesh'; build it with build_replica_blend.py")
    replica_to_srgb()
    return bpy.data.objects["mesh"]


# ---------------------------------------------------------------------------
# Generic mesh
# ---------------------------------------------------------------------------
def load_mesh(path, up_axis="Z", shading="unlit", emission_boost=0.0, boost_threshold=0.82, **_):
    """Any mesh Blender can import.

    ``shading="unlit"``  scans with baked lighting (vertex colours or
                         textures) are rendered as emitters, like the paper.
    ``shading="lit"``    keep the imported materials and light the scene with
                         the white world (add your own lights in a .blend
                         for anything fancier).
    """
    clear_scene()
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".ply":
        bpy.ops.wm.ply_import(filepath=str(path))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif ext == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(path))
    else:
        raise ValueError(f"unsupported mesh format: {ext}")
    obj = _join_meshes("mesh")
    _bake_world_transform(obj)
    _remap_axes(obj, up_axis)
    if shading == "unlit":
        me = obj.data
        if not me.materials and len(me.color_attributes):
            me.materials.append(_vertex_color_emission("scan_emit", me.color_attributes[0].name))
        else:
            materials_to_emission()
        if emission_boost and emission_boost > 0:
            boost_emission_hdr(threshold=boost_threshold, gain=emission_boost)
    bpy.context.view_layer.update()
    return obj


LOADERS = {"scannetpp": load_scannetpp, "hm3d": load_hm3d, "replica": load_replica, "mesh": load_mesh}


def load_scene(adapter: str, path, **options):
    if adapter not in LOADERS:
        raise ValueError(f"unknown adapter {adapter}; choose from {ADAPTERS}")
    obj = LOADERS[adapter](path, **options)
    if obj is None or obj.name != "mesh":
        raise RuntimeError("scene loader must leave one object named 'mesh'")
    return obj
