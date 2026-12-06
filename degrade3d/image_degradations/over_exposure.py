"""Over-exposure: exposure gain, sensor spill, lens glare and highlight
desaturation, applied to linear radiance (``clean/rgb_exr``) before clipping.

1. gain         radiance * 2^ev; everything above 1.0 is "overflow"
2. spill        overflow blurred per channel with a small Gaussian
                (charge spilling into neighbouring pixels)
3. glare        luminance of the overflow blurred at three scales
                (veiling glare from the lens), added to every channel
4. desaturation pixels pushed past white lose chroma towards their luminance
5. display      clip to [0, 1], sRGB encode, 8 bit

``ev`` is the main severity axis. Deterministic (no randomness).
"""
from __future__ import annotations

import numpy as np
from scipy.ndimage import gaussian_filter

from ..image_io import linear_to_srgb_u8

NAME = "over_exposure"
SOURCE = "exr"  # keep the HDR values: the overflow drives spill and glare

LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

DEFAULTS = {
    # (scale relative to glare_sigma, weight) of the three glare kernels
    "glare_scales": [[1.0, 0.55], [2.5, 0.30], [6.0, 0.15]],
    # how far past white (in linear units) desaturation reaches full strength
    "desat_knee": 0.65,
}
LEVEL_KEYS = ("ev", "spill_sigma", "spill_strength", "glare_sigma", "glare_strength", "desat_strength")


def over_exposure(
    linear_rgb: np.ndarray,
    *,
    ev: float,
    spill_sigma: float,
    spill_strength: float,
    glare_sigma: float,
    glare_strength: float,
    desat_strength: float,
    glare_scales=DEFAULTS["glare_scales"],
    desat_knee: float = DEFAULTS["desat_knee"],
) -> np.ndarray:
    gained = np.asarray(linear_rgb, dtype=np.float32) * (2.0 ** float(ev))
    overflow = np.maximum(gained - 1.0, 0.0)

    local_spill = np.zeros_like(overflow)
    for c in range(overflow.shape[-1]):
        local_spill[..., c] = gaussian_filter(overflow[..., c], sigma=float(spill_sigma), mode="reflect")

    overflow_luma = (overflow * LUMA_WEIGHTS[None, None, :]).sum(axis=-1)
    glare = np.zeros_like(overflow_luma, dtype=np.float32)
    for scale, weight in glare_scales:
        glare += float(weight) * gaussian_filter(
            overflow_luma, sigma=float(glare_sigma) * float(scale), mode="reflect"
        )

    with_glare = gained + float(spill_strength) * local_spill + float(glare_strength) * glare[..., None]

    luma = (with_glare * LUMA_WEIGHTS[None, None, :]).sum(axis=-1, keepdims=True)
    max_ch = with_glare.max(axis=-1, keepdims=True)
    saturation = np.clip((max_ch - 1.0) / float(desat_knee), 0.0, 1.0) * float(desat_strength)
    out = with_glare * (1.0 - saturation) + np.broadcast_to(luma, with_glare.shape) * saturation
    return np.clip(out, 0.0, 1.0)


def level_rng(params: dict, level: int):
    return None


def apply(image: np.ndarray, params: dict, *, level: int, frame_id: str, rng) -> np.ndarray:
    out = over_exposure(
        image,
        ev=params["ev"],
        spill_sigma=params["spill_sigma"],
        spill_strength=params["spill_strength"],
        glare_sigma=params["glare_sigma"],
        glare_strength=params["glare_strength"],
        desat_strength=params["desat_strength"],
        glare_scales=params["glare_scales"],
        desat_knee=params["desat_knee"],
    )
    return linear_to_srgb_u8(out)
