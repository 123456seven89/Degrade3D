"""Image I/O and sRGB transfer functions shared by the image-side degradations."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image


# ---------------------------------------------------------------------------
# sRGB <-> linear (IEC 61966-2-1)
# ---------------------------------------------------------------------------
def srgb_to_linear(x: np.ndarray) -> np.ndarray:
    x = np.clip(x.astype(np.float32), 0.0, 1.0)
    a = 0.055
    return np.where(x <= 0.04045, x / 12.92, ((x + a) / (1.0 + a)) ** 2.4)


def linear_to_srgb(x: np.ndarray) -> np.ndarray:
    x = np.clip(x.astype(np.float32), 0.0, 1.0)
    a = 0.055
    return np.where(x <= 0.0031308, 12.92 * x, (1.0 + a) * (x ** (1.0 / 2.4)) - a)


def linear_to_srgb_u8(x: np.ndarray) -> np.ndarray:
    return np.round(linear_to_srgb(x) * 255.0).clip(0, 255).astype(np.uint8)


# ---------------------------------------------------------------------------
# 8-bit images
# ---------------------------------------------------------------------------
def read_rgb8(path: str | Path) -> np.ndarray:
    """Read an 8-bit image as (H, W, 3) uint8 RGB."""
    with Image.open(path) as im:
        arr = np.asarray(im)
    if arr.ndim == 2:
        arr = np.stack([arr] * 3, axis=-1)
    if arr.shape[-1] == 4:
        arr = arr[..., :3]
    if arr.dtype != np.uint8:
        arr = np.clip(arr, 0, 255).astype(np.uint8)
    return np.ascontiguousarray(arr)


def write_png(path: str | Path, rgb_u8: np.ndarray) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.ascontiguousarray(rgb_u8), "RGB").save(path)


# ---------------------------------------------------------------------------
# OpenEXR (linear radiance and depth written by the clean render)
# ---------------------------------------------------------------------------
def _read_exr_openexr(path: Path) -> np.ndarray:
    import OpenEXR  # OpenEXR >= 3.3 Python bindings

    with OpenEXR.File(str(path)) as f:  # read everything before the file closes
        channels = {name: np.array(ch.pixels, copy=True) for name, ch in f.channels().items()}
    if "RGB" in channels:
        return channels["RGB"]
    if "RGBA" in channels:
        return channels["RGBA"][..., :3]
    names = list(channels)
    if all(c in channels for c in ("R", "G", "B")):
        return np.stack([channels[c] for c in ("R", "G", "B")], axis=-1)
    if len(names) == 1:
        return channels[names[0]]
    raise ValueError(f"unexpected EXR channels in {path}: {names}")


def read_exr(path: str | Path) -> np.ndarray:
    """Read an EXR file as float32: (H, W, 3) for colour, (H, W) for depth.

    Uses the OpenEXR Python bindings. (FreeImage, used by imageio's EXR-FI
    plugin, reads Blender's single-channel depth files as all zeros.)"""
    path = Path(path)
    try:
        arr = np.asarray(_read_exr_openexr(path))
    except ImportError as exc:
        raise RuntimeError("reading EXR needs the OpenEXR Python bindings: pip install OpenEXR") from exc
    if arr.ndim == 3 and arr.shape[-1] == 1:
        arr = arr[..., 0]
    if arr.ndim == 3 and arr.shape[-1] > 3:
        arr = arr[..., :3]
    return arr.astype(np.float32)


def read_linear_rgb(path: str | Path) -> np.ndarray:
    """Linear RGB in float32. EXR is returned as stored (may exceed 1);
    8-bit images are decoded with the sRGB transfer function."""
    path = Path(path)
    if path.suffix.lower() == ".exr":
        arr = read_exr(path)
        if arr.ndim == 2:
            arr = np.stack([arr] * 3, axis=-1)
        return arr
    return srgb_to_linear(read_rgb8(path).astype(np.float32) / 255.0)
