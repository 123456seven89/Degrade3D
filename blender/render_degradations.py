"""Render the scene-side degradations (fog, defocus, defocus_far, motion_blur)
of one scene, reusing the camera poses and depth of its clean render.

    blender -b -P blender/render_degradations.py -- \
        --adapter hm3d --scene-path /data/hm3d/00834-AWUFxHEyV3T/AWUFxHEyV3T.glb \
        --clean outputs/hm3d/00834-AWUFxHEyV3T/clean \
        --out outputs/hm3d/00834-AWUFxHEyV3T/corruption \
        --config paper/hm3d --types fog,defocus --levels 1-5

Writes ``<out>/<type>/severity_<k>/rgb/<id>.png`` and a ``meta.json`` per
level with the exact parameters used.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy  # noqa: E402
from mathutils import Matrix  # noqa: E402

from d3d_bpy import env, scenes  # noqa: E402
from d3d_bpy.degradations import REGISTRY, register  # noqa: E402
from degrade3d import config as cfgmod  # noqa: E402  (path set by d3d_bpy)


class Context:
    """What a degradation module may touch."""

    def __init__(self, mesh, camera, frames, clean_dir: Path):
        self.mesh = mesh
        self.camera = camera
        self.frames = frames
        self.clean_dir = clean_dir

    def set_camera(self, frame):
        self.camera.matrix_world = Matrix(frame["transform_matrix"])
        bpy.context.view_layer.update()


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--adapter", required=True, choices=scenes.ADAPTERS)
    p.add_argument("--scene-path", required=True)
    p.add_argument("--clean", required=True, help="output folder of render_clean.py")
    p.add_argument("--out", required=True, help="parent folder of the <type>/severity_<k> outputs")
    p.add_argument("--config", default="paper/common", help="config name (configs/<name>.json) or path")
    p.add_argument("--types", default="fog,defocus,defocus_far,motion_blur")
    p.add_argument("--levels", default="all", help='e.g. "1-5", "2,4" or "all" (every level in the config)')
    p.add_argument("--scene-name", default=None, help="for per-scene config overrides; defaults to clean meta")
    p.add_argument("--plugin", action="append", default=[],
                   help="extra degradation module (.py) to register; may be repeated")
    p.add_argument("--frame-ids", default=None, help="comma-separated frame ids to render, e.g. 0001,0008")
    p.add_argument("--frames", type=int, default=None)
    p.add_argument("--samples", type=int, default=512)
    p.add_argument("--device", default="auto")
    p.add_argument("--emission-boost", type=float, default=None)
    p.add_argument("--up-axis", default="Z")
    p.add_argument("--shading", default="unlit", choices=("unlit", "lit"))
    return p.parse_args(argv)


def load_plugin(path: str):
    spec = importlib.util.spec_from_file_location(Path(path).stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    register(mod)
    print(f"[plugin] registered scene-side degradation '{mod.NAME}' from {path}")


def main():
    args = parse_args()
    for plugin in args.plugin:
        load_plugin(plugin)
    cfg = cfgmod.load_config(args.config)
    clean_dir = Path(args.clean).resolve()
    clean_meta = json.loads((clean_dir / "meta.json").read_text(encoding="utf-8"))
    scene_name = args.scene_name or clean_meta.get("scene_name")
    frames = clean_meta["frames"][: args.frames] if args.frames else clean_meta["frames"]
    if args.frame_ids:
        wanted = [f.strip() for f in args.frame_ids.split(",") if f.strip()]
        frames = [fr for fr in frames if fr["id"] in wanted]
    intr = clean_meta["camera_intrinsics"]
    types = [t.strip() for t in args.types.split(",") if t.strip()]
    unknown = [t for t in types if t not in REGISTRY]
    if unknown:
        raise SystemExit(f"unknown scene-side degradations {unknown}; known: {sorted(REGISTRY)}")

    opts = {"up_axis": args.up_axis, "shading": args.shading}
    if args.emission_boost is not None:
        opts["emission_boost"] = args.emission_boost
    mesh = scenes.load_scene(args.adapter, args.scene_path, **opts)
    render = env.setup_render({"width": intr["width"], "height": intr["height"], "hfov_deg": intr["hfov_deg"],
                               "samples": args.samples}, device=args.device)
    cam = env.make_camera(intr["width"], intr["height"], intr["hfov_deg"], *scenes.CLIP[args.adapter])
    env.mute_file_outputs()
    ctx = Context(mesh, cam, frames, clean_dir)
    out_root = Path(args.out).resolve()

    for name in types:
        mod = REGISTRY[name]
        todo = cfgmod.parse_levels(args.levels, cfgmod.levels(cfg, name, scene_name))
        cam.data.dof.use_dof = False
        state = mod.prepare(ctx)
        try:
            for level in todo:
                params = cfgmod.level_params(cfg, name, level, scene_name, defaults=mod.DEFAULTS)
                missing = [k for k in getattr(mod, "LEVEL_KEYS", ()) if k not in params]
                if missing:
                    raise KeyError(f"{name} level {level}: missing parameters {missing}")
                level_dir = out_root / name / f"severity_{level}"
                (level_dir / "rgb").mkdir(parents=True, exist_ok=True)
                mod.begin_level(ctx, state, params, level)
                frames_meta = []
                for i, fr in enumerate(frames):
                    fid = fr["id"]
                    extra = mod.render_frame(ctx, state, params, level, fr, level_dir / "rgb" / f"{fid}.png") or {}
                    entry = {k: fr[k] for k in ("id", "transform_matrix", "position", "look_at") if k in fr}
                    entry["rgb_path"] = f"rgb/{fid}.png"
                    entry.update(extra)
                    frames_meta.append(entry)
                    print(f"[{name}] level {level} {i + 1}/{len(frames)} {fid}", flush=True)
                if hasattr(mod, "end_level"):
                    mod.end_level(ctx, state)
                meta = {
                    "scene_name": scene_name,
                    "degradation": name,
                    "severity": int(level),
                    "stage": "scene",
                    "config": cfg.get("name"),
                    "params": params,
                    "render": {k: render[k] for k in ("samples", "adaptive_threshold", "denoise", "device")},
                    "render_environment": env.blender_info(),
                    "camera_intrinsics": intr,
                    "frames": frames_meta,
                }
                (level_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        finally:
            mod.finish(ctx, state)
    print(f"[degradations] done -> {out_root}")


if __name__ == "__main__":
    main()
