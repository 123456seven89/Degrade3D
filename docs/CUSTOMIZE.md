# Custom severities and new degradation types

Everything about severity lives in JSON config files; the code reads them and never hard-codes a level. This page shows how to change severities, add levels and write new degradation types. [PARAMETERS.md](PARAMETERS.md) documents every parameter.

- [1. Configs in one minute](#1-configs-in-one-minute)
- [2. Which parameter controls each degradation](#2-which-parameter-controls-each-degradation)
- [3. Recipes](#3-recipes)
- [4. Adding a new degradation type](#4-adding-a-new-degradation-type)
- [5. Calibrating a new schedule](#5-calibrating-a-new-schedule)

## 1. Configs in one minute

```json
{
  "name": "my_schedule",
  "extends": "paper/common",
  "degradations": {
    "fog": {
      "params": {"color": [0.9, 0.9, 1.0]},
      "levels": {"1": {"ramp_bright": 0.5}, "6": {"ramp_bright": 4.0}}
    }
  },
  "scene_overrides": [
    {"scenes": ["room_0"], "degradations": {"fog": {"levels": {"1": {"ramp_bright": 0.3}}}}}
  ]
}
```

| Key | Meaning |
|---|---|
| `extends` | start from another config (a name under `configs/` or a path), then apply this file's changes on top |
| `degradations.<type>.params` | values shared by every level of that type |
| `degradations.<type>.levels."<k>"` | values of level *k*. Levels are integers; any number of them is allowed, and each becomes a `severity_<k>` folder |
| `scene_overrides` | per-scene exceptions, applied when the scene name (from the trajectory or `--scene-name`) is listed |

The parameters of one (type, level, scene) are merged in this order, later winning: the module's built-in defaults, `params`, `levels."<k>"`, then matching `scene_overrides`. Merging is key by key, so a file only needs to list what changes.

Check what a config resolves to before rendering:

```bash
python scripts/show_config.py configs/my_schedule.json
python scripts/show_config.py paper/replica --scene room_0
```

Then pass it to any script with `--config configs/my_schedule.json` (or `--config my_schedule` if the file is under `configs/`). Every output level folder gets a `meta.json` with the exact merged parameters, so results stay traceable.

## 2. Which parameter controls each degradation

The **level key** is what the paper varies between levels. "Stronger" says which direction makes the degradation worse.

| Type | Stage | Level key(s) | Stronger | Paper range (levels 1 → 5, ScanNet++/HM3D) | Other knobs (in `params`) |
|---|---|---|---|---|---|
| `fog` | scene | `ramp_bright`: peak extinction density of the fog volume | ↑ | 1.0 → 3.2 | `ramp_dark`, `noise_scale`/`noise_detail` (patchiness), `color`, `anisotropy`, box `padding_*` |
| `defocus` | scene | `fstop`: aperture f-number | ↓ | f/0.28 → f/0.04 | focus rule: `focus_percentile` (5), `central_frac` (0.8), `min_focus_m`/`max_focus_m` (0.6–1.8 m); `aperture_blades` |
| `defocus_far` | scene | `fstop` | ↓ | f/0.11 → f/0.014 | as `defocus`, but percentile 95, central 0.6, focus clamped to 5.5–11 m |
| `motion_blur` | scene | `translation_m`, `rotation_deg`: camera motion during the exposure | ↑ | 0.045 m, 1.6° → 0.15 m, 7.0° | `interpolation` (`BEZIER` paper, `LINEAR` exact), `shutter_frames`, `t_axis_weights`, `r_axis_weights`, `seed`, `quaternion_fix` |
| `low_light` | radiance | `ev`: stops of under-exposure; with `sigma_read`, `sigma_row` (e⁻), `digital_gain` | ↑ (all four) | EV 5.8 → 9.35, gain 1.6 → 3.6 | `full_well` (4000 e⁻), `adc_bits` (12), `color_bias_dc`, `clamp_highlights`, `seed` |
| `over_exposure` | radiance | `ev`: stops of over-exposure; with `spill_*`, `glare_*` (px), `desat_strength` | ↑ (all) | EV 1.35 → 2.75 | `glare_scales`, `desat_knee` |
| `noise` | 8-bit image | `lambda`: photo-electrons at full scale; with `sigma_read`, `sigma_row` | `lambda` ↓ | λ 20 → 1.75 | `seed` |
| `jpeg` | 8-bit image | `quality` (1–95); `pre_encode_scale` (downscale before encoding) | both ↓ | q8 → q2, scale 1.0 → 0.5 | `subsampling` |

Notes that matter when you pick values:

- **Fog** density is per metre of scene, so the same `ramp_bright` is denser in a large room than it looks in a small one. Fog is the slowest type to render.
- **Defocus** blur grows with aperture diameter = focal length / f-number. The paper's f-numbers are far below real lenses to get strong blur from a wide 60° camera; Cycles' thin-lens model accepts them. For realistic optics use f/1.4 and above and move the focus plane instead (`min_focus_m`/`max_focus_m`).
- **Motion blur** with `BEZIER` (paper) sweeps about 1.5× the nominal motion, because the camera moves fastest at mid-exposure. Use `LINEAR` if you want `translation_m`/`rotation_deg` to be the actual motion.
- **Low light**: `ev` alone just darkens; the noise terms decide how grainy the result is. Keep the four values moving together so the level stays a plausible camera setting (`iso` in the configs is informational only).
- **Noise**: the predicted standard deviation at mid-grey, `sqrt(0.5/λ + (σ_read/λ)² + (σ_row/λ)²)`, is written to each level's `meta.json`; the paper's levels give 0.18, 0.28, 0.39, 0.51, 0.61 (in units of full scale).
- **JPEG**: at very low quality (about 2–3) the JPEG quantisation tables saturate and the output stops getting worse, which is why the top levels also downscale before encoding.

## 3. Recipes

**Make one type milder or stronger.** Copy the paper schedule and change only that type:

```json
{
  "name": "lighter_fog",
  "extends": "paper/hm3d",
  "degradations": {
    "fog": {"levels": {"1": {"ramp_bright": 0.3}, "2": {"ramp_bright": 0.6}, "3": {"ramp_bright": 1.0},
                       "4": {"ramp_bright": 1.5}, "5": {"ramp_bright": 2.0}}}
  }
}
```

**Add levels beyond 5.** Add keys `"6"`, `"7"`, …; render them with `--levels 6-7`. See `configs/examples/seven_levels.json`.

**Use fewer levels.** Write a config without `extends` that lists only the levels you want, or render a subset with `--levels 1,3,5`.

**Change a shared setting for every level.** Put it in `params`, e.g. physically exact motion blur:

```json
{"name": "exact_motion", "extends": "paper/common",
 "degradations": {"motion_blur": {"params": {"interpolation": "LINEAR"}}}}
```

**Get different random draws.** Change `seed` in `params` of `motion_blur`, `low_light` or `noise`. The defaults reproduce the paper.

**Reproduce the paper's motion-blur images exactly** (including the 35 affected by the keyframe bug, see [GENERATION.md](GENERATION.md#reproducing-the-papers-data)):

```json
{"name": "paper_motion_as_published", "extends": "paper/hm3d",
 "degradations": {"motion_blur": {"params": {"quaternion_fix": false}}}}
```

**A whole new schedule.** `configs/examples/mild.json` is a complete five-level schedule (not used in the paper) whose level 5 is roughly the paper's level 1. Use it as a template.

**Per-scene exceptions.** Add a `scene_overrides` entry, as `paper/replica.json` does for three Replica scenes.

## 4. Adding a new degradation type

First decide where in image formation the degradation happens; that decides the stage and how you implement it:

| It happens… | Examples | Stage | You write |
|---|---|---|---|
| in the 3D scene, or depends on geometry or depth | haze, smoke, rain, dust, rolling shutter, lens focus | **scene** (Blender) | a module that changes the scene, renders, and undoes the change |
| in the sensor, on light before it is digitised | vignetting, chromatic aberration, colour cast, hot pixels | **image, `SOURCE = "exr"`** | a NumPy function on linear radiance |
| after the image is stored | compression, resizing, packet loss, colour quantisation | **image, `SOURCE = "png"`** | a NumPy function on the 8-bit image |

Both kinds are plugins: one Python file, passed with `--plugin` (or `--scene-plugin` / `--image-plugin` to `generate.py`), plus a config entry that defines its levels. Nothing in the repository has to change. Two working examples are in `examples/plugins/`, with levels in `configs/examples/plugins_demo.json`.

### 4.1 Image-side plugin

```python
# examples/plugins/vignetting.py (abridged)
import math
import numpy as np
from degrade3d.image_io import linear_to_srgb_u8

NAME = "vignetting"                 # config key and output folder
SOURCE = "exr"                      # "exr": linear radiance; "png": 8-bit sRGB uint8
DEFAULTS = {"falloff_power": 4.0, "hfov_deg": 60.0}
LEVEL_KEYS = ("strength",)          # each level must define these

def level_rng(params, level):       # a generator shared by all frames of a level, or None
    return None

def apply(image, params, *, level, frame_id, rng):
    h, w, _ = image.shape
    f = (w / 2) / math.tan(math.radians(params["hfov_deg"] / 2))
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    cos_t = f / np.sqrt(f**2 + (x - (w - 1) / 2) ** 2 + (y - (h - 1) / 2) ** 2)
    gain = 1 - params["strength"] * (1 - cos_t ** params["falloff_power"])
    return linear_to_srgb_u8(np.clip(image * gain[..., None], 0, 1))   # must return uint8 (H, W, 3)
```

```bash
python scripts/apply_image_degradations.py --clean outputs/my_room/clean --out outputs/my_room/corruption \
    --config examples/plugins_demo --types vignetting --plugin examples/plugins/vignetting.py
```

Rules: `apply` receives a float32 (H, W, 3) array (linear radiance, may exceed 1) for `SOURCE = "exr"` or a uint8 array for `"png"`, and returns uint8 (H, W, 3). For randomness, either return a generator from `level_rng` (it is then consumed frame by frame in trajectory order), or seed your own per frame from `frame_id` and `level` so frames are reproducible independently, as `noise` does. An optional `extra_meta(params)` adds fields to `meta.json`.

### 4.2 Scene-side plugin (Blender)

```python
# examples/plugins/haze.py (abridged)
import bpy
from d3d_bpy import env

NAME = "haze"
DEFAULTS = {"color": [0.8, 0.85, 0.95], "absorption": 0.3, "padding": 0.5}
LEVEL_KEYS = ("density",)

def prepare(ctx):                      # once per type; return any state you need
    return {}

def begin_level(ctx, state, params, level):
    ...                                # build a box around ctx.mesh with a Principled Volume of params["density"]

def render_frame(ctx, state, params, level, frame, out_path):
    ctx.set_camera(frame)              # the clean pose of this view
    env.render_still(out_path)         # render one PNG
    return {}                          # extra per-frame fields for meta.json

def finish(ctx, state):
    ...                                # remove everything you added
```

```bash
blender -b -P blender/render_degradations.py -- --adapter hm3d --scene-path <glb> \
    --clean outputs/x/clean --out outputs/x/corruption \
    --config examples/plugins_demo --types haze --plugin examples/plugins/haze.py
```

`ctx` gives you `ctx.mesh` (the scene, one object named `mesh`), `ctx.camera`, `ctx.frames` (poses plus clean `depth_path`), `ctx.clean_dir` and `ctx.set_camera(frame)`. The render settings (samples, denoiser, world, colour management) are already applied and must stay as they are, so that the clean and degraded images differ only by your degradation. Two patterns from the built-in modules:

- Per-frame settings derived from the clean depth: see `defocus.py`, which computes each view's focus distance from `clean/depth`.
- Changing the camera during the exposure: see `motion_blur.py`, which keys the camera at frames 1 and 3 and renders frame 2 with Cycles motion blur.

`finish` must undo every change: the four built-in types and your plugins share one Blender session, one type after another.

### 4.3 Making a plugin built-in

Move the file into `degrade3d/image_degradations/` (image side) or `blender/d3d_bpy/degradations/` (scene side), import it in that package's `__init__.py` and add it to the `register` loop, and give it levels in the configs you use.

## 5. Calibrating a new schedule

A practical workflow:

1. Render one or two views of a few scenes at candidate values (`--frames 2 --samples 128` is enough to judge), and look at them side by side with the clean view.
2. Make sure neighbouring levels are visibly different; for image-side types also compare a simple statistic (e.g. structural similarity, SSIM, to the clean image) across levels.
3. Run one or two reconstruction models on the candidates and check that their error grows with the level.
4. Freeze the values in a config, render everything, and keep the config with the data: every `meta.json` records the parameters, the config name and the Blender version.
