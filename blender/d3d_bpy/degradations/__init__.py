"""Scene-side degradations, rendered with Blender Cycles.

Each degradation is a module with:

``NAME``, ``DEFAULTS``, ``LEVEL_KEYS``      as for the image-side modules
``prepare(ctx) -> state``                    once per degradation
``begin_level(ctx, state, params, level)``   e.g. build the fog volume
``render_frame(ctx, state, params, level, frame, out_path) -> dict``
                                             pose the camera, render one PNG,
                                             return extra per-frame metadata
``finish(ctx, state)``                       undo every scene change

``ctx`` gives access to ``ctx.mesh`` (the scene object), ``ctx.camera``,
``ctx.frames`` (trajectory), ``ctx.clean_dir`` and ``ctx.set_camera(frame)``.
Register new modules with :func:`register` (see docs/CUSTOMIZE.md).
"""
from __future__ import annotations

from types import ModuleType

from . import defocus, defocus_far, fog, motion_blur

REGISTRY: dict[str, ModuleType] = {}


def register(module: ModuleType) -> ModuleType:
    for attr in ("NAME", "DEFAULTS", "prepare", "begin_level", "render_frame", "finish"):
        if not hasattr(module, attr):
            raise TypeError(f"{module.__name__} is missing `{attr}`")
    REGISTRY[module.NAME] = module
    return module


for _m in (fog, defocus, defocus_far, motion_blur):
    register(_m)
