"""JPEG: low-bitrate storage or transmission of the final 8-bit image.

The clean sRGB image is (optionally) downscaled with Lanczos, encoded as a
baseline JPEG with Pillow, decoded, and scaled back to full size with bicubic
interpolation. Lower ``quality`` and a smaller ``pre_encode_scale`` both mean a
lower bitrate. The downscale step lets the highest levels go below the
quality-2 floor, where JPEG quality alone stops getting worse.

Deterministic for a given Pillow/libjpeg build.
"""
from __future__ import annotations

from io import BytesIO

import numpy as np
from PIL import Image

NAME = "jpeg"
SOURCE = "png"

DEFAULTS = {"subsampling": "4:2:0", "pre_encode_scale": 1.0}
LEVEL_KEYS = ("quality",)


def jpeg(rgb_u8: np.ndarray, *, quality: int, pre_encode_scale: float, subsampling: str) -> np.ndarray:
    if not (0.0 < pre_encode_scale <= 1.0):
        raise ValueError(f"pre_encode_scale must be in (0, 1], got {pre_encode_scale}")
    h, w = rgb_u8.shape[:2]
    im = Image.fromarray(rgb_u8, "RGB")
    if pre_encode_scale < 0.999:
        sw = max(1, int(round(w * pre_encode_scale)))
        sh = max(1, int(round(h * pre_encode_scale)))
        im = im.resize((sw, sh), Image.Resampling.LANCZOS)
    buf = BytesIO()
    im.save(buf, format="JPEG", quality=int(quality), subsampling=subsampling, optimize=False)
    decoded = Image.open(BytesIO(buf.getvalue())).convert("RGB")
    if decoded.size != (w, h):
        decoded = decoded.resize((w, h), Image.Resampling.BICUBIC)
    return np.asarray(decoded, dtype=np.uint8)


def level_rng(params: dict, level: int):
    return None


def apply(image: np.ndarray, params: dict, *, level: int, frame_id: str, rng) -> np.ndarray:
    return jpeg(
        image,
        quality=int(params["quality"]),
        pre_encode_scale=float(params["pre_encode_scale"]),
        subsampling=params["subsampling"],
    )
