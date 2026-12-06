"""Example image-side plugin: lens vignetting.

Darkens the image towards the corners in linear radiance (before the 8-bit
sRGB encode), following a cos^n falloff of the off-axis angle:

    gain(r) = 1 - strength * (1 - cos(theta)^falloff_power)

Use it with:

    python scripts/apply_image_degradations.py --clean <clean> --out <out> \
        --config examples/plugins_demo --types vignetting \
        --plugin examples/plugins/vignetting.py
"""
import math

import numpy as np

from degrade3d.image_io import linear_to_srgb_u8

NAME = "vignetting"            # output folder and config key
SOURCE = "exr"                 # "exr": linear radiance, "png": 8-bit sRGB
DEFAULTS = {"falloff_power": 4.0, "hfov_deg": 60.0}
LEVEL_KEYS = ("strength",)     # every level must set these


def level_rng(params, level):
    return None                # deterministic, no random numbers


def apply(image, params, *, level, frame_id, rng):
    h, w, _ = image.shape
    f = (w / 2.0) / math.tan(math.radians(params["hfov_deg"] / 2.0))   # focal length in pixels
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.hypot(x - (w - 1) / 2.0, y - (h - 1) / 2.0)
    cos_t = f / np.sqrt(f * f + r * r)
    gain = 1.0 - params["strength"] * (1.0 - cos_t ** params["falloff_power"])
    return linear_to_srgb_u8(np.clip(image * gain[..., None], 0.0, 1.0))
