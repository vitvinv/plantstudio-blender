"""The user's own meshes as leaves, petals, fruit and other plant parts.

The shape is copied into the plant's own parameters (ps_params), so presets,
breeds and .blend files carry it and don't need the mesh it was made from.
"""

import bpy
from bpy.props import EnumProperty, StringProperty

from .core.tdo_parser import Tdo
from .scene_bridge import is_plant

# the longest side in PlantStudio's units; its own leaves have 80 to 250
LENGTH = 150
MAX_TRIANGLES = 2000  # a plant repeats them for every leaf

_items = []  # Blender needs the strings of dynamic enums kept alive


def shape_from_object(obj, depsgraph, name):
    """The object as seen on screen (modifiers, rotation, scale) as a Tdo.

    In Blender the shape grows along +Y with its face to +Z; a PlantStudio
    shape grows along -Y with its face to +Z. Both start at the origin."""
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        mesh.calc_loop_triangles()
        matrix = obj.matrix_world.to_3x3()
        points = [matrix @ v.co for v in mesh.vertices]
        triangles = [tuple(t.vertices) for t in mesh.loop_triangles]
        uvs = None
        if mesh.uv_layers.active:
            at = mesh.uv_layers.active.uv
            uvs = [[tuple(round(c, 4) for c in at[loop].vector)
                    for loop in t.loops] for t in mesh.loop_triangles]
    finally:
        evaluated.to_mesh_clear()
    if not triangles:
        raise ValueError(f"'{obj.name}' has no faces")
    if len(triangles) > MAX_TRIANGLES:
        raise ValueError(
            f"'{obj.name}' has {len(triangles)} triangles and a plant repeats "
            f"them for every part. Add a Decimate modifier to get below "
            f"{MAX_TRIANGLES}")
    size = max(max(axis) - min(axis) for axis in zip(*points))
    if not size:
        raise ValueError(f"'{obj.name}' has no size: all its points are in "
                         f"one place")
    scale = LENGTH / size
    if matrix.determinant() < 0:  # mirrored: the faces would look inwards
        triangles = [t[::-1] for t in triangles]
        uvs = uvs and [corners[::-1] for corners in uvs]
    return Tdo(name,
               [(round(-x * scale, 3), round(-y * scale, 3),
                 round(z * scale, 3)) for x, y, z in points],
               [tuple(i + 1 for i in t) for t in triangles],
               uvs and [[c for uv in corners for c in uv] for corners in uvs])


def _meshes(_self, context):
    """The scene's meshes that aren't plants, selected ones first."""
    found = [o for o in context.view_layer.objects
             if o.type == 'MESH' and not is_plant(o)]
    found.sort(key=lambda o: not o.select_get())
    items = [(o.name, o.name, "") for o in found]
    if items != _items:
        _items[:] = items
    return _items


class PS_OT_shape_from_mesh(bpy.types.Operator):
    bl_idname = "plantstudio.shape_from_mesh"
    bl_label = "Use Your Own Mesh"
    bl_description = ("Pick a mesh of the scene for this part of the plant. "
                      "Model it as seen from the top: it points up (+Y), and "
                      "its origin is where it joins the plant. The size "
                      "sliders set its size")
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    bl_property = "mesh"
    param: StringProperty(options={'HIDDEN'})  # a shape's parameter id
    mesh: EnumProperty(name="Mesh", items=_meshes)

    def invoke(self, context, _event):
        if not _meshes(self, context):
            self.report({'ERROR'}, "Add a mesh to the scene first: a leaf "
                        "that points up (+Y) when you look from the top")
            return {'CANCELLED'}
        context.window_manager.invoke_search_popup(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        from . import param_panel
        name = self.mesh
        if name in param_panel.library_shapes():
            name += " (mesh)"
        try:
            shape = shape_from_object(context.view_layer.objects[self.mesh],
                                      context.evaluated_depsgraph_get(), name)
        except ValueError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        param_panel.set_shape(self.param, shape)
        self.report({'INFO'}, f"{self.mesh}: {len(shape.triangles)} triangles "
                              f"per part")
        return {'FINISHED'}
