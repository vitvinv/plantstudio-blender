"""The original's parameter list: sections, groups and hints."""

import json
import os

from .pla_parser import load_registry

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "param_sections.json"), encoding="utf-8") as _f:
    SECTIONS = json.load(_f)

# parameter id -> hint, in the original's order. Left out are the three that
# change nothing: the seed (each plant has its own), kStipuleAngleFromStem and
# kFruitMinDaysToGrow (the original never reads them either).
HINTS = {pid: hint for section in SECTIONS for group in section["groups"]
         for pid, hint in group["params"].items()}


def _by_path():
    ids = {e["access"].lower(): e["id"] for e in load_registry()}
    # the wizard's path to the bud skips a level
    ids["paxillarybud.object3d"] = ids["paxillarybud.tdoparams.object3d"]
    return ids


_BY_PATH = _by_path()


def id_for_path(path):
    """Parameter id for a wizard slider's path (letter case may differ)."""
    return _BY_PATH[path.lower()]
