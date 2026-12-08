<div align="center">

# Degrade3D: Benchmarking Corruption Robustness for Feed-forward 3D Reconstruction Models

**AAAI 2027**

Zhiheng Zhang<sup>1</sup>, Dongliang Xu<sup>1</sup>, Xiangtao Kong<sup>2</sup>, Shengliang Liu<sup>1</sup>, Tianyu Wang<sup>3</sup>, Yue Yao<sup>1</sup>

<sup>1</sup>Shandong University &nbsp; <sup>2</sup>The Hong Kong Polytechnic University &nbsp; <sup>3</sup>Mohamed bin Zayed University of Artificial Intelligence

[![Paper](https://img.shields.io/badge/Paper-arXiv%202612.02105-b31b1b)](https://arxiv.org/abs/2612.02105)
[![Project Page](https://img.shields.io/badge/Project-Page-1f6f78)](https://123456seven89.github.io/Degrade3D/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

<img src="assets/overview.webp" width="100%" alt="Degrade3D overview: scene meshes and camera poses are rendered in Blender into clean views, depth and eight degradations (fog, defocus, far-focus defocus, motion blur, low light, overexposure, noise, JPEG)">

</div>

This repository contains the degradation-synthesis pipeline of Degrade3D. Give it a 3D scene mesh and a camera trajectory, and it renders clean views (RGB, linear radiance, depth, camera poses) together with eight physically based degradations at any severity you configure. It is the code that produced the Degrade3D benchmark, and it works just as well on your own scenes, with your own severity levels and with degradation types you add yourself.

## News

- **2026-12** Benchmark data: the Replica scenes are on [Hugging Face](https://huggingface.co/datasets/123456seven89/Degrade3D-Replica).
- **2026-12** Degradation-synthesis code released.
- **2026-12** Degrade3D is accepted to AAAI 2027.

## Degradation types

Each degradation is applied where it happens in a real camera, so a clean view and its degraded versions share the same scene, poses and depth.

| Type | Where it acts | What it simulates | Main severity parameter |
|---|---|---|---|
| `fog` | 3D scene, path-traced in Blender | patchy scattering volume filling the room; glows around lights | `ramp_bright` (density) |
| `defocus` | 3D scene, path-traced | thin-lens depth of field, focused near, background blurred | `fstop` |
| `defocus_far` | 3D scene, path-traced | focused far, foreground blurred | `fstop` |
| `motion_blur` | 3D scene, path-traced | camera translates and rotates during the exposure | `translation_m`, `rotation_deg` |
| `low_light` | linear radiance, before 8-bit | under-exposure, then photon shot noise, read noise, row banding and ISO gain | `ev` (+ noise terms) |
| `over_exposure` | linear radiance, before 8-bit | over-exposure with sensor spill, lens glare and highlight desaturation | `ev` (+ spill and glare) |
| `noise` | 8-bit image | Poisson–Gaussian sensor noise | `lambda` |
| `jpeg` | 8-bit image | JPEG compression, optionally after downscaling | `quality` |

## Data

The benchmark has 30 indoor scenes, ten from each source dataset. Each scene has ten views, clean and under the eight degradations at five severity levels, with depth and camera poses.

| Scenes | How to get them |
|---|---|
| Replica (10) | Download from [Hugging Face](https://huggingface.co/datasets/123456seven89/Degrade3D-Replica) after agreeing to the Replica terms (4.4 GB). The files are identical to those used in the paper. |
| ScanNet++ (10) | Their terms do not allow us to share renders. Apply for access on the [ScanNet++ website](https://scannetpp.mlsg.cit.tum.de/scannetpp/), then render the scenes with this code. |
| HM3D (10) | The same: request [HM3D](https://aihabitat.org/datasets/hm3d/) from Matterport, then render the scenes with this code. |

The camera trajectories and per-dataset severity settings of all 30 scenes are in this repository, and [Reproducing the paper's data](docs/GENERATION.md#reproducing-the-papers-data) gives the commands. Images rendered this way match the paper's closely but not bit for bit: path tracing differs by tiny amounts between Blender builds and devices, while the image-side degradations are deterministic.

All renders stay under the terms of their source dataset: non-commercial research only, and cite the source dataset alongside Degrade3D.

## Installation

**Blender 4.5.3 LTS** renders the clean views and the four scene-side types. Use this exact version (build hash `67807e1800cc`) to reproduce the paper's images; download it from <https://download.blender.org/release/Blender4.5/>. Blender needs no extra Python packages. Other 4.x versions are untested; Blender 5.x is not supported.

```bash
blender --version    # Blender 4.5.3 LTS, build hash: 67807e1800cc
```

**Python 3.9+** runs the four image-side types:

```bash
git clone https://github.com/123456seven89/Degrade3D.git && cd Degrade3D
pip install -r requirements.txt     # numpy, scipy, pillow, OpenEXR
```

A GPU is optional (OptiX, CUDA, HIP or oneAPI); without one, Blender renders on the CPU.

## Quick start

Download a scene from its official source (ScanNet++, Replica or HM3D; this repository does not redistribute them), then render the clean views and all degradations in one command:

```bash
export BLENDER=/path/to/blender-4.5.3-linux-x64/blender

python scripts/generate.py --blender "$BLENDER" --adapter hm3d \
    --scene-path /data/hm3d/00834-AWUFxHEyV3T/AWUFxHEyV3T.glb \
    --trajectory trajectories/hm3d/00834-AWUFxHEyV3T.json \
    --config paper/hm3d --out outputs/hm3d/00834-AWUFxHEyV3T
```

```text
outputs/hm3d/00834-AWUFxHEyV3T/
├── clean/      rgb/*.png, rgb_exr/*.exr (linear radiance), depth/*.exr (metres), meta.json (intrinsics, poses)
└── corruption/<type>/severity_<k>/   rgb/*.png and meta.json with the exact parameters used
```

Useful options: `--types fog,noise` and `--levels 1,3` render a subset; `--frames 1 --samples 64` makes a quick test; `--device OPTIX` selects the GPU. Camera trajectories of all 30 benchmark scenes are in `trajectories/`, and `--config paper/scannetpp | paper/hm3d | paper/replica` selects the paper's severities for each dataset.

## Extend to more scenes and other datasets

The 30 benchmark scenes are a starting point, not a limit. You can add scenes, or carry the same degradations to other datasets, depending on what your data contains:

| Your data | What you can generate | How |
|---|---|---|
| more scenes of ScanNet++, Replica or HM3D | clean views, depth and all eight types | the same `--adapter` (`scannetpp`, `replica`, `hm3d`) with a new trajectory |
| other datasets with 3D scene meshes: scans with vertex colours or photo textures, or synthetic scenes with materials | clean views, depth and all eight types | `--adapter mesh` (any `.ply`, `.obj`, `.glb`, `.fbx`, `.blend`), choosing `--up-axis` and `--shading unlit` (scans) or `lit` (synthetic) |
| image-only datasets (photos or video frames, no mesh) | the four image-side types: low light, over-exposure, noise, JPEG | list the images in a small `meta.json` and run `scripts/apply_image_degradations.py` |

A **trajectory** is a JSON file with the camera intrinsics and, per view, either a position plus a look-at point or a 4 × 4 camera-to-world matrix. Take the poses from your dataset (OpenCV/COLMAP axes need a 180° flip about x), place cameras in Blender, or list positions by hand; any number of views per scene works. Everything is in metres, and the defaults suit room-sized indoor scenes: for much larger or outdoor scenes, retune the fog density and the focus range of the two defocus types in a config (see the DIY sections below).

Step-by-step instructions for each case, including the trajectory format and the `meta.json` for image-only data: [docs/GENERATION.md](docs/GENERATION.md#more-scenes-and-other-datasets). Data you render from another dataset stays under that dataset's terms.

## DIY: your own severities

Severities live in JSON configs, never in the code. A config can extend another one and change only what it needs. Save this as `configs/my_schedule.json`:

```json
{
  "name": "my_schedule",
  "extends": "paper/common",
  "degradations": {
    "fog":         {"levels": {"1": {"ramp_bright": 0.5}, "6": {"ramp_bright": 4.0}}},
    "noise":       {"levels": {"6": {"lambda": 1.2, "sigma_read": 0.4, "sigma_row": 0.2}}},
    "motion_blur": {"params": {"interpolation": "LINEAR"}}
  }
}
```

This makes fog level 1 lighter, adds a sixth, stronger level to fog and noise, and makes motion blur sweep exactly the nominal camera motion. Everything else stays as in the paper. Check the result, then render with it:

```bash
python scripts/show_config.py my_schedule            # print every level's merged parameters
python scripts/generate.py ... --config my_schedule --types fog,noise --levels 1,6
```

Which parameter to change for each type, and in which direction it gets stronger, is listed in [CUSTOMIZE.md](docs/CUSTOMIZE.md#2-which-parameter-controls-each-degradation). Every parameter, with its physical meaning and default, is in [PARAMETERS.md](docs/PARAMETERS.md).

## DIY: new degradation types

A new type is one Python file passed as a plugin; nothing in the repository has to change. Decide first where it happens:

| It happens… | Examples | Write |
|---|---|---|
| on light before the sensor digitises it | vignetting, colour cast, chromatic aberration | NumPy function on linear radiance (`SOURCE = "exr"`) |
| after the image is stored | compression, resizing, packet loss | NumPy function on the 8-bit image (`SOURCE = "png"`) |
| in the 3D scene | haze, smoke, rain, rolling shutter | Blender module that changes the scene, renders, then undoes the change |

An image-side plugin, complete:

```python
# my_vignetting.py
import math
import numpy as np
from degrade3d.image_io import linear_to_srgb_u8

NAME = "vignetting"                  # config key and output folder
SOURCE = "exr"                       # input: linear radiance (float32, H x W x 3)
DEFAULTS = {"falloff_power": 4.0, "hfov_deg": 60.0}
LEVEL_KEYS = ("strength",)           # every level must set these

def level_rng(params, level):        # random generator for the level, or None
    return None

def apply(image, params, *, level, frame_id, rng):
    h, w, _ = image.shape
    f = (w / 2) / math.tan(math.radians(params["hfov_deg"] / 2))
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    cos_t = f / np.sqrt(f**2 + (x - (w - 1) / 2) ** 2 + (y - (h - 1) / 2) ** 2)
    gain = 1 - params["strength"] * (1 - cos_t ** params["falloff_power"])
    return linear_to_srgb_u8(np.clip(image * gain[..., None], 0, 1))     # uint8, H x W x 3
```

Give it levels in a config (`"vignetting": {"levels": {"1": {"strength": 0.2}, …}}`) and pass the file:

```bash
python scripts/generate.py ... --config my_schedule --types vignetting --image-plugin my_vignetting.py
```

Scene-side plugins work the same way with `--scene-plugin`. Two working examples, `examples/plugins/vignetting.py` and `examples/plugins/haze.py`, come with levels in `configs/examples/plugins_demo.json`. [CUSTOMIZE.md](docs/CUSTOMIZE.md#4-adding-a-new-degradation-type) explains the interfaces, randomness and how to make a plugin built-in.

## Documentation

| Guide | Contents |
|---|---|
| [docs/GENERATION.md](docs/GENERATION.md) | installation, step-by-step generation, scene adapters, reproducing the paper's data, your own scenes and trajectories, output format, speed, troubleshooting |
| [docs/CUSTOMIZE.md](docs/CUSTOMIZE.md) | config format, which parameter controls each type, recipes (milder, stronger, more levels, per-scene), plugins, calibrating a new schedule |
| [docs/PARAMETERS.md](docs/PARAMETERS.md) | every parameter of every type: physics, defaults, and the paper's values per dataset |

```text
degrade3d/          image-side degradations, config loader, image I/O (pure Python)
blender/            Blender scripts: clean render, scene-side degradations, scene loaders
configs/paper/      severities used in the paper (ScanNet++, HM3D, Replica)
configs/examples/   example custom configs
trajectories/       camera trajectories of the 30 benchmark scenes
examples/plugins/   example plugins (vignetting, haze)
scripts/            generate.py (end to end), apply_image_degradations.py, show_config.py
```

## Release plan

- [x] Project page
- [x] Degradation-synthesis pipeline: Blender 4.5.3 scripts, degradation modules, severity configs, tutorials
- [x] Camera trajectories of the 30 benchmark scenes and the paper's per-dataset parameters
- [ ] Evaluation toolkit: data loaders, metrics and wrappers for the evaluated models
- [x] Benchmark data: Replica scenes on [Hugging Face](https://huggingface.co/datasets/123456seven89/Degrade3D-Replica); ScanNet++ and HM3D are rendered with this code (see [Data](#data))

## Citation

```bibtex
@inproceedings{zhang2027degrade3d,
  title     = {Benchmarking Corruption Robustness for Feed-forward 3D Reconstruction Models},
  author    = {Zhang, Zhiheng and Xu, Dongliang and Kong, Xiangtao and Liu, Shengliang and Wang, Tianyu and Yao, Yue},
  booktitle = {Proceedings of the AAAI Conference on Artificial Intelligence},
  year      = {2027}
}
```

## License

The code, configs and camera trajectories in this repository are released under the [MIT License](LICENSE).

The license does not cover the source datasets. ScanNet++, Replica and HM3D, and any images rendered from their scenes, remain under their original terms (see [Data](#data)). The Replica renders on Hugging Face are shared under the [Replica Dataset Research Terms](https://github.com/facebookresearch/Replica-Dataset/blob/main/LICENSE).
