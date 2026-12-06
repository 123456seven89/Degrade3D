"""Sensor noise: Poisson-Gaussian noise on the final 8-bit image.

The 8-bit value y in [0, 1] is treated as a signal of ``lambda`` photo-
electrons at full scale:

    out = (Poisson(lambda * y) + N(0, sigma_read) + N_row(0, sigma_row)) / lambda

``N_row`` is one sample per image row (row banding). Smaller ``lambda`` means
fewer photons and therefore stronger, signal-dependent noise. The predicted
standard deviation at mid-grey (y = 0.5) is written to the level's meta.json:

    sigma(0.5) = sqrt(0.5 / lambda + (sigma_read / lambda)^2 + (sigma_row / lambda)^2)

Randomness: one generator per frame, seeded from (seed, frame id, level),
so every frame is reproducible on its own.
"""
from __future__ import annotations

import math
import zlib

import numpy as np

NAME = "noise"
SOURCE = "png"  # the clean 8-bit sRGB image

DEFAULTS = {"seed": 1234}
LEVEL_KEYS = ("lambda", "sigma_read", "sigma_row")


def noise(rgb_u8: np.ndarray, *, lam: float, sigma_read: float, sigma_row: float, rng) -> np.ndarray:
    if lam <= 0:
        raise ValueError(f"lambda must be > 0, got {lam}")
    y = rgb_u8.astype(np.float32) / 255.0
    shot = rng.poisson(y * lam).astype(np.float32)
    read = rng.normal(0.0, sigma_read, size=y.shape).astype(np.float32) if sigma_read > 0 else 0.0
    if sigma_row > 0:
        row_band = rng.normal(0.0, sigma_row, size=(y.shape[0], 1, 1)).astype(np.float32)
    else:
        row_band = 0.0
    y_out = np.clip((shot + read + row_band) / lam, 0.0, 1.0)
    return (y_out * 255.0 + 0.5).astype(np.uint8)


def frame_number(frame_id) -> int:
    """Numeric frame ids ("0007") map to their value; other ids to a CRC32."""
    try:
        return int(str(frame_id).lstrip("0") or "0")
    except ValueError:
        return zlib.crc32(str(frame_id).encode("utf-8")) % (2**31)


def predicted_sigma_at_half(params: dict) -> float:
    lam = float(params["lambda"])
    return math.sqrt(0.5 / lam + (params["sigma_read"] / lam) ** 2 + (params["sigma_row"] / lam) ** 2)


def level_rng(params: dict, level: int):
    return None  # per-frame generators, see apply()


def apply(image: np.ndarray, params: dict, *, level: int, frame_id: str, rng) -> np.ndarray:
    sub_seed = (int(params["seed"]) * 7919 + frame_number(frame_id) * 1009 + int(level) * 31) % (2**32)
    return noise(
        image.astype(np.uint8),
        lam=float(params["lambda"]),
        sigma_read=float(params["sigma_read"]),
        sigma_row=float(params["sigma_row"]),
        rng=np.random.default_rng(sub_seed),
    )


def extra_meta(params: dict) -> dict:
    return {"predicted_sigma_total_at_y0p5": predicted_sigma_at_half(params)}
