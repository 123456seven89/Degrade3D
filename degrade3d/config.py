"""Severity configs.

A config is a JSON file that says, for every degradation, which severity
levels exist and what parameter values each level uses. The same file is read
by the Blender scripts (Blender's bundled Python) and by the image-side
scripts, so this module uses only the standard library.

Layout::

    {
      "name": "paper/hm3d",
      "extends": "paper/scannetpp",          # optional: start from another config
      "degradations": {
        "fog": {
          "params": {"noise_scale": 2.0},     # shared by every level
          "levels": {"1": {"ramp_bright": 1.0}, "2": {"ramp_bright": 1.5}}
        }
      },
      "scene_overrides": [                    # optional: per-scene exceptions
        {"scenes": ["room_0"],
         "degradations": {"defocus": {"levels": {"1": {"fstop": 0.28}}}}}
      ]
    }

The parameters of one (degradation, level, scene) are merged in this order,
later entries winning: module defaults, ``params``, ``levels[level]``, then the
matching ``scene_overrides`` entries in file order.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_ROOT = REPO_ROOT / "configs"


def resolve_config_path(name_or_path: str | Path) -> Path:
    """Accept a file path or a short name such as ``paper/hm3d``."""
    p = Path(name_or_path)
    if p.is_file():
        return p.resolve()
    candidate = CONFIG_ROOT / p
    if candidate.suffix != ".json":
        candidate = candidate.with_suffix(".json")
    if candidate.is_file():
        return candidate.resolve()
    raise FileNotFoundError(f"config not found: {name_or_path}")


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def load_config(name_or_path: str | Path) -> dict:
    """Load a config, following ``extends`` chains."""
    path = resolve_config_path(name_or_path)
    cfg = json.loads(path.read_text(encoding="utf-8"))
    parent = cfg.pop("extends", None)
    if parent:
        base = load_config(parent)
        # scene overrides are appended, not merged key by key
        overrides = base.get("scene_overrides", []) + cfg.pop("scene_overrides", [])
        cfg = _deep_merge(base, cfg)
        cfg["scene_overrides"] = overrides
    cfg.setdefault("degradations", {})
    cfg.setdefault("scene_overrides", [])
    cfg["_path"] = str(path)
    return cfg


def _scene_matches(entry: dict, scene: str | None) -> bool:
    return scene is not None and scene in entry.get("scenes", [])


def _block(cfg: dict, degradation: str, scene: str | None) -> dict:
    """Degradation block after applying matching scene overrides."""
    block = copy.deepcopy(cfg["degradations"].get(degradation, {}))
    for entry in cfg.get("scene_overrides", []):
        if _scene_matches(entry, scene) and degradation in entry.get("degradations", {}):
            block = _deep_merge(block, entry["degradations"][degradation])
    return block


def levels(cfg: dict, degradation: str, scene: str | None = None) -> list[int]:
    """Severity levels defined for a degradation, in ascending order."""
    block = _block(cfg, degradation, scene)
    return sorted(int(k) for k in block.get("levels", {}))


def level_params(
    cfg: dict,
    degradation: str,
    level: int,
    scene: str | None = None,
    defaults: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fully merged parameters of one degradation at one level."""
    block = _block(cfg, degradation, scene)
    table = block.get("levels", {})
    if str(level) not in table:
        raise KeyError(
            f"{degradation}: level {level} is not defined in {cfg.get('_path', 'config')}; "
            f"defined levels: {sorted(int(k) for k in table)}"
        )
    params: dict[str, Any] = dict(defaults or {})
    params.update(block.get("params", {}))
    params.update(table[str(level)])
    return params


def describe(cfg: dict, scene: str | None = None) -> str:
    """Human-readable table of a config, used by ``scripts/show_config.py``."""
    lines = [f"config: {cfg.get('name', '?')}  ({cfg.get('_path', '')})"]
    if scene:
        lines[0] += f"  scene={scene}"
    for deg in cfg["degradations"]:
        block = _block(cfg, deg, scene)
        lines.append(f"\n[{deg}]")
        if block.get("params"):
            lines.append(f"  shared: {json.dumps(block['params'])}")
        for lv in sorted(block.get("levels", {}), key=int):
            lines.append(f"  level {lv}: {json.dumps(block['levels'][lv])}")
    return "\n".join(lines)


def parse_levels(text: str | None, available: list[int]) -> list[int]:
    """Parse ``"1,2,5"`` or ``"1-5"``; ``None``/``"all"`` means every level."""
    if text in (None, "", "all"):
        return list(available)
    out: list[int] = []
    for part in str(text).split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            lo, hi = part.split("-", 1)
            out.extend(range(int(lo), int(hi) + 1))
        else:
            out.append(int(part))
    missing = [lv for lv in out if lv not in available]
    if missing:
        raise ValueError(f"levels {missing} are not defined; available: {available}")
    return out
