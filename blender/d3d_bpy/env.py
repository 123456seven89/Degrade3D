"""Shared render environment.

Clean and degraded views must differ only by the degradation, so every
render (clean or degraded, any dataset) goes through :func:`setup_render`
with the same settings:

* Cycles, 512 samples, adaptive sampling (threshold 0.01), OpenImageDenoise
* volume step rate 0.1, max 1024 steps, 2 volume bounces (fog scattering)
* white world background at strength 0.5 (only visible through mesh holes,
  because scene materials are emissive), Standard view transform (sRGB)
* 1024 x 768 pinhole camera with a 60 degree horizontal field of view
"""
from __future__ import annotations

import glob
import json
import math
import os
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

DEFAULT_RENDER = {
    "width": 1024,
    "height": 768,
    "hfov_deg": 60.0,
    "samples": 512,
    "adaptive_threshold": 0.01,
    "denoise": True,
    "volume_step_rate": 0.1,
    "volume_max_steps": 1024,
    "volume_bounces": 2,
    "world_color": (1.0, 1.0, 1.0),
    "world_strength": 0.5,
    "view_transform": "Standard",
    "clip_start": 0.02,
    "clip_end": 200.0,
}


# ---------------------------------------------------------------------------
# Engine, world, colour management
# ---------------------------------------------------------------------------
def setup_device(device: str = "auto") -> str:
    """Use a GPU (OptiX, CUDA, HIP, oneAPI, in that order) unless told not to."""
    cycles = bpy.context.scene.cycles
    if device.upper() == "CPU":
        cycles.device = "CPU"
        return "CPU"
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        backends = ("OPTIX", "CUDA", "HIP", "ONEAPI") if device.upper() in ("AUTO", "GPU") else (device.upper(),)
        for backend in backends:
            try:
                prefs.compute_device_type = backend
                prefs.refresh_devices()
            except Exception:
                continue
            gpus = [d for d in prefs.devices if d.type != "CPU"]
            if gpus:
                for d in prefs.devices:
                    d.use = d.type != "CPU"
                cycles.device = "GPU"
                print(f"[env] Cycles on GPU ({backend}): {[d.name for d in gpus]}")
                return backend
    except Exception as exc:  # pragma: no cover - depends on the machine
        print(f"[env] GPU setup failed ({exc}); using CPU")
    cycles.device = "CPU"
    print("[env] Cycles on CPU")
    return "CPU"


def setup_world(color=(1.0, 1.0, 1.0), strength=0.5) -> None:
    scene = bpy.context.scene
    if scene.world is None:
        scene.world = bpy.data.worlds.new("World")
    world = scene.world
    world.use_nodes = True
    nt = world.node_tree
    bg = next((n for n in nt.nodes if n.type == "BACKGROUND"), None) or nt.nodes.new("ShaderNodeBackground")
    out = next((n for n in nt.nodes if n.type == "OUTPUT_WORLD"), None) or nt.nodes.new("ShaderNodeOutputWorld")
    bg.inputs["Color"].default_value = (*color, 1.0)
    bg.inputs["Strength"].default_value = strength
    if not any(l.from_node == bg and l.to_socket == out.inputs["Surface"] for l in nt.links):
        for l in list(nt.links):
            if l.to_socket == out.inputs["Surface"]:
                nt.links.remove(l)
        nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def setup_view(view_transform: str = "Standard") -> None:
    vs = bpy.context.scene.view_settings
    vs.view_transform = view_transform
    vs.look = "None"
    vs.exposure = 0.0
    vs.gamma = 1.0
    bpy.context.scene.display_settings.display_device = "sRGB"


def setup_render(render: dict | None = None, device: str = "auto") -> dict:
    """Apply the shared engine, world, view and output settings."""
    r = dict(DEFAULT_RENDER)
    r.update(render or {})
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    cy = scene.cycles
    cy.samples = int(r["samples"])
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = float(r["adaptive_threshold"])
    cy.use_denoising = bool(r["denoise"])
    if r["denoise"] and hasattr(cy, "denoiser"):
        try:
            cy.denoiser = "OPENIMAGEDENOISE"
        except Exception:
            pass
    cy.volume_step_rate = float(r["volume_step_rate"])
    cy.volume_max_steps = int(r["volume_max_steps"])
    cy.volume_bounces = int(r["volume_bounces"])
    r["device"] = setup_device(device)
    setup_world(r["world_color"], r["world_strength"])
    setup_view(r["view_transform"])
    scene.render.resolution_x = int(r["width"])
    scene.render.resolution_y = int(r["height"])
    scene.render.resolution_percentage = 100
    set_png_output()
    scene.render.use_motion_blur = False
    return r


def set_png_output() -> None:
    s = bpy.context.scene.render.image_settings
    s.file_format = "PNG"
    s.color_mode = "RGB"
    s.color_depth = "8"


# ---------------------------------------------------------------------------
# Camera and trajectories
# ---------------------------------------------------------------------------
def make_camera(width: int, height: int, hfov_deg: float, clip_start: float, clip_end: float, name: str = "Camera"):
    """Pinhole camera with a horizontal sensor fit (36 mm sensor)."""
    cam = bpy.data.objects.get(name)
    if cam is None or cam.type != "CAMERA":
        cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
        bpy.context.scene.collection.objects.link(cam)
    cd = cam.data
    cd.type = "PERSP"
    cd.sensor_fit = "HORIZONTAL"
    cd.sensor_width = 36.0
    cd.sensor_height = 36.0 * height / width
    cd.lens_unit = "MILLIMETERS"
    cd.lens = 18.0 / math.tan(math.radians(hfov_deg / 2.0))
    cd.shift_x = cd.shift_y = 0.0
    cd.clip_start = clip_start
    cd.clip_end = clip_end
    cd.dof.use_dof = False
    if cam.animation_data is not None:
        cam.animation_data_clear()
    bpy.context.scene.camera = cam
    return cam


def intrinsics(width: int, height: int, hfov_deg: float) -> dict:
    f = (width / 2.0) / math.tan(math.radians(hfov_deg / 2.0))
    return {"fx": f, "fy": f, "cx": (width - 1) / 2.0, "cy": (height - 1) / 2.0,
            "width": width, "height": height, "hfov_deg": hfov_deg}


def look_at_matrix(position, target, up=(0.0, 0.0, 1.0)) -> Matrix:
    """Camera-to-world matrix looking from ``position`` at ``target``."""
    eye = Vector(position)
    direction = (Vector(target) - eye).normalized()
    rot = direction.to_track_quat("-Z", "Y").to_matrix().to_4x4()
    rot.translation = eye
    return rot


def load_trajectory(path: str | Path) -> dict:
    """Read a trajectory file. Each frame needs an ``id`` and either a 4x4
    ``transform_matrix`` (camera-to-world, Blender camera convention: -Z
    forward, +Y up) or a ``position`` plus ``look_at`` point."""
    traj = json.loads(Path(path).read_text(encoding="utf-8"))
    frames = traj["frames"]
    for i, fr in enumerate(frames):
        fr.setdefault("id", f"{i + 1:04d}")
        if "transform_matrix" not in fr:
            if "position" not in fr or "look_at" not in fr:
                raise ValueError(f"frame {fr['id']}: need transform_matrix or position + look_at")
            m = look_at_matrix(fr["position"], fr["look_at"])
            fr["transform_matrix"] = [[m[r][c] for c in range(4)] for r in range(4)]
        if "position" not in fr:
            fr["position"] = [row[3] for row in fr["transform_matrix"][:3]]
    return traj


# ---------------------------------------------------------------------------
# Outputs
# ---------------------------------------------------------------------------
def setup_clean_outputs(depth_dir: Path, exr_dir: Path):
    """Compositor file outputs for the depth pass (32-bit EXR, metres along
    the view axis) and the denoised linear radiance (32-bit RGB EXR)."""
    scene = bpy.context.scene
    scene.view_layers[0].use_pass_z = True
    scene.use_nodes = True
    nt = scene.node_tree
    nt.nodes.clear()
    rl = nt.nodes.new("CompositorNodeRLayers")
    comp = nt.nodes.new("CompositorNodeComposite")
    nt.links.new(rl.outputs["Image"], comp.inputs["Image"])

    dout = nt.nodes.new("CompositorNodeOutputFile")
    dout.format.file_format = "OPEN_EXR"
    dout.format.color_depth = "32"
    dout.format.color_mode = "BW"
    dout.base_path = str(depth_dir)
    dout.file_slots.clear()
    dout.file_slots.new("depth")
    nt.links.new(rl.outputs["Depth"], dout.inputs["depth"])

    eout = nt.nodes.new("CompositorNodeOutputFile")
    eout.format.file_format = "OPEN_EXR"
    eout.format.color_depth = "32"
    eout.format.color_mode = "RGB"
    eout.base_path = str(exr_dir)
    eout.file_slots.clear()
    eout.file_slots.new("img")
    nt.links.new(rl.outputs["Image"], eout.inputs["img"])
    return dout, eout


def mute_file_outputs() -> None:
    """Degraded renders only write the PNG; silence any compositor file outputs."""
    scene = bpy.context.scene
    if scene.use_nodes and scene.node_tree is not None:
        for node in scene.node_tree.nodes:
            if node.type == "OUTPUT_FILE":
                node.mute = True


def rename_frame_output(pattern: str, target: Path) -> None:
    """File output nodes append the frame number; give the file a fixed name."""
    hits = sorted(glob.glob(pattern))
    if not hits:
        return
    if target.exists():
        target.unlink()
    os.rename(hits[0], target)
    for stale in hits[1:]:
        os.remove(stale)


def render_still(path: Path) -> None:
    bpy.context.scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def blender_info() -> dict:
    return {
        "blender_version": bpy.app.version_string,
        "blender_build_hash": bpy.app.build_hash.decode() if isinstance(bpy.app.build_hash, bytes) else str(bpy.app.build_hash),
        "cycles_device": bpy.context.scene.cycles.device,
    }
