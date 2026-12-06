"""Print the resolved severity table of a config.

    python scripts/show_config.py paper/replica --scene room_0
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from degrade3d import config  # noqa: E402

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("config", help="config name (e.g. paper/hm3d) or path")
    p.add_argument("--scene", default=None, help="apply this scene's overrides")
    a = p.parse_args()
    print(config.describe(config.load_config(a.config), a.scene))
