"""Degrade3D: physically based degradations for multi-view 3D benchmarks.

This package holds the parts of the generator that do not need Blender:
severity configs, image I/O and the four image-side degradations
(low light, over-exposure, sensor noise, JPEG). The four scene-side
degradations (fog, defocus, far-focus defocus, motion blur) are path-traced
in Blender; their code lives in ``blender/d3d_bpy``.
"""

__version__ = "1.0.0"

#: Degradations rendered inside the 3D scene with Blender Cycles.
SCENE_DEGRADATIONS = ("fog", "defocus", "defocus_far", "motion_blur")

#: Degradations applied to the clean renders (no Blender needed).
IMAGE_DEGRADATIONS = ("low_light", "over_exposure", "noise", "jpeg")

#: All eight degradations of the paper, in the paper's order.
ALL_DEGRADATIONS = SCENE_DEGRADATIONS + IMAGE_DEGRADATIONS

#: Blender build the paper's evaluation sets were rendered with.
REFERENCE_BLENDER = {"version": "4.5.3 LTS", "hash": "67807e1800cc"}
