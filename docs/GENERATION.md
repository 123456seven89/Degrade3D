# Generating Degrade3D data

This guide renders clean views of a 3D scene and the eight Degrade3D degradations at five severity levels, using the code in this repository. It covers the paper's 30 scenes and your own scenes.

- [How the pipeline works](#how-the-pipeline-works)
- [Requirements](#requirements)
- [Get the source scenes](#get-the-source-scenes)
- [Quick start: one scene](#quick-start-one-scene)
- [Step by step](#step-by-step)
- [Reproducing the paper's data](#reproducing-the-papers-data)
- [More scenes and other datasets](#more-scenes-and-other-datasets)
- [Output format](#output-format)
- [Speed and troubleshooting](#speed-and-troubleshooting)

To change severities or add new degradation types, see [CUSTOMIZE.md](CUSTOMIZE.md). Every parameter is listed in [PARAMETERS.md](PARAMETERS.md).

## How the pipeline works

```text
 scene mesh ──► Blender: clean render ─┬─► rgb/*.png        8-bit sRGB views
 + camera       (render_clean.py)      ├─► rgb_exr/*.exr    32-bit linear radiance
   trajectory                          └─► depth/*.exr      depth in metres
                                                │
   ┌────────────────────────────────────────────┤
   ▼                                            ▼
 Blender: scene-side degradations         Python: image-side degradations
 (render_degradations.py)                 (apply_image_degradations.py)
   fog            path-traced volume        low light       radiance → sensor noise → 8 bit
   defocus        thin-lens depth of field  over-exposure   radiance → spill + glare → 8 bit
   defocus_far    same, far focus           noise           8-bit image → Poisson-Gaussian
   motion_blur    camera moves during the   jpeg            8-bit image → JPEG round trip
                  shutter
```

The scene-side degradations re-render the scene in Blender with the same camera poses, lighting and render settings as the clean views, so the clean and degraded images differ only by the degradation. The image-side ones start from the clean render: low light and over-exposure from the linear radiance (before 8-bit quantization, where a real sensor applies them), noise and JPEG from the final 8-bit image.

## Requirements

### Blender 4.5.3 LTS

| | |
|---|---|
| Version | **Blender 4.5.3 LTS**, build hash `67807e1800cc` (released 2025-09-09) |
| Download | <https://download.blender.org/release/Blender4.5/> — e.g. `blender-4.5.3-linux-x64.tar.xz`, `blender-4.5.3-windows-x64.zip`, `blender-4.5.3-macos-arm64.dmg` |
| Used for | the clean render and the four scene-side degradations |
| Python packages | none: the scripts only use Blender's bundled Python and NumPy |

Use exactly this version to reproduce the paper's images. Path tracing, the denoiser (OpenImageDenoise) and the glTF/PLY importers change between Blender releases, so another version gives slightly different pixels. The paper's evaluation sets were rendered with 4.5.3 on Windows with an NVIDIA GPU (OptiX). Re-rendering an HM3D scene with the same build on a Linux CPU gave a peak signal-to-noise ratio (PSNR) of 72–77 dB against the paper's clean images and an identical depth map up to floating-point noise; see [Reproducing the paper's data](#reproducing-the-papers-data).

Check your installation:

```bash
blender --version    # first line: Blender 4.5.3 LTS; "build hash: 67807e1800cc"
```

Other 4.x versions will probably run the code but are untested. Blender 5.x is not supported: its compositor Python API, which the clean render uses to write depth and radiance, changed.

A GPU is optional. The scripts pick OptiX, CUDA, HIP or oneAPI when available and otherwise render on the CPU.

### Python for the image-side degradations

Python 3.9 or newer:

```bash
pip install -r requirements.txt     # numpy, scipy, pillow, OpenEXR
```

`OpenEXR` (the official Python bindings, version 3.3 or newer) reads the radiance and depth files. Do not substitute imageio's FreeImage plugin: it reads Blender's single-channel depth EXR files as zeros.

## Get the source scenes

Degrade3D does not redistribute the source meshes. Download them from the official sources under their terms:

| Dataset | Where | Files the adapter reads |
|---|---|---|
| ScanNet++ | <https://scannetpp.mlsg.cit.tum.de/scannetpp/> | `data/<scene_id>/scans/mesh_aligned_0.05.ply` |
| HM3D (v0.2) | <https://aihabitat.org/datasets/hm3d/> — `hm3d-val-glb-v0.2` (the paper's scenes 00801–00879 are in the validation split) | `<id>-<hash>/<hash>.glb` |
| Replica | <https://github.com/facebookresearch/Replica-Dataset> | `<scene>/mesh.ply`, `<scene>/textures/*.hdr`, `<scene>/habitat/sorted_faces.bin` (`sorted_faces.zip` from the Habitat link in the Replica README) |

Replica scenes are converted once into a `.blend` file that bakes the Ptex textures:

```bash
blender -b -P blender/build_replica_blend.py -- \
    --scene-dir /data/Replica/room_0 --out /data/replica_blend/room_0.blend
```

For the ten paper scenes this also restores the exact light objects used in the paper (`blender/d3d_bpy/replica/paper_lights/`). Replica surfaces are emissive, so these lights only matter for fog, which scatters their light.

## Quick start: one scene

```bash
python scripts/generate.py \
    --blender /opt/blender-4.5.3-linux-x64/blender \
    --adapter hm3d \
    --scene-path /data/hm3d/00834-AWUFxHEyV3T/AWUFxHEyV3T.glb \
    --trajectory trajectories/hm3d/00834-AWUFxHEyV3T.json \
    --config paper/hm3d \
    --out outputs/hm3d/00834-AWUFxHEyV3T
```

This renders the 10 clean views, then all eight degradations at levels 1–5 (400 degraded images). Useful options:

| Option | Effect |
|---|---|
| `--types fog,noise` | only these degradations |
| `--levels 1-3` or `--levels 2,5` | only these levels |
| `--frames 2` | only the first 2 views (quick test) |
| `--samples 128` | fewer path-tracing samples (faster, noisier; the paper used 512) |
| `--device CPU` | force CPU rendering; `--threads 32` limits CPU threads |
| `--config my_schedule.json` | your own severities ([CUSTOMIZE.md](CUSTOMIZE.md)) |
| `--rerender-clean` | render the clean views again even if `<out>/clean` exists |

`python scripts/generate.py -h` lists everything.

## Step by step

`generate.py` runs three steps, which you can also run yourself.

**1. Clean views** (Blender):

```bash
blender -b -P blender/render_clean.py -- \
    --adapter hm3d --scene-path <glb> \
    --trajectory trajectories/hm3d/00834-AWUFxHEyV3T.json \
    --out outputs/hm3d/00834-AWUFxHEyV3T/clean
```

**2. Scene-side degradations** (Blender), reusing the clean poses and depth:

```bash
blender -b -P blender/render_degradations.py -- \
    --adapter hm3d --scene-path <glb> \
    --clean outputs/hm3d/00834-AWUFxHEyV3T/clean \
    --out outputs/hm3d/00834-AWUFxHEyV3T/corruption \
    --config paper/hm3d --types fog,defocus,defocus_far,motion_blur --levels 1-5
```

**3. Image-side degradations** (plain Python, no Blender):

```bash
python scripts/apply_image_degradations.py \
    --clean outputs/hm3d/00834-AWUFxHEyV3T/clean \
    --out outputs/hm3d/00834-AWUFxHEyV3T/corruption \
    --config paper/hm3d --types low_light,over_exposure,noise,jpeg --levels 1-5
```

Step 3 only needs the clean folder, so you can apply new image-side settings to existing clean renders without Blender.

## Reproducing the paper's data

The 30 paper scenes and their camera trajectories are in `trajectories/<dataset>/<scene>.json`. The ten Replica scenes are also available pre-rendered on [Hugging Face](https://huggingface.co/datasets/123456seven89/Degrade3D-Replica), byte-identical to the paper's; ScanNet++ and HM3D have to be rendered here, since their terms do not allow sharing renders. Use the dataset's config:

| Dataset | Adapter | Scene path | Config |
|---|---|---|---|
| ScanNet++ | `scannetpp` | `data/<scene_id>/scans/mesh_aligned_0.05.ply` | `paper/scannetpp` |
| HM3D | `hm3d` | `<id>-<hash>/<hash>.glb` | `paper/hm3d` |
| Replica | `replica` | `<scene>.blend` from `build_replica_blend.py` | `paper/replica` |

For example, all ten HM3D scenes:

```bash
for traj in trajectories/hm3d/*.json; do
  scene=$(basename "$traj" .json)              # e.g. 00834-AWUFxHEyV3T
  glb=$(ls /data/hm3d/"$scene"/*.glb)
  python scripts/generate.py --blender "$BLENDER" --adapter hm3d \
      --scene-path "$glb" --trajectory "$traj" --config paper/hm3d \
      --out outputs/hm3d/"$scene"
done
```

`python scripts/show_config.py paper/replica --scene room_0` prints the severity table a scene receives, including per-scene exceptions.

**How close you get.** We regenerated parts of the paper's data with this code and compared the images:

| What | Compared on | Result |
|---|---|---|
| low light, noise, JPEG | all 50 images per type of HM3D 00834, ScanNet++ 3e6ceea56c and Replica office_3, plus noise on Replica room_0 | identical pixels |
| over-exposure | 50 images of HM3D 00834 | at most 1/255 per pixel apart (floating-point rounding across SciPy/NumPy versions) |
| clean render | 2 views of HM3D 00834 and 1 of Replica office_0 (from the paper's `.blend`), Linux CPU vs the paper's Windows GPU | PSNR 72–77 dB (HM3D), 65 dB (Replica); depth equal up to floating-point noise |
| defocus, far-focus defocus | level 3, view 0001 of HM3D 00834 | PSNR 74.1 / 73.7 dB; same focus distance (1.80 m / 7.40 m) |
| motion blur | level 5, views 0001 and 0008 of HM3D 00834 | PSNR 71.3 dB (0001); 73.9 dB (0008, with `quaternion_fix: false`, see below) |
| fog | level 3, view 0001 of HM3D 00834 | PSNR 43.7 dB (at most 8/255 per pixel apart; volume scattering is the noisiest part of the render, and CPU and GPU draw different random samples) |

Path-traced images depend on the Blender build, the compute device and the sampler, so the scene-side images match the paper closely but not bit for bit. The image-side degradations are deterministic given the clean render (fixed seeds), so they reproduce exactly from the paper's clean images.

**Motion blur.** The paper's motion-blur images were rendered before a keyframe bug was fixed: in 35 of the 1,500 motion-blur images, one camera keyframe was stored as the opposite-sign quaternion, which swings the camera through a large unintended rotation during the exposure. The configs here enable the fix (`"quaternion_fix": true`). To reproduce the paper's images including those 35, set it to `false` (see [CUSTOMIZE.md](CUSTOMIZE.md)).

## More scenes and other datasets

The paper uses 30 scenes, but nothing in the pipeline is tied to them. Each scene needs only a scene file and a trajectory, so the benchmark can grow to more scenes, or move to another dataset. Which path fits depends on what your data contains:

| Your data | Adapter / script | Types you get |
|---|---|---|
| more scenes of ScanNet++, HM3D or Replica | `--adapter scannetpp \| hm3d \| replica` | all eight, plus clean depth |
| other datasets with scene meshes | `--adapter mesh` | all eight, plus clean depth |
| image-only datasets (no mesh) | `scripts/apply_image_degradations.py` | low light, over-exposure, noise, JPEG |

Images rendered from another dataset stay under that dataset's terms.

### More scenes of ScanNet++, HM3D or Replica

Use the same adapter and config as for the paper's scenes, and write a trajectory for the new scene (format below). For example, any other HM3D scene:

```bash
python scripts/generate.py --blender "$BLENDER" --adapter hm3d \
    --scene-path /data/hm3d/00800-TEEsavR23oF/TEEsavR23oF.glb \
    --trajectory my_trajectories/00800-TEEsavR23oF.json \
    --config paper/hm3d --out outputs/hm3d/00800-TEEsavR23oF
```

New Replica scenes need a `.blend` first (`build_replica_blend.py`, see [Get the source scenes](#get-the-source-scenes)). Their fog lights then come from automatic detection of bright texture tiles instead of the paper's hand-checked lights; look at one fog view and, if needed, adjust `--bright-threshold` or pass your own lights file with `--lights`.

### Other datasets with scene meshes

Use the `mesh` adapter for any mesh Blender can import (`.ply`, `.obj`, `.glb`/`.gltf`, `.fbx`):

```bash
python scripts/generate.py --blender "$BLENDER" \
    --adapter mesh --scene-path my_room.glb --up-axis Z --shading unlit \
    --trajectory my_room_traj.json --config paper/common --out outputs/my_room
```

| Option | Meaning |
|---|---|
| `--up-axis Z \| Y \| -Y` | which axis of the imported mesh points up; it is rotated to +Z |
| `--shading unlit` | for scans whose colours already contain the lighting (vertex colours or photo textures): surfaces are rendered as emitters, as in the paper |
| `--shading lit` | keep the imported materials and light them with the white world; for synthetic scenes (open them in Blender and add lamps for anything better) |
| `--emission-boost 30` | `unlit` only: turn near-white texels (lamps, windows) into HDR emitters so fog glows around them, as for HM3D in the paper |

**Trajectory file.** A JSON file with the camera intrinsics and one entry per view. Give each view either a 4x4 camera-to-world matrix in Blender's camera convention (x right, y up, looking along -z) or a position and a point to look at:

```json
{
  "scene_name": "my_room",
  "camera_intrinsics": {"width": 1024, "height": 768, "hfov_deg": 60.0},
  "frames": [
    {"id": "0001", "position": [1.0, -2.0, 1.5], "look_at": [3.0, 0.5, 1.3]},
    {"id": "0002", "transform_matrix": [[1,0,0,0],[0,0,-1,-3],[0,1,0,1.5],[0,0,0,1]]}
  ]
}
```

Coordinates are in the world frame of the loaded scene (after `--up-axis`), in metres. To get poses, open the mesh in Blender, place a camera, and read `camera.matrix_world`; or convert poses from your own capture (OpenCV/COLMAP camera axes differ from Blender's by a 180° rotation about x).

**Scale.** Everything is in metres and the defaults suit room-sized indoor scenes. For much larger or outdoor scenes, give the fog lower densities, widen the focus range of the two defocus types (`min_focus_m`, `max_focus_m`) and check the fog box padding; all of these are config entries ([CUSTOMIZE.md](CUSTOMIZE.md), [PARAMETERS.md](PARAMETERS.md)). Render one or two views at a few levels and look at them before rendering everything.

### Image-only datasets

Datasets that only have photos or video frames (for example, multi-view captures used for reconstruction) can still get the four image-side types. Put a `meta.json` next to the images that lists them:

```json
{
  "scene_name": "my_capture",
  "frames": [
    {"id": "0001", "rgb_path": "images/0001.jpg", "rgb_exr_path": "images/0001.jpg"},
    {"id": "0002", "rgb_path": "images/0002.jpg", "rgb_exr_path": "images/0002.jpg"}
  ]
}
```

```bash
python scripts/apply_image_degradations.py --clean /data/my_capture --out outputs/my_capture/corruption \
    --config paper/common --types low_light,over_exposure,noise,jpeg
```

Paths are relative to the folder given with `--clean`; PNG and JPEG both work, and outputs are written as `<id>.png`. `rgb_path` is the input of noise and JPEG; `rgb_exr_path` is the input of low light and over-exposure, which normally read linear radiance from an EXR. Pointing it at the photo makes them decode the photo with the sRGB curve instead. This is an approximation: a photo has already been clipped at white and tone-mapped by the camera, so over-exposure has no bright highlights above white to spread and low light starts from processed rather than raw values. Fog, defocus and motion blur need scene geometry and are not available for image-only data.

## Output format

```text
outputs/hm3d/00834-AWUFxHEyV3T/
├── clean/
│   ├── meta.json              intrinsics, camera-to-world poses, render settings, Blender version
│   ├── rgb/0001.png …         8-bit sRGB views
│   ├── rgb_exr/0001.exr …     32-bit linear radiance (RGB)
│   └── depth/depth_0001.exr … 32-bit depth along the view axis, metres
└── corruption/
    └── <type>/severity_<k>/
        ├── meta.json          the exact parameters used (after all merging) and per-frame extras
        └── rgb/0001.png …
```

This matches the layout of the released evaluation sets. Depth and poses are shared: a degradation never changes the geometry, so `clean/depth` is the ground truth for every condition.

## Speed and troubleshooting

- **Time.** Measured at 512 samples on 32 CPU threads of a shared server (HM3D 00834, 1024 × 768): a clean, defocus or motion-blur view takes 3–8 s, a fog view about 9 min (volume scattering dominates). For fog, use a GPU if you have one (`--device OPTIX` or `CUDA`). The image-side types take well under a second per view. For quick tests, use `--frames 1 --samples 64`.
- **"Error: Not freed memory blocks"** at the end of a Blender run is a harmless Blender message; the run succeeded if the script printed `done`.
- **"no object named 'mesh'"** (Replica): build the `.blend` with `build_replica_blend.py` first.
- **Everything is black or white**: check `--up-axis` and that the trajectory is in the same world frame; render one view with `--frames 1` and look at it.
- **Fog looks like a white wall**: fog density is relative to scene size; lower the fog levels in your config.
- **GPU not used**: pass `--device OPTIX` (or `CUDA`, `HIP`, `ONEAPI`) to see the error; Blender also needs a driver that supports the card.
