"""Apply the image-side degradations (low_light, over_exposure, noise, jpeg)
to a clean render. No Blender needed.

    python scripts/apply_image_degradations.py \
        --clean outputs/hm3d/00834-AWUFxHEyV3T/clean \
        --out outputs/hm3d/00834-AWUFxHEyV3T/corruption \
        --config paper/hm3d --types low_light,noise --levels 1-5
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from degrade3d import IMAGE_DEGRADATIONS, config  # noqa: E402
from degrade3d.image_degradations import REGISTRY, apply_to_scene, register  # noqa: E402


def load_plugin(path: str):
    spec = importlib.util.spec_from_file_location(Path(path).stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    register(mod)
    print(f"[plugin] registered image-side degradation '{mod.NAME}' from {path}")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--clean", required=True, help="clean render folder (meta.json, rgb/, rgb_exr/)")
    p.add_argument("--out", required=True, help="parent folder of the <type>/severity_<k> outputs")
    p.add_argument("--config", default="paper/common")
    p.add_argument("--types", default=",".join(IMAGE_DEGRADATIONS))
    p.add_argument("--levels", default="all", help='e.g. "1-5", "2,4" or "all"')
    p.add_argument("--scene-name", default=None, help="for per-scene config overrides")
    p.add_argument("--plugin", action="append", default=[], help="extra degradation module (.py)")
    args = p.parse_args(argv)

    for plugin in args.plugin:
        load_plugin(plugin)
    cfg = config.load_config(args.config)
    scene = args.scene_name or json.loads((Path(args.clean) / "meta.json").read_text(encoding="utf-8"))["scene_name"]
    for name in [t.strip() for t in args.types.split(",") if t.strip()]:
        if name not in REGISTRY:
            raise SystemExit(f"unknown image-side degradation '{name}'; known: {sorted(REGISTRY)}")
        levels = config.parse_levels(args.levels, config.levels(cfg, name, scene))
        apply_to_scene(args.clean, args.out, name, cfg, scene=scene, levels=levels)


if __name__ == "__main__":
    main()
