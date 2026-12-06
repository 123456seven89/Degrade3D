<div align="center">

# Degrade3D: Benchmarking Corruption Robustness for Feed-forward 3D Reconstruction Models

**AAAI 2027**

Zhiheng Zhang<sup>1</sup>, Dongliang Xu<sup>1</sup>, Xiangtao Kong<sup>2</sup>, Shengliang Liu<sup>1</sup>, Tianyu Wang<sup>3</sup>, Yue Yao<sup>1</sup>

<sup>1</sup>Shandong University &nbsp; <sup>2</sup>The Hong Kong Polytechnic University &nbsp; <sup>3</sup>Mohamed bin Zayed University of Artificial Intelligence

[![Project Page](https://img.shields.io/badge/Project-Page-1f6f78)](https://123456seven89.github.io/Degrade3D/)
<!-- TODO: arXiv badge, e.g. [![arXiv](https://img.shields.io/badge/arXiv-XXXX.XXXXX-b31b1b)](https://arxiv.org/abs/XXXX.XXXXX) -->
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

<img src="assets/teaser.webp" width="760" alt="Clean and degraded view sequences and the resulting reconstructions">

</div>

Degrade3D renders paired clean and degraded views from the ground-truth meshes of ScanNet++, Replica and HM3D with a physically based pipeline, and evaluates feed-forward 3D reconstruction models on camera pose, depth and reconstruction under eight degradation types at five severity levels.

## News

- **2026-12** Degradation-generation code released: render clean views and all eight degradations for the paper's scenes or your own, see [Generate degraded data](#generate-degraded-data).
- **2026-12** Degrade3D is accepted to AAAI 2027. The evaluation toolkit and data are being prepared for release; see the [release plan](#release-plan).

## Benchmark at a glance

| | |
|---|---|
| Scenes | 30 indoor scenes, 10 each from ScanNet++, Replica and HM3D |
| Views | ordered 10-view sequence per scene, 1024&times;768, 60&deg; horizontal FoV |
| Conditions | clean + 8 degradation types &times; 5 severities = 41 per scene (12,300 images) |
| Tasks | pose (AUC@5), depth (AbsRel), reconstruction (Overall, m) |
| Models | 14, evaluated zero-shot with released weights |

Degradation types and where they act in image formation:

| Path-traced in the scene (Blender Cycles) | Linear radiance (before 8-bit quantization) | 8-bit image |
|---|---|---|
| fog, defocus, far-focus defocus, motion blur | low light, over-exposure | sensor noise, JPEG |

## Generate degraded data

This repository contains the pipeline that produced Degrade3D. The four scene-side types are path-traced in **Blender 4.5.3 LTS** (build hash `67807e1800cc`), the version used for the paper; the four image-side types run in Python on the clean render.

```bash
pip install -r requirements.txt     # numpy, scipy, pillow, OpenEXR (for the image-side types)
export BLENDER=/path/to/blender-4.5.3-linux-x64/blender

python scripts/generate.py --blender "$BLENDER" --adapter hm3d \
    --scene-path /data/hm3d/00834-AWUFxHEyV3T/AWUFxHEyV3T.glb \
    --trajectory trajectories/hm3d/00834-AWUFxHEyV3T.json \
    --config paper/hm3d --out outputs/hm3d/00834-AWUFxHEyV3T
```

This writes `clean/` (RGB, linear radiance, depth, poses) and `corruption/<type>/severity_<k>/` for all eight types and five levels. The source scenes are not redistributed; download them from ScanNet++, Replica and HM3D (see [Source datasets](#source-datasets)).

| Guide | What it covers |
|---|---|
| [docs/GENERATION.md](docs/GENERATION.md) | installation, Blender version, step-by-step generation, reproducing the paper's data, your own scenes, output format |
| [docs/CUSTOMIZE.md](docs/CUSTOMIZE.md) | changing severities (milder, stronger, more levels, per-scene), adding your own degradation types as plugins |
| [docs/PARAMETERS.md](docs/PARAMETERS.md) | every parameter of every type, its physical meaning, defaults and the paper's values per dataset |

```text
degrade3d/                  image-side degradations, config loader, image I/O (pure Python)
blender/                    Blender scripts: clean render, scene-side degradations, scene loaders
configs/paper/              severity schedules used in the paper (ScanNet++, HM3D, Replica)
configs/examples/           example custom schedules
trajectories/               camera trajectories of the 30 benchmark scenes
examples/plugins/           two example plugins (vignetting, haze)
scripts/                    generate.py (end to end), apply_image_degradations.py, show_config.py
```

## Leaderboard

*Degraded* is the mean over the 40 degraded conditions on all 30 scenes. RmCE compares each model's error increase over its own clean error with that of VGGT, averaged over degradation types (VGGT = 100, lower is better). &dagger; marks test-time global alignment.

| Model | Pose Clean &uarr; | Pose Degraded &uarr; | Pose RmCE &darr; | Depth Clean &darr; | Depth Degraded &darr; | Depth RmCE &darr; | Recon Clean &darr; | Recon Degraded &darr; | Recon RmCE &darr; |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| DA3-Giant | **0.988** | **0.587** | 87.6 | **0.014** | 0.126 | 115.2 | **0.019** | 0.223 | 108.8 |
| VGGT-&Omega; | 0.959 | 0.548 | 84.5 | 0.016 | 0.124 | 79.7 | 0.022 | 0.197 | 68.8 |
| DA3-Large | 0.918 | 0.408 | 113.9 | 0.019 | 0.154 | 152.4 | 0.028 | 0.280 | 150.9 |
| VGGT | 0.904 | 0.433 | 100.0 | 0.018 | 0.153 | 100.0 | 0.023 | 0.258 | 100.0 |
| &pi;<sup>3</sup> | 0.864 | 0.509 | 72.8 | 0.020 | **0.102** | **62.8** | 0.028 | **0.175** | **57.8** |
| MASt3R&dagger; | 0.831 | 0.363 | 103.4 | 0.054 | 0.275 | 270.4 | 0.049 | 0.273 | 145.1 |
| DUSt3R&dagger; | 0.727 | 0.209 | 114.0 | 0.038 | 0.298 | 298.2 | 0.050 | 0.466 | 254.8 |
| MapAnything | 0.632 | 0.218 | 89.3 | 0.035 | 0.246 | 176.6 | 0.045 | 0.327 | 130.5 |
| FastVGGT | 0.627 | 0.312 | **66.5** | 0.022 | 0.154 | 97.8 | 0.034 | 0.267 | 99.2 |
| MVDUSt3R+ | 0.620 | 0.190 | 93.5 | 0.124 | 0.287 | 172.1 | 0.067 | 0.386 | 188.6 |
| CUT3R | 0.563 | 0.158 | 89.6 | 0.040 | 0.381 | 341.0 | 0.059 | 0.440 | 231.0 |
| Fast3R | 0.400 | 0.063 | 75.5 | 0.126 | 0.288 | 177.3 | 0.082 | 0.508 | 267.1 |

Bold marks the best value in each column. AbsRel is capped at 2.0. DA3-Base and DA3-Small are reported in the model-scaling study of the paper.

## Release plan

- [x] Project page
- [x] Rendering pipeline: Blender 4.5.3 scripts, degradation modules and severity schedules
- [x] Camera trajectories of the 30 scenes and the paper's per-dataset parameters
- [ ] Evaluation toolkit: data loaders, metrics (AUC@5, AbsRel, Overall, RmCE, RDS) and wrappers for the evaluated models
- [ ] Frozen results for every model and a script that recomputes the leaderboard
- [ ] Rendered views, released as far as the source-dataset terms allow (see below)

## Source datasets

Degrade3D is derived from [ScanNet++](https://scannetpp.mlsg.cit.tum.de/scannetpp/), [Replica](https://github.com/facebookresearch/Replica-Dataset) and [HM3D](https://aihabitat.org/datasets/hm3d/). Their scenes remain under their original terms, which restrict use to non-commercial research and limit redistribution. Please obtain each dataset from its official source and cite it alongside Degrade3D.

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

The license does not cover the source datasets. ScanNet++, Replica and HM3D, and any images rendered from their scenes, remain under their original terms (see [Source datasets](#source-datasets)).
