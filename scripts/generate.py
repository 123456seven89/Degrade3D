"""Generate clean and degraded views of one scene, end to end.

    python scripts/generate.py \
        --blender /opt/blender-4.5.3-linux-x64/blender \
        --adapter hm3d \
        --scene-path /data/hm3d/00834-AWUFxHEyV3T/AWUFxHEyV3T.glb \
        --trajectory trajectories/hm3d/00834-AWUFxHEyV3T.json \
        --config paper/hm3d \
        --out outputs/hm3d/00834-AWUFxHEyV3T

Steps (each can be skipped or run on its own with the scripts it calls):

1. clean render             blender/render_clean.py        -> <out>/clean
2. scene-side degradations  blender/render_degradations.py -> <out>/corruption/<type>/severity_<k>
3. image-side degradations  scripts/apply_image_degradations.py (in-process)
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from degrade3d import ALL_DEGRADATIONS, REFERENCE_BLENDER, SCENE_DEGRADATIONS, config  # noqa: E402


def blender_version(blender: str) -> str:
    out = subprocess.run([blender, "--version"], capture_output=True, text=True, check=True).stdout
    first = out.strip().splitlines()[0] if out.strip() else ""
    m = re.search(r"build hash:\s*([0-9a-f]+)", out)
    return f"{first} (hash {m.group(1)})" if m else first


def plugin_name(path: str) -> str:
    """Read ``NAME = "..."`` from a plugin file without importing it."""
    m = re.search(r'^NAME\s*=\s*["\']([^"\']+)["\']', Path(path).read_text(encoding="utf-8"), re.M)
    if not m:
        raise SystemExit(f"{path}: no NAME = \"...\" line found")
    return m.group(1)


def run_blender(blender: str, script: str, args: list[str], threads: int = 0) -> None:
    cmd = [blender, "-b", "--factory-startup"] + (["-t", str(threads)] if threads else [])
    cmd += ["-P", str(REPO / "blender" / script), "--", *args]
    print("[generate] $", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--blender", default="blender", help="Blender executable (4.5.3 LTS recommended)")
    p.add_argument("--adapter", required=True, choices=("scannetpp", "hm3d", "replica", "mesh"))
    p.add_argument("--scene-path", required=True)
    p.add_argument("--trajectory", default=None, help="needed unless <out>/clean already exists")
    p.add_argument("--out", required=True)
    p.add_argument("--config", default="paper/common")
    p.add_argument("--types", default=",".join(ALL_DEGRADATIONS))
    p.add_argument("--levels", default="all")
    p.add_argument("--scene-name", default=None)
    p.add_argument("--frames", type=int, default=None, help="only the first N frames (quick test)")
    p.add_argument("--samples", type=int, default=512)
    p.add_argument("--device", default="auto", help="auto | GPU | CPU | OPTIX | CUDA | HIP | ONEAPI")
    p.add_argument("--threads", type=int, default=0, help="CPU threads for Blender (0 = all)")
    p.add_argument("--emission-boost", type=float, default=None)
    p.add_argument("--up-axis", default="Z")
    p.add_argument("--shading", default="unlit", choices=("unlit", "lit"))
    p.add_argument("--scene-plugin", action="append", default=[],
                   help="your own scene-side degradation module (.py, runs in Blender); may be repeated")
    p.add_argument("--image-plugin", action="append", default=[],
                   help="your own image-side degradation module (.py); may be repeated")
    p.add_argument("--rerender-clean", action="store_true", help="render clean views even if they exist")
    args = p.parse_args(argv)

    version = blender_version(args.blender)
    print(f"[generate] {version}")
    if REFERENCE_BLENDER["version"].split()[0] not in version:
        print(f"[generate] WARNING: the paper used Blender {REFERENCE_BLENDER['version']} "
              f"({REFERENCE_BLENDER['hash']}); other versions can change the path-traced images.")

    out = Path(args.out).resolve()
    clean = out / "clean"
    common = ["--adapter", args.adapter, "--scene-path", str(Path(args.scene_path).resolve()),
              "--samples", str(args.samples), "--device", args.device,
              "--up-axis", args.up_axis, "--shading", args.shading]
    if args.emission_boost is not None:
        common += ["--emission-boost", str(args.emission_boost)]
    if args.frames:
        common += ["--frames", str(args.frames)]
    if args.scene_name:
        common += ["--scene-name", args.scene_name]

    if args.rerender_clean or not (clean / "meta.json").is_file():
        if not args.trajectory:
            raise SystemExit("--trajectory is required to render the clean views")
        run_blender(args.blender, "render_clean.py",
                    common + ["--trajectory", str(Path(args.trajectory).resolve()), "--out", str(clean)], args.threads)
    else:
        print(f"[generate] reusing clean views in {clean}")

    types = [t.strip() for t in args.types.split(",") if t.strip()]
    scene_plugin_names = {plugin_name(path) for path in args.scene_plugin}
    scene_types = [t for t in types if t in SCENE_DEGRADATIONS or t in scene_plugin_names]
    image_types = [t for t in types if t not in scene_types]
    scene_plugins = [x for path in args.scene_plugin for x in ("--plugin", str(Path(path).resolve()))]
    image_plugins = [x for path in args.image_plugin for x in ("--plugin", str(Path(path).resolve()))]

    cfg_path = str(config.resolve_config_path(args.config))
    if scene_types:
        run_blender(args.blender, "render_degradations.py",
                    common + ["--clean", str(clean), "--out", str(out / "corruption"), "--config", cfg_path,
                              "--types", ",".join(scene_types), "--levels", args.levels] + scene_plugins, args.threads)
    if image_types:
        from scripts.apply_image_degradations import main as apply_main  # noqa: E402

        extra = ["--scene-name", args.scene_name] if args.scene_name else []
        apply_main(["--clean", str(clean), "--out", str(out / "corruption"), "--config", cfg_path,
                    "--types", ",".join(image_types), "--levels", args.levels] + extra + image_plugins)
    print(f"[generate] done -> {out}")


if __name__ == "__main__":
    main()
