"""Image-side degradations and the loop that applies them to a clean render.

Each degradation is a module with:

``NAME``        registry key, also the output folder name
``SOURCE``      ``"exr"`` (linear radiance, clean/rgb_exr) or ``"png"`` (8-bit sRGB, clean/rgb)
``DEFAULTS``    parameter defaults; a config can override any of them
``LEVEL_KEYS``  parameters every level must define
``level_rng(params, level)``  generator shared by all frames of a level, or None
``apply(image, params, *, level, frame_id, rng) -> uint8 (H, W, 3)``
``extra_meta(params)``        optional, extra fields for meta.json

To add your own, write such a module and call :func:`register` (see
docs/CUSTOMIZE.md).
"""
from __future__ import annotations

import json
from pathlib import Path
from types import ModuleType

from .. import config as cfgmod
from ..image_io import read_linear_rgb, read_rgb8, write_png
from . import jpeg, low_light, noise, over_exposure

REGISTRY: dict[str, ModuleType] = {}


def register(module: ModuleType) -> ModuleType:
    for attr in ("NAME", "SOURCE", "DEFAULTS", "apply", "level_rng"):
        if not hasattr(module, attr):
            raise TypeError(f"{module.__name__} is missing `{attr}`")
    if module.SOURCE not in ("exr", "png"):
        raise ValueError(f"{module.NAME}: SOURCE must be 'exr' or 'png'")
    REGISTRY[module.NAME] = module
    return module


for _m in (low_light, over_exposure, noise, jpeg):
    register(_m)


def _source_path(clean_dir: Path, frame: dict, source: str) -> Path:
    fid = frame["id"]
    if source == "exr":
        rel = frame.get("rgb_exr_path") or f"rgb_exr/{fid}.exr"
    else:
        rel = frame.get("rgb_path") or f"rgb/{fid}.png"
    return clean_dir / rel


def apply_to_scene(
    clean_dir: str | Path,
    out_root: str | Path,
    degradation: str,
    cfg: dict,
    *,
    scene: str | None = None,
    levels: list[int] | None = None,
) -> list[Path]:
    """Write ``out_root/<degradation>/severity_<k>/{rgb/*.png, meta.json}``.

    ``clean_dir`` is the output of ``blender/render_clean.py`` (it holds
    ``meta.json``, ``rgb/``, ``rgb_exr/`` and ``depth/``).
    """
    mod = REGISTRY[degradation]
    clean_dir = Path(clean_dir)
    out_root = Path(out_root)
    clean_meta = json.loads((clean_dir / "meta.json").read_text(encoding="utf-8"))
    scene = scene or clean_meta.get("scene_name")
    available = cfgmod.levels(cfg, degradation, scene)
    if not available:
        raise ValueError(f"config {cfg.get('name')} defines no levels for {degradation}")
    todo = levels if levels is not None else available

    written = []
    for level in todo:
        params = cfgmod.level_params(cfg, degradation, level, scene, defaults=mod.DEFAULTS)
        missing = [k for k in getattr(mod, "LEVEL_KEYS", ()) if k not in params]
        if missing:
            raise KeyError(f"{degradation} level {level}: missing parameters {missing}")
        rng = mod.level_rng(params, level)
        level_dir = out_root / degradation / f"severity_{level}"
        frames_out = []
        for frame in clean_meta["frames"]:
            fid = frame["id"]
            src = _source_path(clean_dir, frame, mod.SOURCE)
            image = read_linear_rgb(src) if mod.SOURCE == "exr" else read_rgb8(src)
            out = mod.apply(image, params, level=level, frame_id=fid, rng=rng)
            write_png(level_dir / "rgb" / f"{fid}.png", out)
            entry = {k: frame[k] for k in ("id", "transform_matrix", "position", "look_at") if k in frame}
            entry["rgb_path"] = f"rgb/{fid}.png"
            frames_out.append(entry)

        meta = {
            "scene_name": scene,
            "degradation": degradation,
            "severity": int(level),
            "stage": "image",
            "source": "clean/rgb_exr (linear radiance)" if mod.SOURCE == "exr" else "clean/rgb (8-bit sRGB)",
            "config": cfg.get("name"),
            "params": params,
            "camera_intrinsics": clean_meta.get("camera_intrinsics"),
            "frames": frames_out,
        }
        if hasattr(mod, "extra_meta"):
            meta.update(mod.extra_meta(params))
        (level_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        written.append(level_dir)
        print(f"[{degradation}] level {level}: {len(frames_out)} frames -> {level_dir}")
    return written
