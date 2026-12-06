# Parameter reference

For each degradation: what it simulates, every parameter with its default, and the values used in the paper. Defaults live in each module's `DEFAULTS`; the paper's levels live in `configs/paper/`. How to change them: [CUSTOMIZE.md](CUSTOMIZE.md).

Shared settings of every render (clean and degraded), in `blender/d3d_bpy/env.py`:

| Setting | Value |
|---|---|
| Renderer | Blender 4.5.3 LTS, Cycles, 512 samples, adaptive sampling (noise threshold 0.01), OpenImageDenoise |
| Volumes | step rate 0.1, at most 1024 steps, 2 volume bounces |
| Camera | pinhole, 1024 × 768, 60° horizontal field of view (f = 886.81 px), principal point at the image centre |
| Colour | Standard view transform: 8-bit sRGB PNG; linear radiance saved as 32-bit EXR |
| World | uniform white, strength 0.5 (only seen through holes in the mesh) |
| Scene shading | scan colours rendered as emitters (unlit); light sources boosted to HDR (ScanNet++: per vertex, HM3D: per texel, gain 30) or explicit lights (Replica) |

## Scene-side (Blender)

### `fog`

A box around the scene mesh is filled with a Principled Volume. Its density is a 3-D Perlin noise field mapped through a colour ramp: `density = ramp_dark + (ramp_bright − ramp_dark) · noise(x)`. Light from emitters, lamps and the world scatters in the volume, so fog glows near light sources and hides distant surfaces more than near ones.

| Parameter | Default | Meaning |
|---|---|---|
| `ramp_bright` | — (level key) | density where the noise is 1 (per metre); higher = denser |
| `ramp_dark` | 0.0 | density where the noise is 0 |
| `noise_scale`, `noise_detail`, `noise_roughness`, `noise_distortion` | 2.0, 8.0, 0.5, 0.0 | Blender Noise Texture settings (size and patchiness of the fog) |
| `color` | [0.95, 0.95, 0.95] | scattering colour |
| `anisotropy` | 0.0 | Henyey–Greenstein phase anisotropy (0 = isotropic) |
| `padding_xy`, `padding_z_top`, `padding_z_bottom` | 0.5, 0.3, 0.2 m | box margin around the mesh |

### `defocus` and `defocus_far`

Cycles thin-lens depth of field. The focus distance of each view comes from its clean depth map: a percentile of the depths inside a central crop, clamped to a range. `defocus` focuses near (5th percentile, so the background blurs); `defocus_far` focuses far (95th percentile, so the foreground blurs).

| Parameter | `defocus` | `defocus_far` | Meaning |
|---|---|---|---|
| `fstop` | level key | level key | aperture f-number; smaller = more blur |
| `focus_percentile` | 5 | 95 | depth percentile used as focus distance |
| `central_frac` | 0.80 | 0.60 | side of the central crop, as a fraction of the image |
| `min_focus_m`, `max_focus_m` | 0.6, 1.8 | 5.5, 11.0 | clamp of the focus distance (m) |
| `fallback_focus_m` | 1.5 | 6.0 | used when the depth file is missing |
| `aperture_blades`, `aperture_ratio` | 6, 1.0 | 6, 1.0 | bokeh shape |
| `depth_min_m`, `depth_max_m` | 0.05, 100 | 0.05, 100 | depths outside are ignored |

The focus distance chosen for every view is written to the level's `meta.json` (`focus_distance_m`).

### `motion_blur`

The camera moves during the exposure and Cycles integrates over the shutter. The clean pose is the pose at mid-exposure. Per view and level, a random camera-local translation and rotation are drawn with NumPy's `default_rng(frame_number · 1009 + level · 7 + seed)`; the translation has length `translation_m` and the rotation angle is `rotation_deg`. Keyframes at scene frames 1 and 3 hold the pose moved by −2× and +2× this motion, and frame 2 is rendered with a shutter of 0.5 frame.

| Parameter | Default | Meaning |
|---|---|---|
| `translation_m`, `rotation_deg` | — (level keys) | nominal camera motion during the exposure |
| `interpolation` | `BEZIER` | `BEZIER` (paper): ease in/out, the camera sweeps about 1.5× the nominal motion; `LINEAR`: exactly the nominal motion |
| `shutter_frames` | 0.5 | shutter length in frames |
| `shutter_position` | `CENTER` | shutter centred on the rendered frame |
| `rolling_shutter` | `NONE` | Cycles rolling shutter (`TOP` for line-by-line readout) |
| `t_axis_weights` | [1.0, 0.6, 1.0] | x (right), y (up), z (back) weights of the random translation direction |
| `r_axis_weights` | [1.0, 1.0, 0.3] | weights of the random rotation axis (pitch, yaw, little roll) |
| `seed` | 0 | added to the per-view seed; 0 reproduces the paper's directions |
| `quaternion_fix` | true | keep both keyframe quaternions in the hemisphere of the mid-exposure rotation |

`quaternion_fix`: Blender may store a keyframe rotation as −q, which is the same orientation as q. Interpolating the quaternion components between q and −q then sweeps the camera through a large unintended rotation. The paper's data was rendered without the fix, and 35 of its 1,500 motion-blur images (frame × level) are affected; all configs in this repository enable it. Set it to `false` to reproduce the paper's images exactly.

## Image-side (Python)

### `low_light`

Under-exposure followed by a raw-sensor noise model (after ELD, Wei et al., CVPR 2020), applied to the clean linear radiance `x`:

```text
photons = Poisson(x · 2^−ev · full_well)
        + N(0, sigma_read)            per pixel
        + color_bias_dc               per channel
        + N(0, sigma_row)             one value per image row (banding)
signal  = photons · digital_gain, quantised to adc_bits over [0, full_well · digital_gain]
output  = sRGB(clip(signal / full_well, 0, 1)), 8 bit
```

| Parameter | Default | Meaning |
|---|---|---|
| `ev` | level key | stops of under-exposure (2^−ev less light) |
| `sigma_read`, `sigma_row` | level keys | read noise and row banding, in photo-electrons |
| `digital_gain` | level key | ISO gain after the noise |
| `iso` | — | informational only (equivalent ISO) |
| `full_well` | 4000 | photo-electrons at radiance 1.0 |
| `adc_bits` | 12 | ADC resolution |
| `color_bias_dc` | [0.5, −1.0, 0.8] | per-channel DC offset (e⁻) |
| `clamp_highlights` | true | clip radiance to ≤ 1 first, so HDR lamps darken with the rest of the frame |
| `seed` | 42 | one generator per level, `default_rng(seed + 1000 · level)`, used frame by frame in trajectory order |

### `over_exposure`

Applied to the clean linear radiance `x` (values above 1 are kept):

```text
g     = x · 2^ev                                  exposure gain
o     = max(g − 1, 0)                             overflow above white
spill = GaussianBlur_c(o, spill_sigma)            per channel: charge spilling into neighbours
glare = Σ_i w_i · GaussianBlur(luma(o), s_i · glare_sigma)   lens veiling glare, achromatic
y     = g + spill_strength · spill + glare_strength · glare
y     = lerp(y, luma(y), desat_strength · clip((max_c y − 1) / desat_knee, 0, 1))
output = sRGB(clip(y, 0, 1)), 8 bit
```

| Parameter | Default | Meaning |
|---|---|---|
| `ev` | level key | stops of over-exposure |
| `spill_sigma`, `spill_strength` | level keys | blur radius (px) and amount of sensor spill |
| `glare_sigma`, `glare_strength` | level keys | base radius (px) and amount of glare |
| `desat_strength` | level key | how much saturated highlights lose their colour |
| `glare_scales` | [[1, 0.55], [2.5, 0.30], [6, 0.15]] | (scale s_i, weight w_i) of the three glare kernels |
| `desat_knee` | 0.65 | overflow above white (linear) at which desaturation reaches `desat_strength` |

### `noise`

Poisson–Gaussian noise on the clean 8-bit image `y ∈ [0, 1]`:
`out = (Poisson(λ·y) + N(0, sigma_read) + N_row(0, sigma_row)) / λ`, rounded to 8 bit.

| Parameter | Default | Meaning |
|---|---|---|
| `lambda` | level key | photo-electrons at full scale; smaller = noisier |
| `sigma_read`, `sigma_row` | level keys | read noise and row banding (e⁻) |
| `seed` | 1234 | per view: `default_rng((seed·7919 + frame_number·1009 + level·31) mod 2³²)` |

### `jpeg`

Optional Lanczos downscale by `pre_encode_scale`, JPEG encode/decode with Pillow, bicubic upscale back.

| Parameter | Default | Meaning |
|---|---|---|
| `quality` | level key | JPEG quality (1–95); smaller = stronger artefacts |
| `pre_encode_scale` | 1.0 | downscale factor before encoding (≤ 1) |
| `subsampling` | `4:2:0` | chroma subsampling |

## Paper values

### ScanNet++ and HM3D (`configs/paper/common.json`)

| Type | Parameter | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| fog | `ramp_bright` | 1.0 | 1.5 | 2.0 | 2.5 | 3.2 |
| defocus | `fstop` (focus 0.6–1.8 m) | 0.28 | 0.14 | 0.10 | 0.07 | 0.04 |
| defocus_far | `fstop` (focus 5.5–11 m) | 0.11 | 0.07 | 0.05 | 0.03 | 0.014 |
| motion_blur | `translation_m` / `rotation_deg` (BEZIER) | 0.045 / 1.6 | 0.065 / 2.6 | 0.080 / 3.5 | 0.120 / 5.6 | 0.150 / 7.0 |
| low_light | `ev` | 5.80 | 6.80 | 7.70 | 8.60 | 9.35 |
| | `sigma_read` / `sigma_row` | 3.0 / 0.50 | 3.8 / 0.75 | 4.6 / 1.00 | 5.4 / 1.25 | 6.2 / 1.50 |
| | `digital_gain` (ISO) | 1.6 (12800) | 2.1 (22000) | 2.6 (36000) | 3.1 (51200) | 3.6 (64000) |
| over_exposure | `ev` | 1.35 | 1.70 | 2.05 | 2.40 | 2.75 |
| | `spill_sigma` / `spill_strength` | 2.5 / 0.25 | 3.2 / 0.35 | 4.0 / 0.47 | 5.0 / 0.60 | 6.0 / 0.72 |
| | `glare_sigma` / `glare_strength` | 9 / 0.55 | 13 / 0.78 | 18 / 1.03 | 25 / 1.32 | 34 / 1.65 |
| | `desat_strength` | 0.45 | 0.58 | 0.70 | 0.82 | 0.92 |
| noise | `lambda` | 20 | 8.3 | 5.2 | 2.45 | 1.75 |
| | `sigma_read` / `sigma_row` | 1.6 / 0.80 | 1.0 / 0.50 | 1.1 / 0.55 | 0.52 / 0.26 | 0.46 / 0.23 |
| | σ at mid-grey (full scale) | 0.18 | 0.28 | 0.39 | 0.51 | 0.61 |
| jpeg | `quality` / `pre_encode_scale` | 8 / 1.0 | 5 / 1.0 | 4 / 0.9 | 3 / 0.7 | 2 / 0.5 |

### Replica (`configs/paper/replica.json`)

As above, except for three types in seven of the ten scenes:

| Type | Parameter | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| defocus | `fstop` | 0.75 | 0.50 | 0.28 | 0.14 | 0.07 |
| defocus_far | `fstop` | 0.28 | 0.14 | 0.07 | 0.03 | 0.014 |
| noise | `lambda` | 55 | 24 | 11 | 7 | 3.5 |
| | `sigma_read` / `sigma_row` | 2.0 / 1.0 | 1.0 / 0.5 | 0.5 / 0.3 | 0.3 / 0.2 | 0.2 / 0.15 |

`frl_apartment_0`, `frl_apartment_1` and `room_0` use the ScanNet++/HM3D values for these three types too. Every level's `meta.json` in the released evaluation data records the values it was generated with.
