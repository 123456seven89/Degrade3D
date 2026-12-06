"""Build the .blend file of a Replica scene (run once per scene).

    blender -b -P blender/build_replica_blend.py -- \
        --scene-dir /data/Replica/room_0 --out /data/replica_blend/room_0.blend

The Replica scene folder must hold ``mesh.ply``, ``textures/*.hdr`` and
``habitat/sorted_faces.bin`` (from the Replica release). The script

1. imports ``mesh.ply`` as the object ``mesh``,
2. bakes the Ptex atlases into packed images with ReplicaSDK's tone curve
   (exposure 0.01, saturation 1.5, gamma 1/1.6969) and emissive materials,
3. adds light objects. Replica surfaces are emissive, so lights only matter
   for fog, which scatters their light. For the ten paper scenes the exact
   lights used for the paper are restored from ``d3d_bpy/replica/paper_lights``
   (several were placed or tuned by hand). Other scenes get lights from
   ``detect_lights`` (bright Ptex tiles clustered into ceiling area lights and
   lamp/window point lights).
4. saves the .blend, with the textures packed into it.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy  # noqa: E402

from d3d_bpy import scenes  # noqa: E402
from d3d_bpy.replica import detect_lights as dl  # noqa: E402
from d3d_bpy.replica import ptex  # noqa: E402

PAPER_LIGHTS = Path(__file__).resolve().parent / "d3d_bpy" / "replica" / "paper_lights"

CEILING = {"energy": 50.0, "size": 0.6, "color": (1.0, 0.95, 0.85)}   # warm-white area lights
LAMP = {"energy": 60.0, "color": (1.0, 0.80, 0.50)}                   # warm tungsten point lights


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--scene-dir", required=True)
    p.add_argument("--out", required=True, help="output .blend path")
    p.add_argument("--lights", default="auto",
                   help="'auto' (paper lights if known, else detect), 'detect', 'none', or a lights JSON file")
    p.add_argument("--bright-threshold", type=float, default=1000.0,
                   help="detect_lights tile luminance threshold (~50-80 works for frl_apartment_*)")
    return p.parse_args(argv)


def add_light(spec: dict):
    data = bpy.data.lights.new(name=spec["name"], type=spec["type"])
    data.energy = spec["energy"]
    data.color = spec["color"][:3]
    if spec["type"] == "AREA":
        data.shape = spec.get("shape", "SQUARE")
        data.size = spec.get("size", CEILING["size"])
        if "size_y" in spec:
            data.size_y = spec["size_y"]
    if spec["type"] in ("POINT", "SPOT") and "shadow_soft_size" in spec:
        data.shadow_soft_size = spec["shadow_soft_size"]
    obj = bpy.data.objects.new(spec["name"], data)
    obj.location = spec["location"]
    obj.rotation_euler = spec.get("rotation_euler", (0.0, 0.0, 0.0))
    bpy.context.collection.objects.link(obj)
    return obj


def detected_lights(scene_dir: Path, threshold: float) -> list[dict]:
    found = dl.detect_lights(str(scene_dir), bright_threshold=threshold)
    specs = [dict(name=f"Ceiling_{i}", type="AREA", location=list(c), energy=CEILING["energy"],
                  size=CEILING["size"], color=list(CEILING["color"])) for i, c in enumerate(found["ceiling"])]
    specs += [dict(name=f"Lamp_{i}", type="POINT", location=list(c), energy=LAMP["energy"],
                   color=list(LAMP["color"])) for i, c in enumerate(found["lamp_or_window"])]
    return specs


def main():
    args = parse_args()
    scene_dir = Path(args.scene_dir).resolve()
    name = scene_dir.name
    scenes.clear_scene()
    for light in list(bpy.data.lights):
        bpy.data.lights.remove(light)

    bpy.ops.wm.ply_import(filepath=str(scene_dir / "mesh.ply"))
    obj = bpy.context.selected_objects[0]
    obj.name = obj.data.name = "mesh"
    ptex.load_replica_scene(str(scene_dir), mesh_object_name="mesh")

    choice = args.lights
    if choice == "auto":
        choice = str(PAPER_LIGHTS / f"{name}.json") if (PAPER_LIGHTS / f"{name}.json").is_file() else "detect"
    if choice == "detect":
        specs = detected_lights(scene_dir, args.bright_threshold)
    elif choice == "none":
        specs = []
    else:
        specs = json.loads(Path(choice).read_text(encoding="utf-8"))["lights"]
        print(f"[replica] lights from {choice}")
    for spec in specs:
        add_light(spec)
    print(f"[replica] {len(specs)} lights added")

    if bpy.data.objects.get("Camera") is None:
        cam = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
        bpy.context.scene.collection.objects.link(cam)
        bpy.context.scene.camera = cam

    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out))
    print(f"[replica] saved {out}")


if __name__ == "__main__":
    main()
