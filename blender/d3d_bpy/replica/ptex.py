"""
Load a Replica scene with high-quality Ptex textures into Blender.

Prerequisites:
1. The Replica scene folder (e.g., room_0/) must contain mesh.ply, textures/*.hdr
2. The corresponding sorted_faces.bin must be at <scene>/habitat/sorted_faces.bin
   (download from http://dl.fbaipublicfiles.com/habitat/sorted_faces.zip)
3. The PLY mesh must already be imported into Blender as object named 'mesh'

Used by blender/build_replica_blend.py; call
``load_replica_scene("/path/to/Replica/room_0")`` after importing mesh.ply.
"""

import bpy
import numpy as np
import os
import math
import struct


# Tone mapping parameters from ReplicaSDK PTexLib.cpp
# NOTE: ReplicaSDK code defaults exposure to 0.025, but the official viewer
# screenshots use ~0.01 because 0.025 clips bright surfaces to white. We use
# the lower value to match the visual appearance of the official viewer.
DEFAULT_EXPOSURE = 0.01
DEFAULT_GAMMA_INV = 1.0 / 1.6969
DEFAULT_SATURATION = 1.5
TILE_SIZE = 16


def parse_sorted_faces(bin_path):
    """Parse sorted_faces.bin and return list of arrays, one per sub-mesh."""
    with open(bin_path, "rb") as f:
        data = f.read()
    offset = 0
    num_submeshes = struct.unpack_from("<Q", data, offset)[0]
    offset += 8
    chunks = []
    for _ in range(num_submeshes):
        nf = struct.unpack_from("<Q", data, offset)[0]
        offset += 8
        face_indices = np.frombuffer(data, dtype=np.uint32, count=nf, offset=offset).copy()
        offset += nf * 4
        chunks.append(face_indices)
    return chunks


def parse_ply_faces(ply_path):
    """Parse PLY mesh, returns (vertex_count, face_indices array of shape (N, 4))."""
    with open(ply_path, "rb") as f:
        num_verts = 0
        num_faces = 0
        while True:
            line = f.readline().decode("ascii").strip()
            if line.startswith("element vertex"):
                num_verts = int(line.split()[-1])
            elif line.startswith("element face"):
                num_faces = int(line.split()[-1])
            elif line == "end_header":
                break
        f.seek(f.tell() + 27 * num_verts)
        face_data = np.frombuffer(f.read(17 * num_faces), dtype=np.uint8).reshape(num_faces, 17)
        ply_faces = face_data[:, 1:].copy().view(np.int32).reshape(num_faces, 4)
    return num_verts, ply_faces


def build_blender_face_filter(ply_faces):
    """Identify which PLY faces Blender keeps (skips degenerate and duplicate faces)."""
    n = len(ply_faces)
    is_valid = np.zeros(n, dtype=bool)
    seen = set()
    for i in range(n):
        face = ply_faces[i]
        if len(set(face.tolist())) != 4:
            continue
        key = frozenset(face.tolist())
        if key not in seen:
            is_valid[i] = True
            seen.add(key)
    return is_valid


def load_atlas_image(atlas_path, exposure, gamma_inv, saturation):
    """Load HDR Ptex atlas, apply ReplicaSDK tone mapping, return float32 RGBA array.

    Pipeline matches the GLSL fragment shader in ReplicaSDK/shaders/mesh-ptex.frag:
        c = textureAtlas(...)
        c *= exposure
        applySaturation(c, saturation)
        c.rgb = pow(c.rgb, vec3(gamma))  # gamma = 1.0 / 1.6969
    """
    file_size = os.path.getsize(atlas_path)
    dim = int(math.sqrt(file_size / 6))

    raw = np.fromfile(atlas_path, dtype=np.float16).reshape(dim, dim, 3)
    img = raw.astype(np.float32) * exposure

    Pr, Pg, Pb = 0.299, 0.587, 0.114
    clipped = np.clip(img, 0, None)
    P = np.sqrt(
        clipped[:, :, 0] ** 2 * Pr
        + clipped[:, :, 1] ** 2 * Pg
        + clipped[:, :, 2] ** 2 * Pb
    )
    img = P[:, :, np.newaxis] + (img - P[:, :, np.newaxis]) * saturation
    img = np.clip(img, 0, None)
    img = np.power(img, gamma_inv)
    img = np.clip(img, 0, 1)

    rgba = np.ones((dim, dim, 4), dtype=np.float32)
    rgba[:, :, :3] = img
    return rgba, dim


def load_replica_scene(
    scene_dir,
    mesh_object_name="mesh",
    exposure=DEFAULT_EXPOSURE,
    gamma_inv=DEFAULT_GAMMA_INV,
    saturation=DEFAULT_SATURATION,
):
    """Apply Ptex textures to a pre-imported Replica mesh in Blender."""
    ply_path = os.path.join(scene_dir, "mesh.ply")
    tex_dir = os.path.join(scene_dir, "textures")
    bin_path = os.path.join(scene_dir, "habitat", "sorted_faces.bin")

    for p, name in [(ply_path, "mesh.ply"), (tex_dir, "textures/"), (bin_path, "sorted_faces.bin")]:
        if not os.path.exists(p):
            raise FileNotFoundError(f"Missing required file: {p} ({name})")

    obj = bpy.data.objects.get(mesh_object_name)
    if obj is None:
        raise RuntimeError(f"No object named '{mesh_object_name}' in Blender scene. Import {ply_path} first.")

    print(f"Loading Replica scene: {scene_dir}")

    print("  [1/5] Parsing sorted_faces.bin...")
    sorted_chunks = parse_sorted_faces(bin_path)
    num_submeshes = len(sorted_chunks)
    print(f"        {num_submeshes} sub-meshes")

    print("  [2/5] Reading PLY faces...")
    num_verts, ply_faces = parse_ply_faces(ply_path)
    n_ply_faces = len(ply_faces)
    print(f"        {num_verts} verts, {n_ply_faces} faces")

    print("  [3/5] Building face mappings...")
    ply_face_map = np.full((n_ply_faces, 2), -1, dtype=np.int32)
    for cid, chunk in enumerate(sorted_chunks):
        ply_face_map[chunk, 0] = cid
        ply_face_map[chunk, 1] = np.arange(len(chunk))

    is_valid = build_blender_face_filter(ply_faces)
    bl_face_map = ply_face_map[is_valid]

    mesh_data = obj.data
    n_bl_faces = len(mesh_data.polygons)
    if n_bl_faces != len(bl_face_map):
        print(
            f"        WARNING: Blender has {n_bl_faces} faces but expected {len(bl_face_map)}. "
            "Mesh may not match the PLY file."
        )

    # IMPORTANT: sort numerically by leading sub-mesh index, NOT alphabetically.
    # Replica atlases are named "<idx>-color-ptex.hdr" with idx = 0..N-1.
    # Plain alphabetical sort puts "10-..." before "2-..." which silently
    # mismatches each atlas with its sub-mesh and produces gibberish textures
    # for any scene with >= 10 sub-meshes (office_3, apartment_*, frl_*).
    def _atlas_idx(fname):
        try:
            return int(fname.split("-", 1)[0])
        except (ValueError, IndexError):
            return -1
    atlas_files = sorted(
        [f for f in os.listdir(tex_dir) if f.endswith(".hdr")],
        key=_atlas_idx,
    )
    if len(atlas_files) != num_submeshes:
        raise RuntimeError(f"Atlas count {len(atlas_files)} != sub-mesh count {num_submeshes}")

    atlas_dims = []
    for af in atlas_files:
        fsize = os.path.getsize(os.path.join(tex_dir, af))
        atlas_dims.append(int(math.sqrt(fsize / 6)))

    print("  [4/5] Loading atlases and creating materials...")
    while len(mesh_data.materials) > 0:
        mesh_data.materials.pop()

    for sm_id, af in enumerate(atlas_files):
        print(f"        Atlas {sm_id}: {af} ({atlas_dims[sm_id]}x{atlas_dims[sm_id]})...")
        rgba, dim = load_atlas_image(
            os.path.join(tex_dir, af), exposure, gamma_inv, saturation
        )

        img_name = f"replica_atlas_{sm_id}"
        if img_name in bpy.data.images:
            bpy.data.images.remove(bpy.data.images[img_name])
        bimg = bpy.data.images.new(img_name, width=dim, height=dim)
        bimg.pixels.foreach_set(rgba.ravel())
        bimg.pack()
        # Data is already gamma-encoded by us, tell Blender to skip its own
        # sRGB decoding (otherwise we get double gamma correction)
        bimg.colorspace_settings.name = "Non-Color"

        del rgba

        mat_name = f"replica_mat_{sm_id}"
        if mat_name in bpy.data.materials:
            bpy.data.materials.remove(bpy.data.materials[mat_name])
        mat = bpy.data.materials.new(name=mat_name)
        mat.use_nodes = True
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        for n in list(nodes):
            nodes.remove(n)

        uv_node = nodes.new(type="ShaderNodeUVMap")
        uv_node.uv_map = "PtexUV"
        uv_node.location = (-500, 300)

        tex_node = nodes.new(type="ShaderNodeTexImage")
        tex_node.image = bimg
        tex_node.interpolation = "Closest"
        tex_node.location = (-300, 300)

        # Use Emission shader to match ReplicaSDK behavior:
        # the HDR textures already contain baked lighting, so no shading needed
        emission = nodes.new(type="ShaderNodeEmission")
        emission.location = (0, 300)
        emission.inputs["Strength"].default_value = 1.0

        output = nodes.new(type="ShaderNodeOutputMaterial")
        output.location = (300, 300)

        links.new(uv_node.outputs["UV"], tex_node.inputs["Vector"])
        links.new(tex_node.outputs["Color"], emission.inputs["Color"])
        links.new(emission.outputs["Emission"], output.inputs["Surface"])

        mesh_data.materials.append(mat)

    print("  [5/5] Assigning UV coordinates and material indices...")
    if "PtexUV" in mesh_data.uv_layers:
        mesh_data.uv_layers.remove(mesh_data.uv_layers["PtexUV"])
    uv_layer = mesh_data.uv_layers.new(name="PtexUV")

    uv_data = np.zeros(n_bl_faces * 4 * 2, dtype=np.float32)
    n_apply = min(n_bl_faces, len(bl_face_map))

    for fi in range(n_apply):
        cid = bl_face_map[fi, 0]
        li = bl_face_map[fi, 1]
        if cid < 0:
            continue
        dim = atlas_dims[cid]
        wit = dim // TILE_SIZE
        tx = li % wit
        ty = li // wit
        u0 = tx * TILE_SIZE / dim
        u1 = (tx + 1) * TILE_SIZE / dim
        v0 = ty * TILE_SIZE / dim
        v1 = (ty + 1) * TILE_SIZE / dim
        base = fi * 8
        uv_data[base : base + 8] = [u0, v0, u1, v0, u1, v1, u0, v1]

    uv_layer.data.foreach_set("uv", uv_data)

    for i, poly in enumerate(mesh_data.polygons):
        cid = int(bl_face_map[i, 0])
        if cid >= 0:
            poly.material_index = cid

    print("  [bonus] Configuring view transform to match ReplicaSDK...")
    scene = bpy.context.scene
    # Raw view transform: pass-through, no sRGB encoding at display
    # (we already gamma-encoded with ReplicaSDK's custom 1/1.6969)
    scene.view_settings.view_transform = "Raw"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0

    print("Done! For best results:")
    print("  - Switch viewport shading to Rendered mode (Material Preview won't show emission)")
    print("  - Use Eevee renderer for fast preview")
    print("  - Hide any added lights (the textures already contain baked lighting)")

