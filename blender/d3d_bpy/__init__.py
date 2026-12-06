"""Blender-side code of Degrade3D (runs inside Blender's bundled Python).

Importing this package puts the repository root on ``sys.path`` so the
Blender scripts share ``degrade3d.config`` with the image-side tools.
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
