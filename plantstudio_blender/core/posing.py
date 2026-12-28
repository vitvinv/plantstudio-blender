"""Posing: single parts of a plant turned, resized or hidden by hand.

plant.poses is {part number: pose}. A pose is a dict with
  part, sway              the part it was made for: its kind and its random
                          number (see fits)
  x, y, z                 extra rotation, in degrees
  scale, length, width    size of its 3D objects and of its stems, in %
  above                   the size is also for everything that grows on it
  hide                    not drawn, and neither is what grows on it
and only holds what was changed. Size and hiding that a pose doesn't mention
come from the part it grows on.
"""

import json
from collections import namedtuple

Look = namedtuple("Look", "hide x y z scale length width above")
PLAIN = Look(False, 0.0, 0.0, 0.0, 100.0, 100.0, 100.0, False)
SIZES = ("scale", "length", "width")


def to_json(poses):
    return json.dumps(poses)


def from_json(text):
    return {int(number): pose for number, pose
            in json.loads(text or "{}").items()}


def _grows_on(part):
    """The parts attached to this one."""
    found = (part.leftBranchPlantPart, part.rightBranchPlantPart,
             part.nextPlantPart, part.leftLeaf, part.rightLeaf,
             *getattr(part, "flowers", ()))
    return [p for p in found if p is not None]


def parts_of(plant):
    """{part number: part} of a grown plant."""
    found, left = {}, [plant.firstPhytomer] if plant.firstPhytomer else []
    while left:
        part = left.pop()
        found[part.partID] = part
        left += _grows_on(part)
    return found


def _mark(part):
    return {"part": part.getName(), "sway": round(part.randomSwayIndex, 6)}


def fits(pose, part):
    """Part numbers count the parts in the order they appeared. With another
    seed or structure a number belongs to a different part, and its random
    number is a different one too: the pose waits until the plant is back."""
    return part is not None and _mark(part).items() <= pose.items()


def looks_of(plant):
    """{part number: Look} of the parts that don't look PLAIN."""
    if not plant.poses or plant.firstPhytomer is None:
        return {}
    looks, left = {}, [(plant.firstPhytomer, PLAIN)]
    while left:
        part, look = left.pop()
        below = look  # the look of what this part grows on, without its turns
        pose = plant.poses.get(part.partID)
        if pose and fits(pose, part):
            look = look._replace(**{key: value for key, value in pose.items()
                                    if key in Look._fields})
        if look != PLAIN:
            looks[part.partID] = look
        size = look if look.above else below
        passed = PLAIN._replace(hide=look.hide, scale=size.scale,
                                length=size.length, width=size.width)
        left += [(p, passed) for p in _grows_on(part)]
    return looks


def set_value(plant, part, key, value):
    """Change one value of a part's pose. A value the part would have anyway
    is not kept, nor is a pose without values."""
    pose = plant.poses.get(part.partID)
    pose = dict(pose) if pose and fits(pose, part) else _mark(part)
    pose.pop(key, None)
    plant.poses[part.partID] = pose
    if value != getattr(looks_of(plant).get(part.partID, PLAIN), key):
        pose[key] = value
    if not any(k in pose for k in Look._fields if k != "above"):
        # "above" alone does nothing, but the checkbox must stay checked
        # until a size is chosen
        if not pose.get("above"):
            del plant.poses[part.partID]


# ── poses in the files of the original ──

def parse_pose(lines):
    """(part number, pose) of a "start posing change" block. The pose has no
    "sway": see settle."""
    raw = dict(line.split("=", 1) for line in lines if "=" in line)
    raw = {key.strip(): value.strip().lower() for key, value in raw.items()}
    pose = {"part": raw["part type"], "hide": raw.get("hide") == "true"}
    if raw.get("rotate") == "true":
        for axis in "xyz":
            pose[axis] = float(raw.get(f"{axis} rotation", 0))
    resized = raw.get("change scale") == "true"
    for key, name in zip(SIZES, ("3d object scale", "line length",
                                 "line width")):
        pose[key] = float(raw.get(f"{name} multiplier", 100)) \
            if resized else 100.0
    if resized and raw.get("propagate scale change up stem") == "true":
        pose["above"] = True
    return int(raw["part number"]), pose


def posing_of_file(params, poses):
    """{"seed", "poses"} for a plant of a .pla file, {} when nothing in it is
    posed."""
    if not poses:
        return {}
    from .factory import create_plant
    plant = create_plant(params)  # from the seed in the file
    plant.growTo(int(getattr(params.pGeneral, "age", 0) or 0))
    settled = settle(plant, poses)
    return {"seed": plant.seed, "poses": settled} if settled else {}


def settle(plant, poses):
    """Poses from a file, tied to the parts of the plant they were made for:
    `plant`, grown from the file's seed to the file's age."""
    parts = parts_of(plant)
    # In a file every pose says everything. "Not hidden" and "100%" only
    # matter where a part below could say something else.
    idle = {}
    if not any(pose["hide"] for pose in poses.values()):
        idle["hide"] = False
    if not any(pose.get("above") for pose in poses.values()):
        idle.update(dict.fromkeys(SIZES, 100.0))
    settled = {}
    for number, pose in poses.items():
        part = parts.get(number)
        if part is None or part.getName() != pose["part"]:
            continue
        kept = {key: value for key, value in pose.items()
                if key in Look._fields and idle.get(key) != value
                and not (key in "xyz" and value == 0)}
        if kept:
            settled[number] = {**_mark(part), **kept}
    return settled
