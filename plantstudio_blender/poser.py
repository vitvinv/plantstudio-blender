"""Posing in Blender: pick a part of the active plant with the mouse, then
turn, resize or hide it in the panel. What a pose does is in core/posing.py.

The poses are on the plant object as ps_poses (JSON), the number of the
picked part is ps_pose_part. The Pose Parts tool picks; while it is on, the
picked part, the one under the mouse and the hidden ones are drawn over the
plant.
"""

import math
import os
from collections import namedtuple

import bpy
import numpy as np
from bpy.props import BoolProperty, FloatProperty, IntProperty
from bpy.types import Operator, PropertyGroup, WorkSpaceTool

from .animator import (_active_plant, _poison, drawing_key, drawn_plant,
                       grown_plant, growth_key, is_stale, mark_edited)
from .core import posing
from .icons import icon
from .scene_bridge import (STEM_SIDES, draw_to_buffer, is_plant,
                           orient_vertices)

TOOL = "plantstudio.pose_parts"
_BLUE = (0.1, 0.65, 1.0, 0.65)  # orange is the outline of the whole plant
_WHITE = (1.0, 1.0, 1.0, 0.4)
_GRAY = (0.6, 0.6, 0.6, 0.12)
NAMES = {"internode": "Stem", "leaf": "Leaf", "inflorescence": "Flower stalk",
         "flower/fruit": "Flower or fruit", "meristem": "Bud"}


def part_name(part):
    return f"{NAMES.get(part.getName(), part.getName())} {part.partID}"


# ── the posed plant ──

_Posed = namedtuple("_Posed", "plant parts looks")
_posed = (None, None)  # (what it was made from, _Posed)


def posed_plant(obj):
    """The plant as it is drawn now, its parts by number and their looks."""
    global _posed
    key = growth_key(obj) + (obj.get("ps_poses"),)
    if _posed[0] != key:
        plant = grown_plant(obj)
        _posed = (key, _Posed(plant, posing.parts_of(plant),
                              posing.looks_of(plant)))
    return _posed[1]


def _picked():
    """(plant object, _Posed, the picked part or None); None: no plant."""
    obj = _active_plant()
    if obj is None or obj.name in _poison:
        return None
    posed = posed_plant(obj)
    return obj, posed, posed.parts.get(obj.get("ps_pose_part", 0))


def _store(obj, poses):
    if poses:
        obj["ps_poses"] = posing.to_json(poses)
    elif "ps_poses" in obj:
        del obj["ps_poses"]
    mark_edited(obj)
    from .wizard import _ensure_timer, _timer_cb
    _ensure_timer()
    _timer_cb()  # now: the part follows the slider without a delay


# ── sliders of the picked part ──

def _value(key, factor=1):
    """get and set of a property that shows one value of the part's pose."""
    def get(_self):
        picked = _picked()
        look = posing.PLAIN
        if picked and picked[2]:
            look = picked[1].looks.get(picked[2].partID, look)
        return getattr(look, key) * factor if factor != 1 \
            else getattr(look, key)

    def change(_self, value):
        picked = _picked()
        if picked is None or picked[2] is None:
            return
        obj, posed, part = picked
        plant = grown_plant(obj)  # with the poses that are stored now
        if factor != 1:
            value = round(value / factor, 2)
        posing.set_value(plant, part, key, value)
        _store(obj, plant.poses)
    # not animatable: a keyframe would change whatever part is picked
    return {"get": get, "set": change, "options": set()}


def _angle(name, key, description):
    return FloatProperty(
        name=name, description=description, subtype='ANGLE',
        soft_min=-math.pi, soft_max=math.pi, step=100,
        **_value(key, math.radians(1)))


def _percent(name, key, description):
    return FloatProperty(
        name=name, description=description, subtype='PERCENTAGE', min=0,
        max=10000, soft_max=300, precision=0, **_value(key))


class PSPose(PropertyGroup):
    is_open: BoolProperty(description="Show or hide the posing settings")
    twist: _angle("Twist", "x", "Turn the part around its own stem")
    bend: _angle("Bend", "z", "Bend the part up or down")
    sideways: _angle("Bend sideways", "y", "Bend the part to the side")
    scale: _percent("Size", "scale",
                    "Size of the leaf, petals, fruit or other 3D objects")
    length: _percent("Stem length", "length", "Length of the part's stem")
    width: _percent("Stem width", "width", "Width of the part's stem")
    above: BoolProperty(
        name="Resize everything above too",
        description="The size also changes what grows on this part",
        **_value("above"))
    hide: BoolProperty(
        name="Hide", description="Don't draw this part and what grows on it",
        **_value("hide"))


def draw_section(layout, context, section):
    """The Posing section of the panel. section draws a section inside it."""
    header, layout = layout.panel_prop(context.scene.ps_pose, "is_open")
    header.label(text="Posing", icon_value=icon("pose"))
    picked = _picked() if layout else None
    if picked is None:
        return
    obj, posed, part = picked
    layout.operator("plantstudio.pose_tool", icon='RESTRICT_SELECT_OFF',
                    depress=tool_is_on(context))
    if part:
        sliders = context.scene.ps_pose
        kind = part.getName()
        has_stem = kind not in ("flower/fruit", "meristem")
        col = layout.column(align=True)
        col.label(text=part_name(part))
        for name in ("twist", "bend", "sideways"):
            col.prop(sliders, name)
        col = layout.column(align=True)
        if kind != "internode" or sliders.above:
            col.prop(sliders, "scale", text="Size of leaves and flowers"
                     if kind == "internode" else "Size")
        if has_stem:
            col.prop(sliders, "length")
            col.prop(sliders, "width")
        if kind in ("internode", "inflorescence"):
            layout.prop(sliders, "above")
        layout.prop(sliders, "hide")
    elif tool_is_on(context):
        layout.label(text="Click a part of the plant.", icon='INFO')

    poses = posing.from_json(obj.get("ps_poses"))
    if not poses:
        return
    fitting = [number for number in sorted(poses)
               if posing.fits(poses[number], posed.parts.get(number))]
    body = section(layout, "ps_posed_parts", f"Changed parts: {len(fitting)}")
    if body:
        col = body.column(align=True)
        for number in fitting:
            row = col.row(align=True)
            look = posed.looks.get(number, posing.PLAIN)
            row.operator("plantstudio.pick_part",
                         text=part_name(posed.parts[number]),
                         icon='HIDE_ON' if look.hide else 'NONE',
                         depress=part is posed.parts[number]).part = number
            row.operator("plantstudio.reset_pose", text="",
                         icon='X').part = number
        body.operator("plantstudio.reset_pose", text="Reset All").part = 0
    waiting = len(poses) - len(fitting)
    if waiting:
        col = layout.column(align=True)
        col.label(text=f"Not on the plant now: {waiting}.", icon='INFO')
        col.label(text="They need their age, seed and shape.")


# ── what the mouse points at ──

class _Shape:
    """The drawn plant, and what each triangle belongs to. The hidden parts
    are in it as well."""

    def __init__(self, obj):
        self.points, self.faces, self.owners = self._arrays(drawn_plant(obj))
        self.hidden = {number for number, look
                       in posed_plant(obj).looks.items() if look.hide}
        if self.hidden:
            points, faces, owners = self._arrays(draw_to_buffer(
                grown_plant(obj), obj.get("ps_stem_sides", STEM_SIDES),
                show_hidden=True))
            hidden = np.isin(owners, list(self.hidden))
            self.faces = np.vstack((self.faces,
                                    faces[hidden] + len(self.points)))
            self.owners = np.append(self.owners, owners[hidden])
            self.points = np.vstack((self.points, points))
        self._tree = None

    @staticmethod
    def _arrays(buffer):
        starts = [first for first, _ in buffer.owners] + [len(buffer.faces)]
        owners = np.repeat([number for _, number in buffer.owners],
                           np.diff(starts)).astype(int)
        return (np.array(orient_vertices(buffer.vertices),
                         dtype=np.float32).reshape(-1, 3),
                np.array(buffer.faces, dtype=int).reshape(-1, 3), owners)

    def corners(self, numbers):
        """Corner points of the triangles of these parts."""
        return self.points[self.faces[np.isin(self.owners, list(numbers))]
                           ].reshape(-1, 3)

    def part_on_ray(self, start, direction):
        """Number of the first part on a ray, 0 for none. A hidden part only
        counts when nothing else is behind it."""
        if self._tree is None:
            from mathutils.bvhtree import BVHTree
            self._tree = BVHTree.FromPolygons(
                self.points.tolist(), self.faces.tolist(),
                all_triangles=True)
        found = 0
        direction = direction.normalized()
        # begin next to the plant: an orthographic view begins 500 m away,
        # where rounding mixes up parts that touch
        size = float(np.linalg.norm(self.points, axis=1).max(initial=0))
        start = start + direction * max(0, -start.dot(direction) - size - 1)
        for _ in range(100):
            at, _normal, face, _distance = self._tree.ray_cast(start,
                                                               direction)
            if at is None:
                break
            number = int(self.owners[face])
            if number not in self.hidden:
                return number
            found = found or number
            start = at + direction * 1e-5
        return found


_shape_of = (None, None, "")  # (what it was made from, _Shape, plant's name)


def _shape(obj):
    """What the mesh of the plant shows. After an edit that is the old shape
    until the timer rebuilds the mesh: the colors must not run ahead of it."""
    global _shape_of
    key = drawing_key(obj)
    if _shape_of[0] != key and not (
            _shape_of[2] == obj.name
            and is_stale(obj, max(0, int(obj.get("ps_day", 0))))):
        _shape_of = (key, _Shape(obj), obj.name)
    return _shape_of[1]


# stems are thin: around the mouse is good enough (pixels, nearest first)
_AROUND = [(0, 0)] + [(r * math.cos(a * math.pi / 4),
                       r * math.sin(a * math.pi / 4))
                      for r in (3, 6) for a in range(8)]


def _ray(context, x, y):
    from bpy_extras import view3d_utils
    where = (context.region, context.region_data, (x, y))
    return (view3d_utils.region_2d_to_origin_3d(*where),
            view3d_utils.region_2d_to_vector_3d(*where))


def _part_at(context, obj, event):
    """Number of the plant's part under the mouse, 0 for none."""
    if obj is None or obj.name in _poison or not obj.visible_get():
        return 0
    shape = _shape(obj)
    to_plant = obj.matrix_world.inverted_safe()
    scale = context.preferences.system.ui_scale
    for dx, dy in _AROUND:
        start, direction = _ray(context, event.mouse_region_x + dx * scale,
                                event.mouse_region_y + dy * scale)
        number = shape.part_on_ray(to_plant @ start,
                                   to_plant.to_3x3() @ direction)
        if number:
            return number
    return 0


def _plant_at(context, event):
    """The plant under the mouse, or None."""
    start, direction = _ray(context, event.mouse_region_x,
                            event.mouse_region_y)
    hit = context.scene.ray_cast(context.evaluated_depsgraph_get(), start,
                                 direction)
    return hit[4].original if hit[0] and is_plant(hit[4]) else None


# ── the tool ──

_pointed = ("", 0)  # (plant object's name, part number) under the mouse
_tool_before = "builtin.select_box"


def _tool(context):
    if context.mode != 'OBJECT' or context.workspace is None:
        return ""
    tool = context.workspace.tools.from_space_view3d_mode('OBJECT')
    return tool.idname if tool else ""


def tool_is_on(context):
    return _tool(context) == TOOL


class PS_OT_pose_tool(Operator):
    bl_idname = "plantstudio.pose_tool"
    bl_label = "Pick a Part"
    bl_description = ("Click a leaf, flower or stem in the viewport, then "
                      "turn, resize or hide it here. H hides the picked part, "
                      "Esc ends")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        global _tool_before
        if tool_is_on(context):
            bpy.ops.wm.tool_set_by_id(name=_tool_before)
        else:
            _tool_before = _tool(context) or _tool_before
            bpy.ops.wm.tool_set_by_id(name=TOOL)
        return {'FINISHED'}


class PS_OT_point_at_part(Operator):
    """Highlights the part under the mouse"""
    bl_idname = "plantstudio.point_at_part"
    bl_label = "Point at Part"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        global _pointed
        obj = _active_plant()
        number = _part_at(context, obj, event)
        pointed = (obj.name, number) if number else ("", 0)
        if pointed != _pointed:
            _pointed = pointed
            context.area.tag_redraw()
        return {'PASS_THROUGH'}


class PS_OT_pick_part(Operator):
    bl_idname = "plantstudio.pick_part"
    bl_label = "Pick Part"
    bl_description = "Change this part"
    bl_options = {'UNDO', 'INTERNAL'}
    part: IntProperty(options={'SKIP_SAVE'})

    def invoke(self, context, event):
        if self.properties.is_property_set("part"):  # a row of the panel
            return self.execute(context)
        obj = _active_plant()
        self.part = _part_at(context, obj, event)
        if not self.part:
            other = _plant_at(context, event)
            if other and other != obj:
                for selected in context.selected_objects:
                    selected.select_set(False)
                other.select_set(True)
                context.view_layer.objects.active = other
                self.part = _part_at(context, other, event)
        return self.execute(context)

    def execute(self, context):
        obj = _active_plant()
        if obj is None:
            return {'CANCELLED'}
        obj["ps_pose_part"] = self.part
        if self.part:
            context.scene.ps_pose.is_open = True
        for area in context.screen.areas if context.screen else ():
            if area.type == 'VIEW_3D':
                area.tag_redraw()
        return {'FINISHED'}


class PS_OT_hide_part(Operator):
    bl_idname = "plantstudio.hide_part"
    bl_label = "Hide Part"
    bl_description = "Hide the picked part, or show it again"
    bl_options = {'UNDO', 'INTERNAL'}

    def execute(self, context):
        picked = _picked()
        if not (picked and picked[2]):  # no poll: X would go on to Blender
            self.report({'INFO'}, "Click a part first")
            return {'CANCELLED'}
        pose = context.scene.ps_pose
        pose.hide = not pose.hide
        return {'FINISHED'}


class PS_OT_reset_pose(Operator):
    bl_idname = "plantstudio.reset_pose"
    bl_label = "Reset Pose"
    bl_description = "Undo the changes of this part"
    bl_options = {'UNDO', 'INTERNAL'}
    part: IntProperty(options={'SKIP_SAVE'})  # 0: every part

    @classmethod
    def description(cls, _context, properties):
        return cls.bl_description if properties.part else \
            "Undo the changes of all parts"

    def execute(self, _context):
        obj = _active_plant()
        if obj is None:
            return {'CANCELLED'}
        poses = posing.from_json(obj.get("ps_poses"))
        if self.part:
            poses.pop(self.part, None)
        else:
            poses.clear()
        _store(obj, poses)
        return {'FINISHED'}


class PoseTool(WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = TOOL
    bl_label = "Pose Plant Parts"
    bl_description = ("Click a leaf, flower or stem of a plant, then turn, "
                      "resize or hide it in the PlantStudio-Blender panel")
    bl_icon = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "data", "icons", "pose_tool")
    bl_cursor = 'DEFAULT'
    bl_keymap = (
        ("plantstudio.point_at_part",
         {"type": 'MOUSEMOVE', "value": 'ANY', "any": True}, None),
        ("plantstudio.pick_part",
         {"type": 'LEFTMOUSE', "value": 'PRESS'}, None),
        # X and Del would delete the whole plant
        ("plantstudio.hide_part", {"type": 'H', "value": 'PRESS'}, None),
        ("plantstudio.hide_part", {"type": 'X', "value": 'PRESS'}, None),
        ("plantstudio.hide_part", {"type": 'DEL', "value": 'PRESS'}, None),
        ("plantstudio.pose_tool", {"type": 'ESC', "value": 'PRESS'}, None),
    )

    def draw_settings(context, layout, _tool):
        picked = _picked()
        if picked and picked[2]:
            layout.label(text=part_name(picked[2]))
        else:
            layout.label(text="Click a part of a plant")


def _draw_parts():
    """Drawn over the plant while the tool is on."""
    context = bpy.context
    if not tool_is_on(context):
        return
    obj = _active_plant()
    if obj is None or obj.name in _poison or not obj.visible_get():
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    shape = _shape(obj)
    picked = {obj.get("ps_pose_part", 0)}
    pointed = {_pointed[1]} if _pointed[0] == obj.name else set()
    view = context.region_data
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    lines = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    # with the 2D things: they are over the plant's selection outline
    with gpu.matrix.push_pop(), gpu.matrix.push_pop_projection():
        gpu.matrix.load_matrix(view.view_matrix @ obj.matrix_world)
        gpu.matrix.load_projection_matrix(view.window_matrix)
        for numbers, color in ((shape.hidden, _GRAY),
                               (pointed - picked, _WHITE), (picked, _BLUE)):
            corners = shape.corners(numbers) if numbers else ()
            if len(corners):
                shader.uniform_float("color", color)
                batch_for_shader(shader, 'TRIS', {"pos": corners}).draw(shader)
                if numbers is shape.hidden:
                    continue
                # thin leaves and stems would drown in the outline
                lines.uniform_float("color", color)
                lines.uniform_float("lineWidth", 2.5)
                lines.uniform_float("viewportSize",
                                    gpu.state.viewport_get()[2:])
                edges = corners.reshape(-1, 3, 3)[:, [0, 1, 1, 2, 2, 0]]
                batch_for_shader(lines, 'LINES', {
                    "pos": edges.reshape(-1, 3)}).draw(lines)
    gpu.state.blend_set('NONE')


_handler = None


def start():
    global _handler
    bpy.utils.register_tool(PoseTool, separator=True)
    _handler = bpy.types.SpaceView3D.draw_handler_add(
        _draw_parts, (), 'WINDOW', 'POST_PIXEL')


def stop():
    global _handler, _posed, _shape_of
    _posed = (None, None)
    _shape_of = (None, None, "")
    if _handler is None:
        return
    bpy.types.SpaceView3D.draw_handler_remove(_handler, 'WINDOW')
    _handler = None
    bpy.utils.unregister_tool(PoseTool)
