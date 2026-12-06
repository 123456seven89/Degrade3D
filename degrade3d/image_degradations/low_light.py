"""Low light: under-exposure followed by a raw-sensor noise model.

Acts on the linear radiance of the clean render (``clean/rgb_exr``), before
any 8-bit quantization. Per pixel and channel:

1. exposure      photons = radiance * 2^-ev * full_well
2. shot noise    Poisson(photons)
3. read noise    + N(0, sigma_read) per pixel, + a fixed per-channel DC bias
4. row banding   + N(0, sigma_row), one sample per image row
5. ISO gain      * digital_gain (amplifies signal and noise together)
6. ADC           quantize to ``adc_bits`` over the range [0, full_well * gain]
7. display       back to radiance units, clip to [0, 1], sRGB encode, 8 bit

The noise model follows ELD (Wei et al., CVPR 2020). ``ev`` is the main
severity axis; the noise terms and gain grow with it.

Randomness: one generator per level, ``default_rng(seed + 1000 * level)``,
consumed frame by frame in trajectory order. Generating a subset of frames,
or reordering them, therefore changes the noise of later frames.
"""
from __future__ import annotations

import numpy as np

from ..image_io import linear_to_srgb

NAME = "low_light"
SOURCE = "exr"  # linear radiance from clean/rgb_exr

DEFAULTS = {
    # Photo-electrons collected at radiance 1.0 (about a 1"-class / APS-C pixel).
    "full_well": 4000.0,
    "adc_bits": 12,
    # Small channel-asymmetric DC offset of the read noise (green/cyan tint
    # of dark CMOS frames), in photo-electrons.
    "color_bias_dc": [0.5, -1.0, 0.8],
    # Clip the input radiance to <= 1 first, so emissive lamps and windows
    # darken like the rest of the frame instead of staying blown out.
    "clamp_highlights": True,
    "seed": 42,
}
LEVEL_KEYS = ("ev", "sigma_read", "sigma_row", "digital_gain")


def low_light(
    linear_rgb: np.ndarray,
    *,
    ev: float,
    sigma_read: float,
    sigma_row: float,
    digital_gain: float,
    full_well: float,
    adc_bits: int,
    color_bias_dc,
    rng: np.random.Generator,
) -> np.ndarray:
    """Return the degraded image in linear units, clipped to [0, 1]."""
    h, w, _ = linear_rgb.shape
    d = 2.0 ** (-ev)

    photons = linear_rgb * d * full_well
    photons = np.maximum(photons, 0.0)
    photons_noisy = rng.poisson(photons).astype(np.float32)

    photons_noisy += rng.normal(0.0, sigma_read, size=(h, w, 3)).astype(np.float32)
    photons_noisy += np.asarray(color_bias_dc, dtype=np.float32)[None, None, :]

    row_noise = rng.normal(0.0, sigma_row, size=(h, 1, 1)).astype(np.float32)
    photons_noisy += row_noise

    signal = photons_noisy * digital_gain

    rail = full_well * digital_gain
    levels = (1 << int(adc_bits)) - 1
    signal_q = np.round(signal * levels / rail) * rail / levels
    linear_out = signal_q / full_well
    return np.clip(linear_out, 0.0, 1.0)


def level_rng(params: dict, level: int) -> np.random.Generator:
    return np.random.default_rng(int(params["seed"]) + int(level) * 1000)


def apply(image: np.ndarray, params: dict, *, level: int, frame_id: str, rng) -> np.ndarray:
    linear = image.astype(np.float32)
    if params.get("clamp_highlights", True):
        linear = np.clip(linear, 0.0, 1.0)
    out = low_light(
        linear,
        ev=float(params["ev"]),
        sigma_read=float(params["sigma_read"]),
        sigma_row=float(params["sigma_row"]),
        digital_gain=float(params["digital_gain"]),
        full_well=float(params["full_well"]),
        adc_bits=int(params["adc_bits"]),
        color_bias_dc=params["color_bias_dc"],
        rng=rng,
    )
    return np.round(linear_to_srgb(out) * 255.0).clip(0, 255).astype(np.uint8)
