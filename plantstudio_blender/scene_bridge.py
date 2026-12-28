"""PlantStudio-Blender bridge from PdPlant data to Blender meshes and materials.

Uses only stable bpy APIs available in Blender 4.2 LTS and 5.x LTS.
"""

import json

import bpy

from .core.factory import create_plant
from .core.growth import PCT_PROP, pct_for_days
from .core.mesh_buffer import MeshBuffer
from .core.turtle import MeshTurtle
from .core.draw import draw_plant, PART_NAMES

COLLECTION_NAME = "PlantStudio Plants"
BACK_NODE = "PlantStudio Back"  # shader of the back side in our materials
STEM_SIDES = 3  # the lightest stem; each plant can have more


def is_plant(obj):
    """True when obj is a PlantStudio plant object (never in bpy-stubbed tests)."""
    return (obj is not None and getattr(obj, "type", None) == 'MESH'
            and "ps_species" in obj)


def plants():
    """All PlantStudio plant objects under the PlantStudio collection tree.

    Users organize plants into sub-collections (per render status etc.);
    walk the tree so reorganizing never silently detaches a plant from
    the rebuild loop. Only the named collection and its descendants are
    scanned — a plant moved outside it stops being managed on purpose.
    """
    root = bpy.data.collections.get(COLLECTION_NAME)
    if root is None:
        return []
    found = []

    def walk(coll):
        for o in coll.objects:
            if is_plant(o):
                found.append(o)
        for child in coll.children:
            walk(child)

    walk(root)
    return found


def ensure_collection(name):
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        # re-fetch by name: linking into the scene may reallocate and the
        # fresh data-block reference can go stale (crash on undo)
        if bpy.context.scene.collection.children.get(name) is None:
            bpy.context.scene.collection.children.link(coll)
    return coll


def _raw_rgba(color):
    return tuple(float(c) / 255.0 for c in color[:3]) + (1.0,)


def color_to_rgba(color, alpha=1.0):
    """PlantStudio 0-255 screen color -> the linear (r, g, b, a) shaders use."""
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
                 for c in _raw_rgba(color)[:3]) + (alpha,)


def _base_color(mat, node="Principled BSDF"):
    """The Base Color socket of a material's shader node, or None."""
    if mat is None or mat.node_tree is None:
        return None
    bsdf = mat.node_tree.nodes.get(node)
    return bsdf.inputs["Base Color"] if bsdf is not None else None


def _shows(socket, rgba):
    return all(abs(a - b) < 1e-4 for a, b in zip(socket.default_value, rgba))


def _set_color(socket, color):
    if not _shows(socket, color_to_rgba(color)):  # writing re-renders
        socket.default_value = color_to_rgba(color)


def _add_back(mat, color):
    """Give the back of the faces its own shader.

    Two shaders and not one with mixed colors: glTF export reads a plain Base
    Color only. It must find the front one, and which shader Blender exports
    depends on its version: the first node (4.x) or the mix's last input
    (5.x). So the front is both, and the mix factor is 1 on the front.
    """
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    front, output = nodes["Principled BSDF"], nodes["Material Output"]
    back = nodes.new("ShaderNodeBsdfPrincipled")
    back.name = back.label = BACK_NODE
    back.inputs["Base Color"].default_value = color_to_rgba(color)
    back.inputs["Roughness"].default_value = \
        front.inputs["Roughness"].default_value
    side = nodes.new("ShaderNodeNewGeometry")
    is_front = nodes.new("ShaderNodeMath")
    is_front.operation = 'SUBTRACT'
    is_front.inputs[0].default_value = 1.0
    mix = nodes.new("ShaderNodeMixShader")
    links.new(side.outputs["Backfacing"], is_front.inputs[1])
    links.new(is_front.outputs[0], mix.inputs[0])
    links.new(back.outputs[0], mix.inputs[1])
    links.new(front.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], output.inputs["Surface"])
    x, y = output.location
    for node, at in ((side, (-780, 260)), (is_front, (-590, 260)),
                     (mix, (-190, 60)), (front, (-520, 60)),
                     (back, (-520, -400))):
        node.location = (x + at[0], y + at[1])


def make_material(name, color, back):
    """Create a Blender material from PlantStudio front and back colors."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    socket = _base_color(mat)
    if socket is not None:
        socket.default_value = color_to_rgba(color)
        socket.node.inputs["Roughness"].default_value = 0.6
        if back != color:
            _add_back(mat, back)
    return mat


def _recolor(mat, old, new):
    """Move a material from its old (front, back) colors to new ones. A side
    the user restyled keeps the user's color."""
    front, back = _base_color(mat), _base_color(mat, BACK_NODE)
    if front is None or mat.library:
        return
    # raw: a washed out color of 0.7 and older
    ours = (_shows(front, color_to_rgba(old[0]))
            or _shows(front, _raw_rgba(old[0])))
    if ours:
        _set_color(front, new[0])
    if back is not None:
        if _shows(back, color_to_rgba(old[1])):
            _set_color(back, new[1])
    elif ours and new[0] != new[1] and len(mat.node_tree.nodes) == 2:
        _add_back(mat, new[1])


def _old_slots(mesh):
    """{"R_G_B": slot} of a plant made by 0.7 or older: one material per
    color, named "<plant>_mat_R_G_B"."""
    return {mat.name.rsplit("_mat_", 1)[1].split(".")[0]: i
            for i, mat in enumerate(mesh.materials)
            if mat is not None and "_mat_" in mat.name}


def upgrade_old_plants():
    """Bring plants of older versions up to date without redrawing them:
    their material colors were washed out, they had no Stem sides setting."""
    for obj in bpy.data.objects:
        if not is_plant(obj) or obj.library:
            continue
        if "ps_stem_sides" not in obj:
            set_stem_sides(obj, STEM_SIDES)
            obj["ps_built_sides"] = STEM_SIDES
        slots = json.loads(obj.get("ps_slots") or "{}")
        colors = [(entry[0], entry[1]) for entry in slots.values()] or [
            (i, name.split("_")) for name, i in _old_slots(obj.data).items()]
        for index, color in colors:
            if index >= len(obj.data.materials):
                continue
            mat = obj.data.materials[index]
            socket = None if mat is None or mat.library else _base_color(mat)
            if socket is not None and _shows(socket, _raw_rgba(color)):
                _set_color(socket, color)


def _sync_materials(obj, mesh, buffer):
    """One material slot per plant part ("leaf", "petiole", ...).

    obj["ps_slots"] maps part -> [slot index, color, back color]. A slot is made
    once and then belongs to the user: whatever material they assign or edit
    survives rebuilds. When the plant's own color for a part changes (unripe
    fruit knob), it reaches the material only while that still has the old
    color, i.e. nobody restyled it.
    shortcut: slots are tracked by index, so deleting or reordering slots in
    Blender's material list shifts the parts after it.
    """
    stored = obj.get("ps_slots")
    slots = json.loads(stored) if stored else {}
    legacy = {} if slots else _old_slots(mesh)
    part_ids = buffer.face_part_ids
    # a part has a single color
    part_colors = dict(zip(part_ids, buffer.face_colors))
    for part_id, color in part_colors.items():
        part = PART_NAMES.get(part_id, "plant")
        color = [int(c) for c in color[:3]]
        back = [int(c) for c in buffer.back_colors.get(part_id, color)[:3]]
        index, *old = slots.get(part, (None, color))
        if index is None:
            index = legacy.get("_".join(map(str, color)))
        if index is None or index >= len(mesh.materials):
            mesh.materials.append(
                make_material(f"{obj.name} {part}", color, back))
            index = len(mesh.materials) - 1
        else:  # before 0.8 there was no back color: it looked like the front
            _recolor(mesh.materials[index], (old[0], old[-1]), (color, back))
        slots[part] = [index, color, back]
    if slots:
        obj["ps_slots"] = json.dumps(slots)
    # an empty write into foreach_set corrupts mesh memory (crash on undo)
    if part_ids and len(mesh.polygons) == len(part_ids):
        slot_of = {pid: slots[PART_NAMES.get(pid, "plant")][0]
                   for pid in part_colors}
        mesh.polygons.foreach_set("material_index",
                                  [slot_of[pid] for pid in part_ids])


def orient_vertices(vertices):
    """PlantStudio grows along +X (turtle forward). Blender's up is +Z.

    Rotate -90° about Y: (x, y, z) -> (-z, y, x). This makes plants
    stand upright in Blender and exports correctly via glTF (Y-up).
    """
    return [(-z, y, x) for (x, y, z) in vertices]


def set_stem_sides(obj, sides):
    obj["ps_stem_sides"] = sides
    obj.id_properties_ui("ps_stem_sides").update(
        min=3, max=20, description="Sides of every stem. More sides are "
                                   "rounder and make a heavier mesh")


def draw_to_buffer(plant, stem_sides, uvs=False, show_hidden=False):
    buffer = MeshBuffer(uvs)
    turtle = MeshTurtle(buffer)
    turtle.stemSides = max(3, min(20, int(stem_sides)))
    turtle.setScale_pixelsPerMm(0.001)  # mm -> meters
    draw_plant(plant, turtle, show_hidden)
    return buffer


def set_smooth(mesh, smooth):
    if len(mesh.polygons):  # empty foreach_set writes corrupt mesh memory
        mesh.polygons.foreach_set("use_smooth",
                                  [smooth] * len(mesh.polygons))
        mesh.update()


def _fill_mesh(obj, mesh, buffer):
    """Write drawn geometry and materials into an empty mesh."""
    # guard: from_pydata with zero polygons leaves the mesh in a state that
    # Blender's undo cannot serialize — crash on the next Ctrl+Z (age-0
    # plants legitimately draw nothing)
    if buffer.faces:
        mesh.from_pydata(orient_vertices(buffer.vertices), [], buffer.faces)
        if buffer.face_uvs:
            layer = mesh.uv_layers.new(name="UVMap")
            layer.uv.foreach_set("vector", [c for corners in buffer.face_uvs
                                            for c in corners])
        if obj.get("ps_smooth"):
            set_smooth(mesh, True)
    mesh.update()
    _sync_materials(obj, mesh, buffer)


def build_mesh_object(plant, name):
    """Build a bpy mesh object from a grown plant."""
    buffer = draw_to_buffer(plant, STEM_SIDES)
    mesh = bpy.data.meshes.new(name)
    if not buffer.faces:
        mesh.use_fake_user = True
    obj = bpy.data.objects.new(name, mesh)
    _fill_mesh(obj, mesh, buffer)
    return obj


def plant_object_name(species, seed):
    return f"{species.replace(' ', '_')}_{seed}"


def build_plant_object(species, seed, day, collection, tdo_library,
                       poses=None):
    """Grow + build + link a plant object. Returns the bpy object."""
    plant = create_plant(species, seed=seed, tdo_library=tdo_library)
    plant.poses = poses or {}
    plant.growTo(day)
    day = plant.age  # growTo clamps to ageAtMaturity (matches original)
    sp_name = getattr(species, "name", "plant")
    name = plant_object_name(sp_name, seed)
    obj = build_mesh_object(plant, name)
    # store metadata
    obj["ps_species"] = sp_name
    obj["ps_seed"] = seed
    obj["ps_day"] = day
    # full-growth day (ageAtMaturity) + 0-100% growth mirror of ps_day
    obj["ps_maturity"] = int(getattr(plant.pGeneral, "ageAtMaturity", 100) or 100)
    obj[PCT_PROP] = pct_for_days(day, obj["ps_maturity"])
    # day/seed the mesh was last built at; refresh handlers rebuild when
    # ps_day/ps_seed/ps_pct (possibly keyframed/animated) differ from these
    obj["ps_built_day"] = day
    obj["ps_built_seed"] = seed
    set_stem_sides(obj, STEM_SIDES)
    obj["ps_built_sides"] = STEM_SIDES
    collection.objects.link(obj)
    return obj


# Meshes swapped out by rebuilds wait here for the idle-timer purge;
# names (not references) so the list never keeps a datablock alive.
_pending_purge = []


def _schedule_purge():
    """Start the purge timer once (noop under bpy-stubbed tests)."""
    try:
        timers = bpy.app.timers
        if getattr(timers, "is_registered", lambda f: False)(_purge_pending_meshes):
            return
        timers.register(_purge_pending_meshes, first_interval=0.5)
    except Exception:
        pass  # stubbed bpy without timers: purge on save handles orphans


def _purge_pending_meshes():
    """Free rebuild-orphaned meshes when nothing holds render references."""
    try:
        rendering = bpy.app.is_job_running("RENDER")
    except AttributeError:  # older Blender / bpy-stubbed tests
        rendering = False
    if rendering:
        return 1.0  # retry after the job finishes
    for name in list(_pending_purge):
        _pending_purge.remove(name)
        mesh = bpy.data.meshes.get(name)
        if mesh is None:
            continue  # already gone (purged on save / file change / undo)
        try:
            if mesh.users == 1 and mesh.use_fake_user:
                mesh.use_fake_user = False  # orphaned empty-mesh holder
            if mesh.users == 0:
                bpy.data.meshes.remove(mesh)
        except (ReferenceError, RuntimeError):
            pass  # freed elsewhere mid-loop; save-time purge catches strays
    return None  # unregister; the next rebuild re-registers


def rebuild_plant_mesh(obj, plant):
    """
    Rebuild the mesh of an existing plant object in place (no new object).
    Returns the MeshBuffer it was made from.

    The object's own mesh datablock is rewritten (clear_geometry +
    from_pydata): no obj.data assignment and no temp meshes. Swapping
    obj.data inside frame_change_post during an F12 render fires
    rna_Object_data_update -> DEG_relations_tag_update while the render
    job's depsgraph is mid-rebuild and crashes Blender (access violation
    in graph_id_tag_update; a fresh-datablock swap was the crash in
    both render crash reports). A geometry-only rewrite is what the
    render loop re-evaluates safely, and it leaves no orphans behind.
    """
    # draw BEFORE clearing: a rebuild that raises mid-draw must leave the
    # previous (correct) mesh, not an empty (vanished) plant
    buffer = draw_to_buffer(plant, obj.get("ps_stem_sides", STEM_SIDES),
                            bool(obj.get("ps_uv")))
    mesh = obj.data
    fresh = mesh is None or mesh.users != 1  # shared/missing data: swap path
    if fresh:
        shared = mesh
        mesh = bpy.data.meshes.new(obj.name + "_tmp")
        for mat in (shared.materials if shared is not None else ()):
            mesh.materials.append(mat)  # ps_slots indexes these
    else:
        mesh.clear_geometry()
    _fill_mesh(obj, mesh, buffer)

    if fresh:  # fallback swap path (object shared/lost its mesh)
        old = obj.data
        obj.data = mesh
        # Defer the free to an idle timer: freeing from inside
        # frame_change_post while a render job — or an EEVEE viewport in
        # rendered shading, which is NOT a RENDER job — still references
        # it leaves dangling render data behind; the timer also reclaims
        # fake-user temp meshes (file bloat).
        if old is not None:
            _pending_purge.append(old.name)
            _schedule_purge()

    return buffer
