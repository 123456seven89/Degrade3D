"""Camera motion blur: Cycles integrates the image over a moving shutter.

For each frame the clean camera pose M is the pose at mid-exposure. A small
random camera-local motion is drawn deterministically from (frame id, level,
``seed``): a translation of length ``translation_m`` (direction weighted by
``t_axis_weights``, x right, y up, z backward) and a rotation of
``rotation_deg`` about an axis weighted by ``r_axis_weights`` (less roll).

Two keyframes are placed at scene frames 1 and 3 at M moved by -2x and +2x
that motion, and the image is rendered at frame 2 with a shutter of
``shutter_frames`` (0.5 frame) centred on it. With LINEAR interpolation the
camera then sweeps exactly the nominal motion during the exposure. The paper
used Blender's default BEZIER easing, which is fastest at mid-shutter and
sweeps about 1.5x the nominal motion; ``interpolation`` selects either.

``quaternion_fix`` keeps both keyframe quaternions in the same hemisphere as
the mid-exposure rotation. Without it, Blender may store a keyframe as -q
(the same rotation), and per-component interpolation between q and -q
swings the camera through a large unintended rotation. In the paper data
this affected 35 of 1,500 (frame, level) motion-blur images.
"""
from __future__ import annotations

import math
import zlib

import bpy
import numpy as np
from mathutils import Matrix, Vector

from .. import env

NAME = "motion_blur"
DEFAULTS = {
    "shutter_frames": 0.5,
    "shutter_position": "CENTER",
    "rolling_shutter": "NONE",
    "interpolation": "BEZIER",
    "quaternion_fix": True,
    "t_axis_weights": [1.0, 0.6, 1.0],
    "r_axis_weights": [1.0, 1.0, 0.3],
    "seed": 0,
}
LEVEL_KEYS = ("translation_m", "rotation_deg")


def _frame_number(frame_id) -> int:
    try:
        return int(str(frame_id).lstrip("0") or "0")
    except ValueError:
        return zlib.crc32(str(frame_id).encode("utf-8")) % (2**31)


def seeded_motion(frame_id, level, p):
    rng = np.random.default_rng(_frame_number(frame_id) * 1009 + int(level) * 7 + int(p["seed"]))
    t = rng.normal(size=3) * np.array(p["t_axis_weights"], dtype=np.float64)
    n = np.linalg.norm(t)
    if n < 1e-9:
        t, n = np.array([1.0, 0.0, 0.0]), 1.0
    t = t / n * float(p["translation_m"])
    a = rng.normal(size=3) * np.array(p["r_axis_weights"], dtype=np.float64)
    n = np.linalg.norm(a)
    if n < 1e-9:
        a, n = np.array([0.0, 1.0, 0.0]), 1.0
    return t, a / n, math.radians(float(p["rotation_deg"]))


def _offset(t_local, axis, angle, sign):
    """Camera-local offset of a keyframe 1 frame before/after mid-exposure.
    The shutter is 0.5 frame wide, so keys sit at +-2x the swept motion."""
    T = Matrix.Translation(Vector((t_local[0] * 2.0 * sign, t_local[1] * 2.0 * sign, t_local[2] * 2.0 * sign)))
    R = Matrix.Rotation(angle * 2.0 * sign, 4, Vector(axis))
    return T @ R


def _setup_shutter(scene, p):
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = float(p["shutter_frames"])
    if hasattr(scene.render, "motion_blur_position"):
        scene.render.motion_blur_position = p["shutter_position"]
    scene.cycles.rolling_shutter_type = p["rolling_shutter"]


def prepare(ctx):
    return {}


def begin_level(ctx, state, params, level):
    _setup_shutter(bpy.context.scene, params)


def render_frame(ctx, state, params, level, frame, out_path):
    cam = ctx.camera
    scene = bpy.context.scene
    target = Matrix(frame["transform_matrix"])
    t_local, axis, angle = seeded_motion(frame["id"], level, params)
    pre = target @ _offset(t_local, axis, angle, -1)
    post = target @ _offset(t_local, axis, angle, +1)

    if cam.animation_data is not None:
        cam.animation_data_clear()
    cam.rotation_mode = "QUATERNION"
    q_mid = target.to_quaternion().normalized()
    for key_frame, matrix in ((1, pre), (3, post)):
        scene.frame_set(key_frame)
        cam.matrix_world = matrix
        if params["quaternion_fix"]:
            q = matrix.to_quaternion().normalized()
            if q.dot(q_mid) < 0:
                q.negate()
            cam.rotation_quaternion = q
        cam.keyframe_insert(data_path="location", frame=key_frame)
        cam.keyframe_insert(data_path="rotation_quaternion", frame=key_frame)
    if str(params["interpolation"]).upper() == "LINEAR":
        for fc in cam.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
            fc.update()
    scene.frame_set(2)
    env.render_still(out_path)
    return {"motion": {"translation_local_m": list(map(float, t_local)),
                       "rotation_axis_local": list(map(float, axis)),
                       "rotation_angle_rad": float(angle)}}


def finish(ctx, state):
    cam = ctx.camera
    if cam.animation_data is not None:
        cam.animation_data_clear()
    bpy.context.scene.render.use_motion_blur = False
    bpy.context.scene.frame_set(1)
