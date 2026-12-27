"""The add-on's own icons, for things Blender has no icon for.

The drawings are art/icons/*.svg; scripts/make_icons.py turns them into the
white 128 px pictures in data/icons. Here they are scaled to the exact size
of Blender's icons and tinted with the theme's text colour.
"""

import os

import bpy
import numpy as np

from .operators import DATA_DIR

GROUPS = {
    "Bushes and shrubs": "shrub",
    "Fantasy plants": "fantasy",
    "Ferns and palms": "fern",
    "Garden flowers": "tulip",
    "Garden plants": "carrot",
    "Grassy plants": "grass",
    "Wildflowers": "wildflower",
}
OTHER_GROUP = "sprout"  # the user's own groups too
STEPS = ("bud", "internode", "leaf", "leaflets", "placement", "raceme",
         "daisy", "cherry")  # the order of wizard.STEP_NAMES

_icons = None  # Blender preview collection


def icon(name, in_menu=False):
    """An icon_value for layout.label(), operator() and menu()."""
    global _icons
    prefs = bpy.context.preferences
    size = max(1, round(16 * prefs.system.ui_scale))
    theme = prefs.themes[0].user_interface
    color = tuple((theme.wcol_menu_item if in_menu else theme.wcol_tool).text)
    if _icons is None:
        from bpy.utils import previews
        _icons = previews.new()
    key = f"{name}:{size}:{color}"
    if key not in _icons:
        picture = _icons.load(
            key, os.path.join(DATA_DIR, "icons", f"{name}.png"), 'IMAGE')
        width, height = picture.image_size
        alpha = np.array(picture.image_pixels_float, dtype=np.float32)
        alpha = _shrink(alpha.reshape(height, width, 4)[:, :, 3], size)
        # Blender wants icon colours multiplied by their alpha
        pixels = alpha[:, :, None] * np.array((*color, 1), dtype=np.float32)
        picture.icon_size = (size, size)
        picture.icon_pixels_float = pixels.ravel()
    return _icons[key].icon_id


def group_icon(group):
    return icon(GROUPS.get(group, OTHER_GROUP), in_menu=True)


def _shrink(mask, size):
    """Average a square mask down to size x size."""
    old = len(mask)
    edges = np.arange(size + 1) * old / size
    pixels = np.arange(old)
    share = np.clip(np.minimum(edges[1:, None], pixels + 1)
                    - np.maximum(edges[:-1, None], pixels), 0, 1) * size / old
    return share @ mask @ share.T


def free_pictures():
    global _icons
    if _icons is not None:
        from bpy.utils import previews
        previews.remove(_icons)
        _icons = None
