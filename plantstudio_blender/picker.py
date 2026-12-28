"""Choosing a plant: menus of names and a gallery of pictures.

Moving the mouse over a name shows that plant's picture in the viewport, next
to the sidebar. Species pictures ship in data/previews. A preset's or breed's
picture is drawn when it is first needed and kept next to its .json file.
"""

import os
import traceback
import zlib
from types import SimpleNamespace

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty

from .icons import group_icon
from .operators import (BREEDS_DIR, DATA_DIR, USER_PRESETS_DIR, get_library,
                        load_source)

BREEDS = "Breeds"
DEFAULT = "Default plant"

_pictures = None  # Blender preview collection
_failed = set()   # keys of pictures that can't be drawn; not tried again
_group_items = []  # Blender needs the strings of dynamic enums kept alive


def _json_names(folder):
    if not os.path.isdir(folder):
        return []
    return sorted((fn[:-5] for fn in os.listdir(folder)
                   if fn.endswith(".json")
                   and not fn.endswith(".strategy.json")), key=str.lower)


def plant_groups():
    """{group: [(name, the load_preset property that names it)]}"""
    groups = {}
    breeds = _json_names(BREEDS_DIR)
    if breeds:
        groups[BREEDS] = [(name, "breed_name") for name in breeds]
    named = {group: [(name, "species_name") for name in names]
             for group, names in get_library()[0].menu_groups().items()}
    if os.path.isdir(USER_PRESETS_DIR):
        for group in os.listdir(USER_PRESETS_DIR):
            presets = _json_names(os.path.join(USER_PRESETS_DIR, group))
            if presets:
                named[group] = named.get(group, []) + [
                    (name, "preset_name") for name in presets]
    groups.update(sorted(named.items()))
    groups[DEFAULT] = [(DEFAULT, "")]
    return groups


def source_of(group, name, prop):
    """The load_preset properties that load this plant."""
    source = {"species_name": "", "preset_name": "", "breed_name": "",
              "preset_category": group if prop == "preset_name" else ""}
    if prop:
        source[prop] = name
    return source


# ── pictures ──

def _picture(group, name, prop, width=100):
    """A plant's picture (a Blender preview), None when there is none.

    It gets the round corners of Blender's buttons, for being shown `width`
    wide (before ui_scale)."""
    global _pictures
    if prop is None:
        path = saved = os.path.join(DATA_DIR, f"{name}.png")
    elif prop in ("species_name", ""):
        path = os.path.join(DATA_DIR, "previews", f"{name}.png")
        saved = path
    else:
        folder = (BREEDS_DIR if prop == "breed_name"
                  else os.path.join(USER_PRESETS_DIR, group))
        saved = os.path.join(folder, f"{name}.json")
        path = os.path.join(folder, f"{name}.png")
    theme = bpy.context.preferences.themes[0].user_interface
    radius = theme.wcol_regular.roundness * 20 / width
    # saved again: new picture
    key = f"{path}:{os.path.getmtime(saved)}:{radius}"
    if _pictures is None:
        from bpy.utils import previews
        _pictures = previews.new()
    if key not in _pictures:
        if key in _failed:
            return None
        try:
            if prop in ("preset_name", "breed_name") and not (
                    os.path.exists(path)
                    and os.path.getmtime(path) >= os.path.getmtime(saved)):
                _draw_picture(path, source_of(group, name, prop))
            _round_corners(_pictures.load(key, path, 'IMAGE'), radius)
        except Exception:
            traceback.print_exc()
            _failed.add(key)
            return None
    return _pictures[key]


def welcome_picture(width):
    """The flower bed shown while the scene has no plants."""
    return _picture("", "welcome", None, width)


def _round_corners(picture, radius):
    """`radius` is a share of the picture's width."""
    pixels = _pixels(picture)
    size = len(pixels)
    radius *= size
    past = np.maximum(
        np.abs(np.arange(size) + 0.5 - size / 2) - size / 2 + radius, 0)
    alpha = np.clip(radius + 0.5 - np.hypot(past[:, None], past), 0, 1)
    # Blender wants the colours multiplied by the alpha
    picture.image_pixels_float.foreach_set(
        (pixels * alpha[:, :, None]).astype(np.float32).ravel())


def _pixels(picture):
    width, height = picture.image_size
    pixels = np.empty(width * height * 4, dtype=np.float32)
    picture.image_pixels_float.foreach_get(pixels)
    return pixels.reshape(height, width, 4)


def _draw_picture(path, source):
    from .core.posing import from_json
    from .core.thumbnail import draw_picture, save_png
    params, _base, _name, day, extra = load_source(**source)
    save_png(path, draw_picture(params, day, extra.get("ps_seed", 280),
                                get_library()[1],
                                from_json(extra.get("ps_poses"))))


def free_pictures():
    global _pictures
    close_menu()
    if _pictures is not None:
        from bpy.utils import previews
        previews.remove(_pictures)
        _pictures = None


# ── menus of names ──

def _plant_button(layout, group, name, prop, apply, show_picture, text=None):
    op = layout.operator("plantstudio.load_preset", text=text or name)
    # set every property: Blender can keep values from the last click
    for key, value in source_of(group, name, prop).items():
        setattr(op, key, value)
    op.apply = apply
    op.show_picture = show_picture


def _menu_id(group, apply):
    # Blender takes short names in Latin letters; a group can have any name
    return ("PS_MT_apply_" if apply else "PS_MT_add_") \
        + f"{zlib.crc32(group.encode()):08x}"


def _make_group_draw(group, apply):
    def draw(self, _context):
        _group_opened(group)
        for name, prop in plant_groups().get(group, []):
            _plant_button(self.layout, group, name, prop, apply, True)
    return draw


def register_group_menus():
    """Register the menus of groups that have none yet. Blender refuses this
    while it draws, so it runs at startup and after a preset is saved."""
    for group in plant_groups():
        for apply in (False, True):
            menu_id = _menu_id(group, apply)
            if menu_id not in dir(bpy.types):
                bpy.utils.register_class(type(menu_id, (bpy.types.Menu,), {
                    "bl_idname": menu_id,
                    "bl_label": group,
                    "draw": _make_group_draw(group, apply),
                }))


def _draw_menu(layout, apply):
    layout.operator_context = 'INVOKE_DEFAULT'
    op = layout.operator("plantstudio.gallery", icon='IMGDISPLAY')
    op.apply = apply
    layout.separator()
    for group, plants in plant_groups().items():
        if group == DEFAULT:
            layout.separator()
            _plant_button(layout, group, DEFAULT, plants[0][1], apply, True)
            continue
        icon = ({"icon": 'RNA'} if group == BREEDS
                else {"icon_value": group_icon(group)})
        layout.menu(_menu_id(group, apply), text=group, **icon)
    if not apply:
        layout.operator("plantstudio.import_pla", text="Import .pla Files...",
                        icon='IMPORT')


class PS_MT_add(bpy.types.Menu):
    """Add a plant: a species, a saved preset or a saved breed"""
    bl_label = "Add Plant"
    bl_idname = "PS_MT_add"

    def draw(self, context):
        _menu_opened(context.area, apply=False)
        _draw_menu(self.layout, apply=False)


class PS_MT_apply(bpy.types.Menu):
    """Turn the selected plants into another species, preset or breed"""
    bl_label = "Apply to Selected"
    bl_idname = "PS_MT_apply"

    def draw(self, context):
        _menu_opened(context.area, apply=True)
        _draw_menu(self.layout, apply=True)


# ── the gallery ──

def _groups(_self, _context):
    items = [(group, group, "") for group in plant_groups()
             if group != DEFAULT]
    if items != _group_items:  # equal ones may still be in use by Blender
        _group_items[:] = items
    return _group_items


class PS_OT_gallery(bpy.types.Operator):
    bl_idname = "plantstudio.gallery"
    bl_label = "Gallery View"
    bl_description = "See all the plants of a group at once"
    bl_options = {'INTERNAL'}
    group: EnumProperty(name="Group", items=_groups)
    apply: BoolProperty(options={'SKIP_SAVE'})

    def invoke(self, context, _event):
        close_menu()
        if not self.properties.is_property_set("group"):
            self.group = "Garden flowers"
        return context.window_manager.invoke_popup(self, width=1120)

    def execute(self, _context):
        return {'FINISHED'}

    def draw(self, _context):
        layout = self.layout
        layout.label(text="Apply to Selected" if self.apply else "Add Plant")
        layout.grid_flow(row_major=True, columns=6, align=True).prop(
            self, "group", expand=True)
        plants = plant_groups()[self.group]
        grid = layout.grid_flow(row_major=True, columns=8, even_columns=True)
        for name, prop in plants:
            card = grid.column(align=True)
            # A tall button under the picture and the name: a click anywhere
            # on the card works. A column with a tiny fixed height takes no
            # room, so what comes next is drawn over it.
            under = card.column()
            under.ui_units_y = 0.01
            under.separator(factor=1.6)  # the box below starts this low
            under = under.column()
            under.scale_y = 7.6
            _plant_button(under, self.group, name, prop, self.apply, False,
                          text=" ")
            # the box gives the name a readable color on the button
            over = card.box()
            over.ui_units_y = 0.01
            over = over.column(align=True)
            space = over.column()
            space.scale_y = 6.82
            space.label(text="")
            row = over.row()
            row.alignment = 'CENTER'
            row.label(text=name)
            card.separator(factor=2.0)
            picture = _picture(self.group, name, prop, width=120)
            card.template_icon(picture.icon_id if picture else 0, scale=6.32)
            card.separator(factor=3.1)
        # full rows, or Blender would make fewer and wider columns
        for _ in range(-len(plants) % 8):
            grid.column().label(text="")


# ── the picture next to a menu ──
#
# Blender has no pictures in menus, so the viewport shows one while a menu is
# open. Blender doesn't tell which row the mouse is on: it only asks for the
# row's tooltip half a second after the mouse stops, too slow for running down
# a list. So a modal operator follows the mouse and works out the row. The
# first menu opens right under its button, and a group's menu opens level with
# the group's row. A tooltip does know exactly where its menu is, so it takes
# over whenever the menus are not where they were expected.

# the menu buttons' centres, down from the sidebar's top, by `apply`:
# (rows, plus gaps before ui_scale)
_BUTTON_Y = {False: (1.75, 6), True: (6.75, 32)}

_WIDTH = 256  # of the picture, before ui_scale

_menu = None     # where the open menu is, see _menu_opened()
_mouse = (0, 0)  # in the window, kept current while a menu is open
_watcher = None  # the operator that follows the mouse
_shown = None    # what the viewport draws now: (area pointer, GPU texture)
_textures = {}   # {plant: GPU texture} of the open menu
_handler = None  # the viewport draw handler


def _menu_opened(area, apply):
    """Blender is about to show the first menu."""
    global _menu
    close_menu()
    if bpy.app.background or area is None or area.type != 'VIEW_3D':
        return
    prefs = bpy.context.preferences.system
    unit = prefs.ui_scale
    height = int(18 * unit + 0.5) + 2 * prefs.pixel_size  # of a row
    side = next(r for r in area.regions if r.type == 'UI')
    rows, gaps = _BUTTON_Y[apply]
    button = side.y + side.view2d.view_to_region(
        0, -rows * height - gaps * unit, clip=False)[1]
    _menu = SimpleNamespace(
        area=area, unit=unit, height=height, clicked=False,
        left=side.x + 17 * unit, right=side.x + side.width - 36 * unit,
        top=button + 10 * unit, bottom=button - 300 * unit,
        # upper edge of the first group's row
        groups=button - 1.5 * height - 9.5 * unit,
        # the open group's menu, see _place_plants()
        plants=(), plants_top=button, plants_bottom=button, plants_left=0,
        plants_right=0, still=(0, 0), on_left=False)
    _start_watching(area)


def _group_opened(group):
    """Blender is about to show a group's menu."""
    if _menu is None:
        return
    _start_watching(_menu.area)  # again: the new menu takes the mouse over
    _menu.plants = ()
    groups = plant_groups()
    top = _menu.groups - list(groups).index(group) * _menu.height
    if not (top - _menu.height <= _mouse[1] <= top
            and _menu.left <= _mouse[0] <= _menu.right):
        return  # not where expected: wait for a tooltip
    # it is as wide as the first menu, on either side of it
    _place_plants(group, top, 2 * _menu.left - _menu.right,
                  2 * _menu.right - _menu.left)


def _place_plants(group, top, left, right, scrolled=0):
    """`top` is the menu's first visible row, `scrolled` are above it."""
    _menu.plants = [(group, *plant) for plant in plant_groups()[group]]
    _menu.plants_top = top + scrolled * _menu.height
    _menu.plants_left = left
    _menu.plants_right = right
    # a menu taller than the screen scrolls when the mouse is near its end
    end = 14 * _menu.unit
    _menu.plants_bottom = _menu.plants_top - len(_menu.plants) * _menu.height
    _menu.still = (3 * end if _menu.plants_bottom < end else float("-inf"),
                   top - end if scrolled else float("inf"))


def _menu_scrolled():
    """No picture until the next tooltip, which tells how far it scrolled."""
    global _shown
    _menu.plants = ()
    _shown = None
    _redraw()


def _plant_at(x, y):
    """The plant whose row is under the mouse: (group, name, prop) or None."""
    if (_menu.left <= x <= _menu.right  # still on the first menu
            or not _menu.plants_left <= x <= _menu.plants_right):
        return None
    row = int((_menu.plants_top - y) // _menu.height)
    return _menu.plants[row] if 0 <= row < len(_menu.plants) else None


def show_picture(context, properties):
    """A tooltip: the mouse rests on the row with these properties."""
    area, region = context.area, context.region
    if _menu is None:
        _menu_opened(area, properties.apply)
        if _menu is None:
            return
    prop = next((p for p in ("species_name", "preset_name", "breed_name")
                 if getattr(properties, p)), "")
    plant = (getattr(properties, prop) if prop else DEFAULT, prop)
    group = properties.preset_category or next(
        group for group, plants in plant_groups().items() if plant in plants)
    if prop and region is not None and region.type == 'TEMPORARY':
        edge = 13 * _menu.unit
        top = region.y + region.height - edge
        scrolled = 0
        if _watcher:  # else we don't know where the mouse is
            scrolled = plant_groups()[group].index(plant) - int(
                (top - _mouse[1]) // _menu.height)
        _place_plants(group, top, region.x + edge,
                      region.x + region.width - edge, max(0, scrolled))
    _show((group, *plant))
    if _watcher is None:
        _start_watching(area)


def _show(plant):
    """Draw this plant's picture in the viewport."""
    global _shown, _handler
    if plant not in _textures:
        picture = _picture(*plant, _WIDTH)
        if picture is None:
            return
        import gpu
        pixels = _pixels(picture)
        if bpy.app.version < (5, 0, 0):  # it takes them for linear colours
            pixels[:, :, :3] **= 2.2
        height, width = pixels.shape[:2]
        _textures[plant] = gpu.types.GPUTexture(
            (width, height), format='RGBA32F', data=gpu.types.Buffer(
                'FLOAT', pixels.size, pixels.ravel()))
    shown = (_menu.area.as_pointer(), _textures[plant])
    if shown == _shown:
        return
    _shown = shown
    if _handler is None:
        _handler = bpy.types.SpaceView3D.draw_handler_add(
            _draw_shown, (), 'WINDOW', 'POST_PIXEL')
    _redraw()


def close_menu():
    """Forget the menu and take the picture away."""
    global _menu, _shown, _handler
    _menu = _shown = None
    _textures.clear()
    if _handler is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handler, 'WINDOW')
        _handler = None
        _redraw()


def _redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                for region in area.regions:
                    if region.type == 'WINDOW':
                        region.tag_redraw()


def _draw_shown():
    import gpu
    from gpu_extras.batch import batch_for_shader
    context = bpy.context
    if _shown is None or context.area.as_pointer() != _shown[0]:
        return
    view = context.region
    sidebar = next(r for r in context.area.regions if r.type == 'UI')
    unit = context.preferences.system.ui_scale
    right = min(sidebar.x, view.x + view.width)
    if _menu and _menu.on_left:  # the menu opened over the viewport
        right = min(right, _menu.plants_left)
    right -= view.x + 8 * unit
    top = min(view.height, sidebar.y + sidebar.height - view.y) - 30 * unit
    size = _WIDTH * unit
    left, low = right - size, top - size
    gpu.state.blend_set('ALPHA_PREMULT')
    shader = gpu.shader.from_builtin('IMAGE')
    shader.bind()
    shader.uniform_sampler("image", _shown[1])
    batch_for_shader(shader, 'TRI_FAN', {
        "pos": ((left, low), (right, low), (right, top), (left, top)),
        "texCoord": ((0, 0), (1, 0), (1, 1), (0, 1))}).draw(shader)
    gpu.state.blend_set('NONE')


def _start_watching(area):
    # not right now: operators may not run while Blender draws
    place = {"window": bpy.context.window, "area": area,
             "region": next(r for r in area.regions if r.type == 'UI')}

    def watch():
        with bpy.context.temp_override(**place):
            bpy.ops.plantstudio.watch_picture('INVOKE_DEFAULT')
    bpy.app.timers.register(watch, first_interval=0)


class PS_OT_watch_picture(bpy.types.Operator):
    """Changes the picture as the mouse moves, until the menu is closed"""
    bl_idname = "plantstudio.watch_picture"
    bl_label = "Watch Picture"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        global _watcher
        _watcher = self
        self._follow(event)
        context.window_manager.modal_handler_add(self)
        _redraw()
        return {'RUNNING_MODAL'}

    def _follow(self, event):
        """False when the mouse is so far away that Blender closes the menu."""
        global _mouse
        _mouse = x, y = (event.mouse_x, event.mouse_y)
        if _menu is None:
            return False
        if _menu.plants and not _menu.still[0] < y < _menu.still[1]:
            _menu_scrolled()
        plant = _plant_at(x, y)
        if plant:
            _menu.on_left = x < _menu.left
            _show(plant)
            return True
        wide, tall = 300 * _menu.unit, 40 * _menu.unit
        return (_menu.left - wide < x < _menu.right + wide
                and min(_menu.bottom, _menu.plants_bottom) - tall < y
                < max(_menu.top, _menu.plants_top) + tall)

    def modal(self, _context, event):
        if _watcher is not self:
            return {'FINISHED', 'PASS_THROUGH'}
        # An open menu keeps clicks and keys to itself but lets the mouse
        # moves through, so any other event means that it is closed or closing.
        if event.type in ('MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'):
            if self._follow(event):
                return {'PASS_THROUGH'}
        elif _menu and event.type in ('WHEELUPMOUSE', 'WHEELDOWNMOUSE',
                                      'TRACKPADPAN'):
            if _menu.still != (float("-inf"), float("inf")):
                _menu_scrolled()
            return {'PASS_THROUGH'}
        elif _menu and not _menu.clicked and event.value == 'RELEASE':
            _menu.clicked = True  # the end of the click that opened it
            return {'PASS_THROUGH'}
        elif _menu and (event.type.startswith('TIMER')
                        or event.type in ('NONE', 'WINDOW_DEACTIVATE')):
            return {'PASS_THROUGH'}
        self.cancel(None)
        return {'FINISHED', 'PASS_THROUGH'}

    def cancel(self, _context):
        global _watcher
        if _watcher is self:
            _watcher = None
            close_menu()
