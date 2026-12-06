"""Render the clean views of one scene along a camera trajectory.

Run with Blender 4.5.3 LTS (the version used for the paper):

    blender -b -P blender/render_clean.py -- \
        --adapter hm3d --scene-path /data/hm3d/00834-AWUFxHEyV3T/AWUFxHEyV3T.glb \
        --trajectory trajectories/hm3d/00834-AWUFxHEyV3T.json \
        --out outputs/hm3d/00834-AWUFxHEyV3T/clean

Writes ``<out>/rgb/<id>.png`` (8-bit sRGB), ``<out>/rgb_exr/<id>.exr``
(32-bit linear radiance, input of low light and over-exposure),
``<out>/depth/depth_<id>.exr`` (32-bit depth in metres, ground truth and
focus target for defocus) and ``<out>/meta.json``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy  # noqa: E402
from mathutils import Matrix  # noqa: E402

from d3d_bpy import env, scenes  # noqa: E402


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--adapter", required=True, choices=scenes.ADAPTERS)
    p.add_argument("--scene-path", required=True, help="mesh / .glb / .blend of the scene")
    p.add_argument("--trajectory", required=True, help="trajectory JSON (see docs/GENERATION.md)")
    p.add_argument("--out", required=True, help="output folder for the clean views")
    p.add_argument("--scene-name", default=None, help="defaults to the trajectory's scene_name")
    p.add_argument("--frame-ids", default=None, help="comma-separated frame ids to render, e.g. 0001,0008")
    p.add_argument("--frames", type=int, default=None, help="render only the first N frames (testing)")
    p.add_argument("--samples", type=int, default=512)
    p.add_argument("--device", default="auto", help="auto | GPU | CPU | OPTIX | CUDA | HIP | ONEAPI")
    p.add_argument("--width", type=int, default=None)
    p.add_argument("--height", type=int, default=None)
    p.add_argument("--hfov", type=float, default=None, help="horizontal field of view in degrees")
    p.add_argument("--emission-boost", type=float, default=None,
                   help="HDR gain for light sources (default 30 for scannetpp/hm3d, 0 for mesh)")
    p.add_argument("--up-axis", default="Z", help="mesh adapter: Z, Y or -Y")
    p.add_argument("--shading", default="unlit", choices=("unlit", "lit"), help="mesh adapter only")
    return p.parse_args(argv)


def scene_options(args) -> dict:
    opts = {"up_axis": args.up_axis, "shading": args.shading}
    if args.emission_boost is not None:
        opts["emission_boost"] = args.emission_boost
    return opts


def main():
    args = parse_args()
    traj = env.load_trajectory(args.trajectory)
    intr = traj.get("camera_intrinsics", {})
    width = args.width or int(intr.get("width", 1024))
    height = args.height or int(intr.get("height", 768))
    hfov = args.hfov or float(intr.get("hfov_deg", 60.0))
    frames = traj["frames"][: args.frames] if args.frames else traj["frames"]
    if args.frame_ids:
        wanted = [f.strip() for f in args.frame_ids.split(",") if f.strip()]
        frames = [fr for fr in frames if fr["id"] in wanted]
    scene_name = args.scene_name or traj.get("scene_name") or Path(args.scene_path).stem

    scenes.load_scene(args.adapter, args.scene_path, **scene_options(args))
    clip = scenes.CLIP[args.adapter]
    render = env.setup_render({"width": width, "height": height, "hfov_deg": hfov, "samples": args.samples},
                              device=args.device)
    cam = env.make_camera(width, height, hfov, *clip)

    out = Path(args.out).resolve()
    rgb_dir, depth_dir, exr_dir = out / "rgb", out / "depth", out / "rgb_exr"
    for d in (rgb_dir, depth_dir, exr_dir):
        d.mkdir(parents=True, exist_ok=True)
    dout, eout = env.setup_clean_outputs(depth_dir, exr_dir)
    bpy.context.scene.frame_set(1)

    meta = {
        "scene_name": scene_name,
        "adapter": args.adapter,
        "source": str(Path(args.scene_path).resolve()),
        "render": {k: render[k] for k in ("samples", "adaptive_threshold", "denoise", "view_transform",
                                           "world_strength", "device")},
        "render_environment": env.blender_info(),
        "camera_intrinsics": env.intrinsics(width, height, hfov),
        "frames": [],
    }
    for i, fr in enumerate(frames):
        fid = fr["id"]
        cam.matrix_world = Matrix(fr["transform_matrix"])
        bpy.context.view_layer.update()
        dout.file_slots[0].path = f"depth_{fid}_"
        eout.file_slots[0].path = f"{fid}_"
        env.render_still(rgb_dir / f"{fid}.png")
        env.rename_frame_output(str(depth_dir / f"depth_{fid}_*.exr"), depth_dir / f"depth_{fid}.exr")
        env.rename_frame_output(str(exr_dir / f"{fid}_*.exr"), exr_dir / f"{fid}.exr")
        m = cam.matrix_world
        entry = {
            "id": fid,
            "rgb_path": f"rgb/{fid}.png",
            "rgb_exr_path": f"rgb_exr/{fid}.exr",
            "depth_path": f"depth/depth_{fid}.exr",
            "transform_matrix": [[m[r][c] for c in range(4)] for r in range(4)],
            "position": list(m.translation),
        }
        if "look_at" in fr:
            entry["look_at"] = fr["look_at"]
        meta["frames"].append(entry)
        print(f"[clean] {i + 1}/{len(frames)} {fid}", flush=True)

    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"[clean] done -> {out}")


if __name__ == "__main__":
    main()
