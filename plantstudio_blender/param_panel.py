"""All plant parameters of the original PlantStudio, with its hints.

The wizard shows the most useful ones as sliders. The rest are edited here
and stored on the plant as ps_params: {parameter path: value}, only the ones
that differ from the plant's species. Parameters the wizard has are drawn as
the wizard's own sliders, so no value lives in two places.
"""

import json

import bpy
from bpy.props import (BoolProperty, EnumProperty, FloatProperty,
                       FloatVectorProperty, IntProperty, StringProperty)
from bpy.types import PropertyGroup

from .core.breeding import canonical_value, get_value
from .core.math3d import SCurve, scurve
from .core.param_sections import HINTS, SECTIONS, id_for_path
from .core.pla_parser import registry_by_id
from .core.tdo_parser import Tdo
from .wizard import (COLOR_KNOB_DEFS, KNOB_DEFS, _ensure_timer,
                     _selected_plant, _tdo_name_of)

_FLOAT, _INT, _COLOR, _BOOL, _SHAPE, _CHOICE = range(1, 7)
_ENTRIES = registry_by_id()
_CHOICES = {
    "kMeristemAndLeafArrangement": ("Alternate", "Opposite"),
    "kLeafCompoundPinnateOrPalmate": ("Pinnate", "Palmate"),
    "kLeafCompoundPinnateArrangement": ("Alternate", "Opposite"),
    "kFlowerMaleBudOption": ("No bud", "Single 3D object", "Unfolding flower"),
    "kFlowerFemaleBudOption": ("No bud", "Single 3D object",
                               "Unfolding flower"),
}
CURVES = (("kGeneralGrowthSCurve", "Whole plant"), ("kLeafSCurve", "Leaves"),
          ("kFruitSCurve", "Fruit"))
_CURVE_SLIDERS = ("Early: age", "Early: size", "Late: age", "Late: size")


def prop_name(pid):
    """Blender allows 63 characters in a property's name."""
    return pid[:63]


def is_curve(entry):
    return entry["type"] == _FLOAT and entry["transfer"] == 2


# ── values of the active plant ──

_cache = (None, None)  # (what the params were made from, params)


def _live_params(obj):
    """The plant's current parameters; remade only when it was edited."""
    global _cache
    key = (obj.name,) + tuple(obj.get(k) for k in (
        "ps_species", "ps_base_species", "ps_knobs", "ps_custom_params",
        "ps_params"))
    if _cache[0] != key:
        from .operators import params_for_object
        _cache = (key, params_for_object(obj))
    return _cache[1]


def _read(entry):
    obj = _selected_plant()
    return None if obj is None else get_value(_live_params(obj), entry)


def _write(entry, value):
    """Store an edited value on the edited plants; the timer redraws them."""
    from .animator import edited_plants, mark_edited
    from .operators import params_for_object
    for obj in edited_plants():
        own = json.loads(obj.get("ps_params") or "{}")
        own.pop(entry["access"], None)
        default = get_value(params_for_object(obj, own_params=False), entry)
        if not _same(entry, value, default):
            own[entry["access"]] = canonical_value(entry, value)
        if own:
            obj["ps_params"] = json.dumps(own)
        elif "ps_params" in obj:
            del obj["ps_params"]
        mark_edited(obj)
    _ensure_timer()


def set_shape(pid, shape):
    """Use a 3D object that isn't in the library (a Tdo)."""
    _write(_ENTRIES[pid], shape)


def _same(entry, value, default):
    if isinstance(value, Tdo):  # a mesh of the user
        return False
    if entry["type"] == _SHAPE:
        return value == _tdo_name_of(default)
    a, b = canonical_value(entry, value), canonical_value(entry, default)
    if isinstance(a, list) and isinstance(b, list):
        return all(abs(x - y) < 1e-6 for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-6 * max(1.0, abs(b))
    return a == b


def library_shapes():
    """Names of the 3D objects every plant can use."""
    from .operators import get_library
    return sorted(get_library()[1].names())


_shape_items = {}  # Blender needs the strings of dynamic enums kept alive


def _shapes(entry):
    """The library's 3D objects and the plant's own current one: the user's
    mesh, or an object that came with an imported plant."""
    names = library_shapes()
    current = _tdo_name_of(_read(entry))
    if current not in names:
        names.append(current)
    items = [(name, name, "") for name in names]
    if items != _shape_items.get(entry["access"]):
        _shape_items[entry["access"]] = items
    return _shape_items[entry["access"]]


def _ordered_curve(new, old):
    """Keep the late point after the early one: the edited point stops."""
    new = [min(0.99, max(0.01, float(v))) for v in new]
    for early, late in ((0, 2), (1, 3)):
        if new[late] - new[early] < 0.01:
            if abs(new[early] - old[early]) > abs(new[late] - old[late]):
                new[early] = max(0.01, new[late] - 0.01)
                new[late] = new[early] + 0.01
            else:
                new[late] = min(0.99, new[early] + 0.01)
                new[early] = new[late] - 0.01
    return new


# ── properties ──

def _property(pid):
    """A Blender property that reads and writes the active plant."""
    entry = _ENTRIES[pid]
    kind = entry["type"]
    common = {"name": entry["name"],
              "description": f"{entry['name']}. {HINTS[pid]}",
              # not animatable: a keyframe would change whatever plant is active
              "options": set()}
    number = lambda self: float(_read(entry) or 0)  # noqa: E731
    write = lambda self, value: _write(entry, value)  # noqa: E731
    if is_curve(entry):
        def get_curve(self):
            curve = _read(entry) or SCurve()
            return (curve.x1, curve.y1, curve.x2, curve.y2)

        def set_curve(self, value):
            _write(entry, SCurve(*_ordered_curve(value, get_curve(self))))
        return FloatVectorProperty(size=4, min=0.01, max=0.99, step=1,
                                   get=get_curve, set=set_curve, **common)
    if kind == _FLOAT:
        return FloatProperty(min=entry["lo"], max=entry["hi"], get=number,
                             set=write, **common)
    if kind == _INT:
        return IntProperty(min=int(entry["lo"]), max=int(entry["hi"]),
                           get=lambda self: int(round(number(self))),
                           set=write, **common)
    if kind == _BOOL:
        return BoolProperty(get=lambda self: bool(_read(entry)), set=write,
                            **common)
    if kind == _COLOR:  # a screen color, 0-255
        return FloatVectorProperty(
            subtype='COLOR_GAMMA', size=3, min=0.0, max=1.0,
            get=lambda self: [c / 255.0 for c in (_read(entry) or (0, 0, 0))],
            set=lambda self, value: _write(
                entry, tuple(round(c * 255) for c in value)), **common)
    if kind == _SHAPE:
        def get_shape(self):
            name = _tdo_name_of(_read(entry))
            return _shapes(entry).index((name, name, ""))

        def set_shape(self, i):
            name = _shapes(entry)[i][0]
            if i != get_shape(self):  # the current one may have no other copy
                _write(entry, name)
        return EnumProperty(items=lambda self, context: _shapes(entry),
                            get=get_shape, set=set_shape, **common)
    names = _CHOICES[pid]
    return EnumProperty(
        items=[(str(i), n, "") for i, n in enumerate(names)],
        get=lambda self: min(len(names) - 1, max(0, int(_read(entry) or 0))),
        set=write, **common)


class PSParams(PropertyGroup):
    """Every parameter the panel shows, plus how the list is browsed."""

    __annotations__ = {
        "section": EnumProperty(
            name="Section",
            items=[(str(i), s["name"], "") for i, s in enumerate(SECTIONS)],
            description="Part of the plant whose parameters are listed"),
        "search": StringProperty(
            name="Search", default="", options={'TEXTEDIT_UPDATE'},
            description="Find parameters by name in every section"),
        **{prop_name(pid): _property(pid) for pid in HINTS},
    }


# ── drawing ──

# parameter id -> the wizard slider that already edits it
TWINS = {id_for_path(knob[1]): knob[0]
         for knob in KNOB_DEFS + COLOR_KNOB_DEFS}


def draw_param(col, scene, pid, name=None):
    entry = _ENTRIES[pid]
    name = name or entry["name"]
    if entry["type"] in (_SHAPE, _CHOICE):  # a menu leaves no room for it
        col.label(text=name + ":")
        name = ""
    if entry["type"] == _SHAPE:
        row = col.row(align=True)
        row.prop(scene.ps_params, prop_name(pid), text="")
        row.operator("plantstudio.shape_from_mesh", text="",
                     icon='EYEDROPPER').param = pid
    elif pid in TWINS:
        col.prop(scene.ps_wizard_knobs, TWINS[pid], text=name)
    elif is_curve(entry):
        draw_curve(col, scene, pid)
    else:
        col.prop(scene.ps_params, prop_name(pid), text=name)


def draw_all(layout, scene):
    """The searchable list of every parameter."""
    params = scene.ps_params
    layout.prop(params, "search", text="", icon='VIEWZOOM')
    words = params.search.lower().split()
    if not words:
        layout.prop(params, "section", text="")
        for group in SECTIONS[int(params.section)]["groups"]:
            layout.label(text=group["name"])
            col = layout.column(align=True)
            for pid in group["params"]:
                draw_param(col, scene, pid)
        return
    count = 0
    for section in SECTIONS:
        found = [pid for group in section["groups"] for pid in group["params"]
                 if all(w in _ENTRIES[pid]["name"].lower() for w in words)]
        if found:
            layout.label(text=section["name"])
            col = layout.column(align=True)
            for pid in found:
                draw_param(col, scene, pid)
            count += len(found)
    if not count:
        layout.label(text="Nothing found.", icon='INFO')


# ── growth curves ──

_SIZE = 96  # pixels of a curve picture
_pictures = {}  # parameter id -> (curve values, preview collection)


def draw_curve(layout, scene, pid):
    values = tuple(round(v, 4) for v in getattr(scene.ps_params, pid))
    row = layout.row()
    row.template_icon(_picture(pid, values), scale=4.0)
    col = row.column(align=True)
    for i, text in enumerate(_CURVE_SLIDERS):
        col.prop(scene.ps_params, pid, index=i, text=text)


def _picture(pid, values):
    """Icon id of the curve's picture; redrawn when the curve changes."""
    import bpy.utils.previews
    drawn, pictures = _pictures.get(pid, (None, None))
    if pictures is None:
        pictures = bpy.utils.previews.new()
    if drawn != values:
        pictures.clear()
        picture = pictures.new("curve")
        picture.image_size = (_SIZE, _SIZE)
        picture.image_pixels_float = curve_pixels(values)
        _pictures[pid] = (values, pictures)
    return pictures["curve"].icon_id


def curve_pixels(values):
    """RGBA floats, bottom row first: age to the right, size upwards."""
    curve = SCurve(*values)
    pixels = [0.1, 0.1, 0.1, 1.0] * (_SIZE * _SIZE)

    def dot(x, y, radius, color):
        for row in range(int(y - radius), int(y + radius) + 1):
            for column in range(int(x - radius), int(x + radius) + 1):
                if 0 <= row < _SIZE and 0 <= column < _SIZE:
                    at = 4 * (row * _SIZE + column)
                    pixels[at:at + 3] = color

    last = _SIZE - 1
    steps = 4 * _SIZE  # dense enough for a steep curve to have no gaps
    for i in range(steps + 1):
        x = i / steps
        y = min(1.0, max(0.0, scurve(x, curve.c1, curve.c2)))
        dot(x * last, y * last, 1, (0.45, 0.8, 0.35))
    for x, y in ((curve.x1, curve.y1), (curve.x2, curve.y2)):
        dot(x * last, y * last, 3, (1.0, 1.0, 1.0))
    return pixels


def free_pictures():
    import bpy.utils.previews
    for _values, pictures in _pictures.values():
        bpy.utils.previews.remove(pictures)
    _pictures.clear()
