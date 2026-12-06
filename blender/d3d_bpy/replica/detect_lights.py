"""
Auto-detect light positions in Replica scenes by analyzing bright tiles
in the Ptex atlases.

Usage:
    positions = detect_lights("/path/to/Replica/room_0",
                              bright_threshold=1000)
    # positions = {
    #     'ceiling': [(x, y, z), ...],
    #     'lamp_or_window': [(x, y, z), ...],
    # }

Heuristics applied (after the bright-tile -> mesh-face mapping):
1. Z threshold (vertical position) classifies "ceiling zone" vs "lamp zone".
   Default = max(top 30% of room height, z_top - 0.5 m), i.e. *both*
   conditions must place the cluster near the ceiling.
2. Geometric plausibility filter (the key noise reducer): a ceiling cluster
   must satisfy *one* of
       (a) horizontal face: |n_z| >= horizontal_normal_threshold
           -> recessed panel lights, flat fixtures
       (b) inner position: distance to mesh xy bbox boundary >= edge_distance_min
           -> wall-mounted / pendant fixtures with vertical emissive surfaces,
              but located well inside the floor plan
   Both conditions are needed because residential pendant / wall lights
   often have vertical emissive surfaces (lampshade sides, n_z ~= 0), so a
   pure horizontal-face filter wrongly drops them. Conversely, false
   positives from outer-wall windows have vertical faces *and* are near
   the bbox boundary, failing both. Validated on frl_apartment_4
   (14 raw clusters -> 4 final, geometrically equivalent to the 5 manually
   selected lights -- two adjacent lights are merged into one cluster).
3. Merge clusters within `ceiling_merge_dist` (default 0.9 m) using
   transitive single-linkage (A-B and B-C connected => A-B-C one cluster),
   so a chain of co-linear ceiling LED panels collapses into a single
   averaged center.

Lamp / window candidates (z below ceiling zone) skip the geometric filter
intentionally: table lamps often have side-facing emissive surfaces and
are placed near walls.
"""

import os
import math
import struct
import numpy as np
from pathlib import Path

TILE_SIZE = 16


def parse_sorted_faces(bin_path):
    with open(bin_path, "rb") as f:
        data = f.read()
    offset = 0
    n_sm = struct.unpack_from("<Q", data, offset)[0]
    offset += 8
    chunks = []
    for _ in range(n_sm):
        nf = struct.unpack_from("<Q", data, offset)[0]
        offset += 8
        fi = np.frombuffer(data, dtype=np.uint32, count=nf, offset=offset).copy()
        offset += nf * 4
        chunks.append(fi)
    return chunks


def parse_ply(ply_path):
    with open(ply_path, "rb") as f:
        n_verts = 0
        n_faces = 0
        while True:
            line = f.readline().decode("ascii").strip()
            if line.startswith("element vertex"):
                n_verts = int(line.split()[-1])
            elif line.startswith("element face"):
                n_faces = int(line.split()[-1])
            elif line == "end_header":
                break
        vert_data = np.frombuffer(f.read(27 * n_verts), dtype=np.uint8).reshape(n_verts, 27)
        positions = vert_data[:, :12].copy().view(np.float32).reshape(n_verts, 3)
        f.seek(f.tell() + 0)
        face_data = np.frombuffer(f.read(17 * n_faces), dtype=np.uint8).reshape(n_faces, 17)
        ply_faces = face_data[:, 1:].copy().view(np.int32).reshape(n_faces, 4)
    return positions, ply_faces


def compute_face_normals(positions, ply_faces):
    """Compute unit face normals using the first three vertices of each face.

    Replica meshes are quads; the first three corners are sufficient for
    determining the surface plane orientation. Sign of the normal depends
    on PLY winding (Replica's outward convention) but only |n_z| matters
    downstream, so the sign is irrelevant.
    """
    v0 = positions[ply_faces[:, 0]]
    v1 = positions[ply_faces[:, 1]]
    v2 = positions[ply_faces[:, 2]]
    n = np.cross(v1 - v0, v2 - v0)
    norm = np.linalg.norm(n, axis=1, keepdims=True)
    norm[norm < 1e-10] = 1.0
    return n / norm


def _cluster_with_attrs(pts, attrs, cell_size=0.5, min_pts=50):
    """Grid-cluster points carrying per-point attributes.

    Returns parallel lists (cluster_centers, mean_attrs).
    """
    if len(pts) == 0:
        return [], []
    pts = np.asarray(pts)
    attrs = np.asarray(attrs)
    grid = {}
    for i, p in enumerate(pts):
        key = (
            round(p[0] / cell_size),
            round(p[1] / cell_size),
            round(p[2] / cell_size),
        )
        grid.setdefault(key, []).append(i)
    centers, mean_attrs = [], []
    for ids in grid.values():
        if len(ids) >= min_pts:
            centers.append(pts[ids].mean(axis=0))
            mean_attrs.append(attrs[ids].mean(axis=0))
    return centers, mean_attrs


def _merge_with_attrs(centers, attrs, merge_dist=1.0):
    """Transitive (single-linkage) merge: any two centers within `merge_dist`
    end up in the same group, even via intermediate hops (A-B, B-C => A-B-C
    one cluster). Returns parallel lists of merged centers and mean attrs.
    """
    n = len(centers)
    if n == 0:
        return [], []
    centers_arr = np.asarray(centers)
    attrs_arr = np.asarray(attrs)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(n):
        for j in range(i + 1, n):
            if np.linalg.norm(centers_arr[i] - centers_arr[j]) < merge_dist:
                pi, pj = find(i), find(j)
                if pi != pj:
                    parent[pi] = pj

    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    out_c, out_a = [], []
    for ids in groups.values():
        out_c.append(centers_arr[ids].mean(axis=0))
        out_a.append(attrs_arr[ids].mean(axis=0))
    return out_c, out_a


def cluster_grid(pts, cell_size=0.5, min_pts=50):
    """Backwards-compatible wrapper: returns only cluster centers."""
    if len(pts) == 0:
        return []
    centers, _ = _cluster_with_attrs(
        np.asarray(pts), np.zeros((len(pts), 1)), cell_size, min_pts
    )
    return centers


def merge_close(centers, merge_dist=0.8):
    """Backwards-compatible wrapper: merges centers without attrs."""
    if not centers:
        return []
    centers = list(centers)
    merged = []
    while centers:
        seed = centers.pop(0)
        cluster = [seed]
        i = 0
        while i < len(centers):
            if np.linalg.norm(centers[i] - seed) < merge_dist:
                cluster.append(centers.pop(i))
            else:
                i += 1
        merged.append(np.mean(cluster, axis=0))
    return merged


def detect_lights(
    scene_dir,
    bright_threshold=1000.0,
    ceiling_z_min=None,
    ceiling_zone_frac=0.30,
    ceiling_z_strict_offset=0.5,
    ceiling_grid_size=0.5,
    ceiling_min_pts=200,
    ceiling_merge_dist=0.9,
    horizontal_normal_threshold=0.5,
    edge_distance_min=1.5,
    require_horizontal=True,
    lamp_grid_size=0.5,
    lamp_min_pts=20,
    lamp_merge_dist=0.6,
    verbose=False,
):
    """Detect light positions in a Replica scene.

    Parameters
    ----------
    bright_threshold : float
        Luminance threshold on the per-tile mean of Ptex HDR atlases.
        Replica's `room_*`, `office_*`, `hotel_0`: ~1000.
        `frl_apartment_*` (much weaker emissive): ~50-80.
    ceiling_z_min : float | None
        Absolute Z threshold for "ceiling" classification. If None, computed
        relatively from mesh bbox via the combination of `ceiling_zone_frac`
        and `ceiling_z_strict_offset` (whichever is more strict).
    ceiling_zone_frac : float
        Top fraction of room height that *qualifies* as ceiling zone.
        Default 0.30 (top 30%); previously 0.4. Lower = stricter.
    ceiling_z_strict_offset : float | None
        Absolute floor: ceiling lights must satisfy z > z_top - this.
        Default 0.5 m. The effective z threshold is
        max(frac-derived, z_top - strict_offset); stricter wins. Set to
        None to disable. This catches mid-height vertical emissives
        (e.g. a TV screen) and confines the ceiling candidate set to
        the topmost 0.5 m of the room.
    ceiling_grid_size, ceiling_min_pts : float, int
        Spatial-grid clustering parameters for ceiling candidates.
    ceiling_merge_dist : float
        Two ceiling cluster centers within this distance are merged.
        Default 0.9 m: large enough to deduplicate the same fixture
        captured as multiple Ptex blobs (typically <0.5 m apart), but
        small enough that genuinely separate fixtures (~1 m+ apart in
        residential ceilings) stay distinct. Larger merge_dist risks
        diluting the per-cluster averaged face normal and tripping the
        horizontal-face filter on real lights.
    horizontal_normal_threshold : float
        A face is considered "horizontal" iff |n_z| >= this. Default 0.5
        (~ <=60° tilt from horizontal). Increase to 0.7-0.8 for stricter.
    edge_distance_min : float
        A cluster with vertical face is rescued from rejection if its
        distance to the mesh xy bbox boundary is at least this many
        meters. Default 1.5 m. This protects real wall-mounted/pendant
        lights with vertical emissive surfaces but located deep inside
        the floor plan, while still rejecting outer-wall window
        emissives that hug the bbox edge.
        For tiny rooms (e.g. <3 m wide) this default may be too strict;
        pass a smaller value or set require_horizontal=False to disable.
    require_horizontal : bool
        If True (default), apply the geometric plausibility filter
        described in the module docstring. Set False to recover the
        legacy permissive behaviour (no filter at all).
    lamp_*
        Same family of parameters for the lower zone (table lamps,
        floor lamps, low-mounted fixtures). The horizontal filter is **not**
        applied to lamps because table lamps often have prominent
        side-facing emissive faces.
    verbose : bool
        If True, print intermediate stats (z threshold, rejected vertical
        clusters, merge counts). Default False so callers like
        `setup_scene` stay quiet; pass True when manually probing
        thresholds.

    Returns
    -------
    dict with keys 'ceiling' and 'lamp_or_window', each a list of (x,y,z).
    """
    scene_dir = Path(scene_dir)
    tex_dir = scene_dir / "textures"
    ply_path = scene_dir / "mesh.ply"
    bin_path = scene_dir / "habitat" / "sorted_faces.bin"

    sorted_chunks = parse_sorted_faces(bin_path)
    positions, ply_faces = parse_ply(ply_path)
    face_normals = compute_face_normals(positions, ply_faces)

    def _atlas_idx(fname):
        try:
            return int(fname.split("-", 1)[0])
        except (ValueError, IndexError):
            return -1

    atlas_files = sorted(
        [f for f in os.listdir(tex_dir) if f.endswith(".hdr")],
        key=_atlas_idx,
    )

    bright_pos = []
    bright_normals = []

    for sm_id, af in enumerate(atlas_files):
        fpath = os.path.join(tex_dir, af)
        fsize = os.path.getsize(fpath)
        dim = int(math.sqrt(fsize / 6))
        raw = np.fromfile(fpath, dtype=np.float16).reshape(dim, dim, 3)

        n_tiles = dim // TILE_SIZE
        chunk = sorted_chunks[sm_id]
        wit = n_tiles

        tiles = raw.reshape(n_tiles, TILE_SIZE, n_tiles, TILE_SIZE, 3).transpose(
            0, 2, 1, 3, 4
        )
        lumi = tiles.astype(np.float32).mean(axis=(2, 3, 4))

        bright_mask = lumi > bright_threshold
        bright_indices = np.argwhere(bright_mask)

        for gy, gx in bright_indices:
            local = gy * wit + gx
            if local >= len(chunk):
                continue
            ply_idx = chunk[local]
            face = ply_faces[ply_idx]
            center = positions[face].mean(axis=0)
            bright_pos.append(center)
            bright_normals.append(face_normals[ply_idx])

    bright_pos = np.array(bright_pos) if bright_pos else np.zeros((0, 3))
    bright_normals = np.array(bright_normals) if bright_normals else np.zeros((0, 3))

    if len(bright_pos) == 0:
        if verbose:
            print(f"  detect_lights: no bright tiles found at threshold {bright_threshold}")
        return {"ceiling": [], "lamp_or_window": []}

    z_min = float(positions[:, 2].min())
    z_max = float(positions[:, 2].max())
    if ceiling_z_min is None:
        z_thr_frac = z_min + (z_max - z_min) * (1.0 - ceiling_zone_frac)
        if ceiling_z_strict_offset is not None:
            z_thr_strict = z_max - ceiling_z_strict_offset
            z_threshold = max(z_thr_frac, z_thr_strict)
            if verbose:
                print(
                    f"  detect_lights: bbox z=[{z_min:.2f},{z_max:.2f}], "
                    f"frac={ceiling_zone_frac:.2f}->{z_thr_frac:.2f}, "
                    f"strict_offset={ceiling_z_strict_offset:.2f}->{z_thr_strict:.2f}, "
                    f"z_threshold={z_threshold:.2f}"
                )
        else:
            z_threshold = z_thr_frac
            if verbose:
                print(
                    f"  detect_lights: bbox z=[{z_min:.2f},{z_max:.2f}], "
                    f"zone_frac={ceiling_zone_frac:.2f} -> z_threshold={z_threshold:.2f}"
                )
    else:
        z_threshold = ceiling_z_min
        if verbose:
            print(f"  detect_lights: explicit ceiling_z_min={z_threshold:.2f}")

    is_ceiling_zone = bright_pos[:, 2] > z_threshold
    ceiling_pts = bright_pos[is_ceiling_zone]
    ceiling_norms = bright_normals[is_ceiling_zone]
    lamp_pts = bright_pos[~is_ceiling_zone]

    ceiling_centers, ceiling_norm_means = _cluster_with_attrs(
        ceiling_pts, ceiling_norms, ceiling_grid_size, ceiling_min_pts
    )
    ceiling_centers, ceiling_norm_means = _merge_with_attrs(
        ceiling_centers, ceiling_norm_means, ceiling_merge_dist
    )

    if require_horizontal and ceiling_centers:
        x_min = float(positions[:, 0].min())
        x_max = float(positions[:, 0].max())
        y_min = float(positions[:, 1].min())
        y_max = float(positions[:, 1].max())
        if verbose:
            print(
                f"  detect_lights: xy_bbox=[{x_min:.2f},{x_max:.2f}]x"
                f"[{y_min:.2f},{y_max:.2f}], "
                f"horiz_thresh={horizontal_normal_threshold}, "
                f"edge_dist_min={edge_distance_min:.2f}m"
            )
        kept_c, kept_n, rejected = [], [], []
        for c, n in zip(ceiling_centers, ceiling_norm_means):
            nz = abs(float(n[2]))
            edge = min(c[0] - x_min, x_max - c[0], c[1] - y_min, y_max - c[1])
            is_horiz = nz >= horizontal_normal_threshold
            is_inner = edge >= edge_distance_min
            if is_horiz or is_inner:
                kept_c.append(c)
                kept_n.append(n)
                reason = "horiz" if is_horiz else f"inner edge={edge:.2f}m"
                if verbose:
                    print(
                        f"    KEEP_CEILING  @ ({c[0]:+.2f},{c[1]:+.2f},{c[2]:+.2f}) "
                        f"|n_z|={nz:.2f}, edge={edge:.2f}m  ({reason})"
                    )
            else:
                rejected.append((c, n, edge))
                if verbose:
                    print(
                        f"    DROP_CLUSTER  @ ({c[0]:+.2f},{c[1]:+.2f},{c[2]:+.2f}) "
                        f"|n_z|={nz:.2f}, edge={edge:.2f}m  (vertical face & near boundary)"
                    )
        if verbose:
            print(
                f"  detect_lights: ceiling clusters={len(ceiling_centers)}, "
                f"kept={len(kept_c)}, rejected={len(rejected)}"
            )
        ceiling_centers = kept_c

    lamp_clusters = cluster_grid(lamp_pts, lamp_grid_size, lamp_min_pts)
    lamp_clusters = merge_close(lamp_clusters, lamp_merge_dist)

    return {
        "ceiling": [tuple(np.asarray(c).tolist()) for c in ceiling_centers],
        "lamp_or_window": [tuple(np.asarray(c).tolist()) for c in lamp_clusters],
    }

