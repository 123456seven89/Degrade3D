"""Defocus (near focus): thin-lens depth of field in Cycles.

Per frame, the focus distance is the ``focus_percentile``-th percentile of
the clean depth inside the central ``central_frac`` x ``central_frac`` crop,
clamped to [``min_focus_m``, ``max_focus_m``]. The low percentile locks focus
on the nearest object in view, so most of the room behind it blurs.

``fstop`` is the severity knob (smaller = larger aperture = more blur). The
paper's values go far below physical lenses (f/0.04) to reach strong blur on
a 31 mm-equivalent camera; Cycles' thin-lens model handles them fine.
"""
from __future__ import annotations

import bpy
import numpy as np

from .. import env

NAME = "defocus"
DEFAULTS = {
    "focus_percentile": 5,
    "central_frac": 0.80,
    "min_focus_m": 0.6,
    "max_focus_m": 1.8,
    "fallback_focus_m": 1.5,
    "aperture_blades": 6,
    "aperture_ratio": 1.0,
    "depth_min_m": 0.05,
    "depth_max_m": 100.0,
}
LEVEL_KEYS = ("fstop",)


def load_depth(exr_path):
    """Depth EXR as a top-down (H, W) float32 array, via Blender's reader."""
    img = bpy.data.images.load(str(exr_path), check_existing=False)
    try:
        w, h = img.size
        flat = np.array(img.pixels[:], dtype=np.float32)
        depth = np.flipud(flat.reshape(h, w, img.channels)[:, :, 0])
    finally:
        bpy.data.images.remove(img)
    return depth


def focus_distance(exr_path, p) -> float:
    if not exr_path.exists():
        print(f"  [{NAME}] {exr_path.name} missing, focus = {p['fallback_focus_m']} m")
        return float(p["fallback_focus_m"])
    depth = load_depth(exr_path)
    h, w = depth.shape
    cy, cx = h // 2, w // 2
    dy, dx = int(h * p["central_frac"] / 2), int(w * p["central_frac"] / 2)
    central = depth[cy - dy:cy + dy, cx - dx:cx + dx]
    valid = central[(central > p["depth_min_m"]) & (central < p["depth_max_m"]) & np.isfinite(central)]
    if valid.size == 0:
        return float(p["fallback_focus_m"])
    raw = float(np.percentile(valid, p["focus_percentile"]))
    return float(np.clip(raw, p["min_focus_m"], p["max_focus_m"]))


def prepare(ctx):
    return {"focus": {}}


def begin_level(ctx, state, params, level):
    # focus depends on the focus parameters only, so compute it once per setting
    key = tuple(params[k] for k in ("focus_percentile", "central_frac", "min_focus_m", "max_focus_m"))
    if state.get("key") != key:
        state["focus"] = {}
        for frame in ctx.frames:
            exr = ctx.clean_dir / (frame.get("depth_path") or f"depth/depth_{frame['id']}.exr")
            state["focus"][frame["id"]] = focus_distance(exr, params)
        state["key"] = key


def render_frame(ctx, state, params, level, frame, out_path):
    ctx.set_camera(frame)
    focus = state["focus"][frame["id"]]
    dof = ctx.camera.data.dof
    dof.use_dof = True
    dof.focus_object = None
    dof.focus_distance = focus
    dof.aperture_fstop = float(params["fstop"])
    dof.aperture_blades = int(params["aperture_blades"])
    dof.aperture_ratio = float(params["aperture_ratio"])
    env.render_still(out_path)
    return {"focus_distance_m": focus}


def finish(ctx, state):
    ctx.camera.data.dof.use_dof = False
