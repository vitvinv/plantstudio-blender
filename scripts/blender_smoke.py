"""Smoke test in real Blender: the user's main flows, end to end.

The pytest suite stubs bpy, so it cannot see errors that only Blender raises
(a menu that fails to draw, a property that rejects a value). Run this before
a release:

    blender -b --factory-startup --python-exit-code 1 --python scripts/blender_smoke.py

Uses a throwaway home folder: your own ~/.plantstudio is never touched.
"""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
from types import SimpleNamespace

HOME = tempfile.mkdtemp(prefix="plantstudio_smoke_")
os.environ["HOME"] = os.environ["USERPROFILE"] = HOME  # before the addon import
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.dont_write_bytecode = True

import bpy  # noqa: E402

import plantstudio_blender  # noqa: E402

plantstudio_blender.register()
from plantstudio_blender import (animator, operators, param_panel,  # noqa: E402
                                 picker, scene_bridge, ui_panel, wizard)

PS = bpy.ops.plantstudio
SCENE = bpy.context.scene
assert operators.USER_PRESETS_DIR.startswith(HOME), "would touch real presets"


def active():
    return bpy.context.view_layer.objects.active


def select(*objs):
    for obj in list(bpy.context.selected_objects):
        obj.select_set(False)
    for obj in objs:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]


def add(species, day=None):
    PS.load_preset(species_name=species, preset_name="", breed_name="")
    obj = active()
    obj["ps_seed"] = 280  # new plants get a random one
    if day is not None:
        obj["ps_day"] = day
    animator.refresh_stale_plants()
    return obj


def breed(*parents):
    """Breed the parents; returns the offspring."""
    before = set(bpy.data.objects)
    select(*parents)
    PS.breed()
    return [o for o in bpy.data.objects if o not in before]


def set_knob(obj, knob, value):
    knobs = json.loads(obj["ps_knobs"])
    knobs[knob] = value
    obj["ps_knobs"] = json.dumps(knobs)
    obj["ps_built_day"] = -1
    animator.refresh_stale_plants()


def shape(obj):
    return (len(obj.data.vertices), len(obj.data.polygons))


class Row:
    """One button: sets real operator properties, and remembers them (Blender
    hands out the same properties object for every button)."""

    def __init__(self, idname):
        self.__dict__["op"] =             bpy.types.WindowManager.operator_properties_last(idname)

    def __setattr__(self, name, value):
        setattr(self.op, name, value)
        self.__dict__[name] = value


class FakeLayout:
    def __init__(self):
        self.rows = {}  # text -> Row
        self.clicks = 0

    def operator(self, idname, text="", **_kw):
        self.rows[text] = Row(idname)
        self.clicks += 1
        return self.rows[text]

    def menu(self, idname, **_kw):
        assert hasattr(bpy.types, idname), f"{idname} is not registered"

    def column(self, **_kw):
        return self

    grid_flow = box = row = column

    def prop(self, *_args, **_kw):
        pass

    label = separator = template_icon = prop


def load(group, name):
    """Click a plant's row in the Add Plant menu."""
    layout = FakeLayout()
    picker._make_group_draw(group, False)(SimpleNamespace(layout=layout),
                                          bpy.context)
    op = layout.rows[name]
    PS.load_preset(**{key: getattr(op, key) for key in (
        "species_name", "preset_name", "preset_category", "breed_name")})
    return active()


def test_menus_and_gallery_draw():
    PS.save_preset(preset_name="mine", category="NEW", new_category="Cat")
    select(breed(active())[0])
    PS.save_preset(preset_name="kid", category="NEW")
    for apply in (False, True):
        layout = FakeLayout()
        picker._draw_menu(layout, apply)
        assert layout.rows[picker.DEFAULT].apply == apply
        for group, plants in picker.plant_groups().items():
            layout = FakeLayout()
            picker.PS_OT_gallery.draw(SimpleNamespace(
                layout=layout, group=group, apply=apply), bpy.context)
            assert layout.clicks == len(plants)
            assert layout.rows[" "].apply == apply
    assert picker.welcome_picture(200)
    assert load("Wildflowers", "thistle")["ps_species"] == "thistle"
    assert load("Cat", "mine")["ps_species"] == "mine"
    assert load(picker.BREEDS, "kid")["ps_custom_name"] == "kid"
    PS.load_preset()
    assert active()["ps_base_species"] == ""


def test_icons_have_blenders_size_and_colour():
    from plantstudio_blender import icons
    themes = bpy.context.preferences.themes
    size = 20
    icons.free_pictures()
    # Blender without a window has a ui_scale of 0
    icons.bpy = SimpleNamespace(context=SimpleNamespace(
        preferences=SimpleNamespace(
            themes=themes, system=SimpleNamespace(ui_scale=1.25))))
    try:
        for name in ("dice", "stages", icons.OTHER_GROUP, *icons.STEPS,
                     *icons.GROUPS.values()):
            icons.icon(name)
    finally:
        icons.bpy = bpy
    assert len(icons.STEPS) == len(wizard.STEP_NAMES)
    text = themes[0].user_interface.wcol_tool.text
    for picture in icons._icons.values():
        assert tuple(picture.icon_size) == (size, size)
        pixels = list(picture.icon_pixels_float)
        assert abs(max(pixels[0::4]) - text[0] * max(pixels[3::4])) < 0.01
        assert 0.1 < sum(pixels[3::4]) / size ** 2 < 0.5


def test_menu_row_under_the_mouse():
    names = picker.plant_groups()["Wildflowers"]
    picker._menu = SimpleNamespace(unit=1, height=20, left=500, right=700)
    try:
        for scrolled in (0, 2):
            picker._place_plants("Wildflowers", 400, 300, 900, scrolled)
            for x, y, row in ((400, 399, 0), (800, 381, 0), (400, 379, 1)):
                assert picker._plant_at(x, y) == (
                    "Wildflowers", *names[row + scrolled])
            assert picker._plant_at(600, 390) is None  # the first menu
            assert picker._plant_at(290, 390) is None
            assert picker._plant_at(
                400, 399 - 20 * (len(names) - scrolled)) is None
    finally:
        picker._menu = None


def test_every_plant_has_a_picture():
    for group, plants in picker.plant_groups().items():
        for name, prop in plants:
            picture = picker._picture(group, name, prop)
            assert tuple(picture.image_size) == (256, 256), name


def test_saved_plant_pictures():
    add("Daylily")
    PS.save_preset(preset_name="mine", category="NEW", new_category="Cat")
    path = os.path.join(operators.USER_PRESETS_DIR, "Cat", "mine.png")
    assert picker._picture("Cat", "mine", "preset_name")
    before = open(path, "rb").read()
    set_knob(active(), "knob_leaf_scale", 200.0)
    PS.save_preset(preset_name="mine", category="NEW", new_category="Cat")
    os.utime(path, (1, 1))  # both saves can fall into one clock tick
    assert picker._picture("Cat", "mine", "preset_name")
    assert open(path, "rb").read() != before, "saved again, old picture"
    # a file that can't be drawn has no picture, nothing worse
    bad = os.path.join(operators.BREEDS_DIR, "bad.json")
    with open(bad, "w") as f:
        f.write("{")
    with contextlib.redirect_stderr(io.StringIO()):
        assert picker._picture(picker.BREEDS, "bad", "breed_name") is None
    os.remove(bad)


def test_saved_preset_loads():
    obj = add("Daylily")
    set_knob(obj, "knob_leaf_scale", 90.0)
    obj["ps_day"] = 33
    PS.save_preset(preset_name="big", category="NEW", new_category="Cat")
    PS.load_preset(species_name="", preset_name="big", preset_category="Cat",
                   breed_name="")
    assert active()["ps_base_species"] == "Daylily"
    assert json.loads(active()["ps_knobs"])["knob_leaf_scale"] == 90.0
    assert active()["ps_day"] == 33


def test_new_plant_goes_to_the_cursor():
    SCENE.cursor.location = (1, 2, 3)
    first, second = add("Daylily"), add("rose")
    assert tuple(second.location) == (1, 2, 3)
    assert bpy.context.selected_objects == [second], first
    SCENE.cursor.location = (0, 0, 0)


def test_apply_keeps_place_growth_and_animation():
    obj, other = add("Daylily", 50), add("rose")
    obj.location = (5, 6, 7)
    obj["ps_pct"] = 50.0
    obj.keyframe_insert('["ps_pct"]', frame=1)
    animator.refresh_stale_plants()
    seed = obj["ps_seed"]
    other.name = "my rose"
    select(obj, other)
    PS.load_preset(species_name="blue star grass", apply=True)
    assert obj.name.startswith("blue_star_grass_") and other.name == "my rose"
    for plant in (obj, other):
        assert plant["ps_species"] == "blue star grass"
        assert plant["ps_maturity"] == 26
    assert obj["ps_day"] == 13, obj["ps_day"]
    assert (tuple(obj.location), obj["ps_seed"]) == ((5, 6, 7), seed)
    assert animator.is_growth_animated(obj)
    select(obj)
    PS.save_preset(preset_name="kid2", category="NEW", new_category="Cat")
    kid = breed(obj)[0]
    select(kid)
    PS.save_preset(preset_name="kid2", category="NEW")
    select(other)
    PS.load_preset(breed_name="kid2", apply=True)
    assert other["ps_custom_params"] == kid["ps_custom_params"]
    PS.load_preset(species_name="rose", breed_name="", apply=True)
    assert "ps_custom_params" not in other


def test_random_seed_and_smooth_act_on_all_selected():
    a, b, c = add("Daylily"), add("rose"), add("clover")
    select(a, b)
    PS.toggle_smooth()
    PS.random_seed()
    assert c["ps_seed"] == 280 and (a["ps_seed"], b["ps_seed"]) != (280, 280)
    assert a["ps_built_seed"] == a["ps_seed"]
    for obj, smooth in ((a, True), (b, True), (c, False)):
        assert all(p.use_smooth == smooth for p in obj.data.polygons)
    PS.toggle_smooth()
    assert not any(p.use_smooth for p in a.data.polygons)


def test_convert_to_mesh():
    obj = add("Daylily")
    before = shape(obj)
    for path, index in (('["ps_day"]', -1), ("location", 0)):
        obj.keyframe_insert(path, index=index, frame=1)
    obj.driver_add('["ps_pct"]')
    PS.convert_to_mesh()
    assert not [k for k in obj.keys() if k.startswith("ps_")]
    assert [f.data_path for f in animator.action_fcurves(obj)] == ["location"]
    assert not obj.animation_data.drivers
    assert obj not in animator._plants() and shape(obj) == before


def test_breeding_row():
    parent = add("Daylily", 40)
    parent.location = (3, 1, 0)
    first, second = breed(parent), breed(parent)
    assert bpy.context.selected_objects == [parent] and active() == parent
    assert all(k["ps_day"] <= 40 and k["ps_day"] > 20 for k in first + second)
    assert first[0]["ps_custom_params"] != second[0]["ps_custom_params"]
    bpy.context.view_layer.update()
    row = [operators._x_range(o) for o in [parent] + first + second]
    assert all(left[1] < right[0] for left, right in zip(row, row[1:])), row
    assert all(abs(k.location.y - 1) < 1e-6 for k in first + second)
    SCENE.ps_breeder.in_row = False
    SCENE.cursor.location = (9, 9, 9)
    assert all(tuple(k.location) == (9, 9, 9) for k in breed(parent))
    SCENE.cursor.location = (0, 0, 0)
    SCENE.ps_breeder.in_row = True


def test_wizard_sliders_have_real_types():
    knobs = SCENE.ps_wizard_knobs
    obj = add("tomato")  # compound leaves
    wizard.load_knobs_from_params(operators.base_species_for_object(obj), knobs)
    params = operators.params_for_object(obj)
    assert knobs.knob_leaflets == params.pLeaf.compoundNumLeaflets > 1
    assert isinstance(knobs.knob_leaflets, int)
    assert isinstance(knobs.knob_pinnate, bool)
    knobs.knob_pinnate = not knobs.knob_pinnate  # saves onto the active plant
    assert json.loads(obj["ps_knobs"])["knob_pinnate"] == float(knobs.knob_pinnate)
    before = shape(obj)
    animator.refresh_stale_plants()
    assert obj["ps_built_day"] == obj["ps_day"], before


def test_sliders_hold_every_species():
    """A slider that clips a species' value would deform the plant on the
    first touch of any other slider."""
    knobs = SCENE.ps_wizard_knobs
    clipped = []
    for species in operators.get_library()[0].species:
        own = wizard._knobs_to_dict(wizard.load_knobs_to_namespace(species))
        wizard.load_knobs_from_params(species, knobs)
        for knob, value in wizard._knobs_to_dict(knobs).items():
            if isinstance(value, float) and \
                    abs(value - own[knob]) > 1e-4 * max(1.0, abs(value)):
                clipped.append((species.name, knob, own[knob]))
    # fuchsia ships a probability of 30; anything above 1 means 1
    assert clipped == [("fuchsia", "knob_determinate", 30.0)], clipped


def test_zero_sliders_still_draw():
    for knob in ("knob_flr_main", "knob_petals", "knob_petal_scale",
                 "knob_leaf_scale"):
        obj = add("Daylily")
        set_knob(obj, knob, 0.0)
        assert obj.name not in animator._poison, animator._poison
        assert shape(obj)[1] > 0, knob


def test_export_params_only_when_needed():
    folder = os.path.join(HOME, "params_export")
    SCENE.ps_props.export_dir = folder
    for plant in animator._plants():
        bpy.data.objects.remove(plant)
    plain, edited = add("Daylily"), add("rose")
    # touching the wizard saves every slider, rounded to 32-bit floats
    select(plain)
    wizard.load_knobs_from_obj(plain, SCENE.ps_wizard_knobs)
    wizard.save_knobs_to_obj(plain, SCENE.ps_wizard_knobs)
    set_knob(edited, "knob_petals", 9.0)
    kid = breed(plain)[0]
    PS.export_plant_config()
    read = lambda name: json.load(open(os.path.join(folder, name)))  # noqa: E731
    assert set(read("daylily_280.json")) == {"plant_id", "species", "seed",
                                             "planted_date"}
    assert read("rose_280.json")["params"]
    slug = operators._plant_id(kid["ps_species"], kid["ps_seed"])
    assert read(slug + ".json")["params"]


def test_preset_named_like_a_species_stays_itself():
    PS.load_preset()
    PS.save_preset(preset_name="clover", category="NEW", new_category="Cat")
    PS.load_preset(species_name="", preset_name="clover", preset_category="Cat",
                   breed_name="")
    before = shape(active())
    animator.rebuild_plant_at_day(active())
    assert shape(active()) == before


def test_mutation_changes_shape():
    breeder = SCENE.ps_breeder
    parent = add("Daylily")
    select(parent)
    before = operators.params_for_object(parent).pLeaf.petioleAngle
    assert before  # mutation is proportional: zero stays zero
    for percent, mutates in ((0, False), (100, True)):
        breeder.mutation_scale = percent
        kid = breed(parent)[0]
        after = operators.params_for_object(kid).pLeaf.petioleAngle
        assert (after != before) == mutates, percent
    breeder.mutation_scale = 100


def test_strategy_survives_browsing_sections():
    breeder = SCENE.ps_breeder
    breeder.strategy_json = ""
    breeder.section = "2"
    assert breeder.section_mutation == 60
    breeder.section_mutation = 80
    breeder.section_weight = 30
    breeder.mutation_scale = 50
    for section in "3232":
        breeder.section = section
    assert (breeder.section_mutation, breeder.section_weight) == (80, 30)
    assert operators.get_breeder_strategy(breeder).mutationStrengths[2] == 40
    PS.breed_strategy_save(strategy_name="s")
    breeder.section_mutation = 10
    PS.breed_strategy_load(strategy_name="s")
    assert breeder.section_mutation == 80, "sliders must show the loaded values"
    breeder.strategy_json = ""
    breeder.mutation_scale = 100


def test_edited_breed_keeps_edits():
    kid = breed(add("Daylily"))[0]
    select(kid)
    set_knob(kid, "knob_leaf_scale", 150.0)
    assert operators.params_for_object(kid).leafTdoParams.scaleAtFullSize == 150
    PS.save_preset(preset_name="edited", category="NEW")
    PS.load_preset(species_name="", preset_name="", breed_name="edited")
    loaded = active()
    loaded["ps_seed"] = kid["ps_seed"]
    loaded["ps_day"] = kid["ps_day"]
    animator.refresh_stale_plants()
    assert json.loads(loaded["ps_knobs"])["knob_leaf_scale"] == 150.0
    assert shape(loaded) == shape(kid)


def test_first_rebuild_changes_nothing():
    for species in ("knobbly plant", "pretty purple plant", "Daylily"):
        obj = add(species)
        before = shape(obj)
        animator.rebuild_plant_at_day(obj)
        assert shape(obj) == before, species


def test_user_materials_survive():
    obj = add("Daylily")
    mine = bpy.data.materials.new("mine")
    slot = json.loads(obj["ps_slots"])["leaf"][0]
    obj.data.materials[slot] = mine
    obj.name = "renamed"
    counts = []
    for day in (30, 0, 100) * 2:  # leaves vanish and come back
        obj["ps_day"] = day
        animator.refresh_stale_plants()
        counts.append(len(bpy.data.materials))
    assert obj.data.materials[slot] == mine
    leaves = sum(p.material_index == slot for p in obj.data.polygons)
    assert leaves, "leaf faces must point at the leaf slot"
    assert counts[2] == counts[5], "repeated rebuilds must not add materials"
    copy = obj.copy()  # linked duplicate: shares the mesh until rebuilt
    obj.users_collection[0].objects.link(copy)
    animator.rebuild_plant_at_day(copy)
    assert copy.data != obj.data and copy.data.materials[slot] == mine


def test_fruit_color_knob_recolors():
    obj = add("knobbly plant", 40)
    slots = json.loads(obj["ps_slots"])
    assert "unripe fruit" in slots, slots
    mat = obj.data.materials[slots["unripe fruit"][0]]
    base = mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"]
    set_knob(obj, "knob_fruit_unripe_color", [1.0, 0.0, 0.0])
    assert tuple(base.default_value)[:3] == (1.0, 0.0, 0.0)
    base.default_value = (0.0, 0.0, 1.0, 1.0)  # the user restyles it
    set_knob(obj, "knob_fruit_unripe_color", [0.0, 1.0, 0.0])
    assert tuple(base.default_value)[:3] == (0.0, 0.0, 1.0)


def test_old_file_materials_are_reused():
    obj = add("Daylily")
    r, g, b = json.loads(obj["ps_slots"])["leaf"][1]
    del obj["ps_slots"]
    obj.data.materials.clear()
    old = bpy.data.materials.new(f"Daylily_1_mat_{r}_{g}_{b}")
    obj.data.materials.append(old)
    animator.rebuild_plant_at_day(obj)
    slot = json.loads(obj["ps_slots"])["leaf"][0]
    assert obj.data.materials[slot] == old


def leaf_material(obj):
    return obj.data.materials[json.loads(obj["ps_slots"])["leaf"][0]]


def shown(mat, node="Principled BSDF"):
    return tuple(mat.node_tree.nodes[node].inputs["Base Color"].default_value)


def test_old_files_get_right_colors_and_keep_their_stems():
    obj, mine = add("Daylily"), add("rose")
    color = json.loads(obj["ps_slots"])["leaf"][1]
    raw = scene_bridge._raw_rgba(color)
    right = scene_bridge.color_to_rgba(color)
    for plant in (obj, mine):  # back to what 0.7 made
        mat = leaf_material(plant)
        nodes = mat.node_tree.nodes
        for node in list(nodes):
            if node.name not in ("Principled BSDF", "Material Output"):
                nodes.remove(node)
        mat.node_tree.links.new(nodes["Principled BSDF"].outputs[0],
                                nodes["Material Output"].inputs[0])
        slots = {k: v[:2] for k, v in json.loads(plant["ps_slots"]).items()}
        plant["ps_slots"] = json.dumps(slots)
        del plant["ps_stem_sides"], plant["ps_built_sides"]
    base = lambda o: leaf_material(o).node_tree.nodes[  # noqa: E731
        "Principled BSDF"].inputs["Base Color"]
    base(obj).default_value = raw
    base(mine).default_value = (0.9, 0.1, 0.7, 1)  # restyled by the user
    before = shape(obj)
    for _ in range(2):  # opening the file again must not convert twice
        scene_bridge.upgrade_old_plants()
        assert all(abs(a - b) < 1e-4 for a, b in zip(base(obj).default_value,
                                                     right))
    assert obj["ps_stem_sides"] == 3 and shape(obj) == before
    for plant in (obj, mine):
        animator.rebuild_plant_at_day(plant)
    assert scene_bridge.BACK_NODE in leaf_material(obj).node_tree.nodes
    assert len(leaf_material(mine).node_tree.nodes) == 2
    assert abs(base(mine).default_value[0] - 0.9) < 1e-4


def test_leaf_has_two_sides():
    obj = add("Daylily")
    params = operators.params_for_object(obj).leafTdoParams
    assert params.faceColor != params.backfaceColor
    mat = leaf_material(obj)
    for node, color in (("Principled BSDF", params.faceColor),
                        (scene_bridge.BACK_NODE, params.backfaceColor)):
        assert all(abs(a - b) < 1e-4 for a, b in zip(
            shown(mat, node), scene_bridge.color_to_rgba(color))), node
    # glTF export has to find the front color
    path = os.path.join(HOME, "leaf.glb")
    select(obj)
    bpy.ops.export_scene.gltf(filepath=path, use_selection=True)
    with open(path, "rb") as f:
        data = f.read()
    size = int.from_bytes(data[12:16], "little")
    exported = {m["name"]: m["pbrMetallicRoughness"]["baseColorFactor"]
                for m in json.loads(data[20:20 + size])["materials"]}
    assert all(abs(a - b) < 1e-3 for a, b in zip(
        exported[mat.name], shown(mat))), exported[mat.name]


def test_stem_sides():
    obj = add("Daylily")
    assert obj["ps_stem_sides"] == 3
    before = shape(obj)
    obj["ps_stem_sides"] = 12
    animator.refresh_stale_plants()
    assert obj["ps_built_sides"] == 12 and shape(obj)[1] > before[1]
    after = shape(obj)
    obj["ps_day"] = int(obj["ps_day"]) - 1
    animator.refresh_stale_plants()
    obj["ps_day"] = int(obj["ps_day"]) + 1
    animator.refresh_stale_plants()
    assert shape(obj) == after


def test_growth_stages():
    parent = add("Daylily", 40)
    parent.location = (2, 40, 0)
    parent.keyframe_insert('["ps_day"]', frame=1)
    before = set(bpy.data.objects)
    materials = len(bpy.data.materials)
    PS.growth_stages(count=4)
    row = sorted((o for o in bpy.data.objects if o not in before),
                 key=lambda o: o.location.x)
    full = parent["ps_maturity"]
    assert [o["ps_day"] for o in row] == [round(full * i / 4)
                                          for i in (1, 2, 3, 4)]
    assert parent["ps_day"] == 40 and not any(o.animation_data for o in row)
    bpy.context.view_layer.update()
    edges = [operators._x_range(o) for o in [parent] + row]
    assert all(a[1] < b[0] for a, b in zip(edges, edges[1:])), edges
    assert leaf_material(row[0]) == leaf_material(row[3])
    assert len(bpy.data.materials) - materials <= 12, "copies share materials"


def test_every_parameter_reads_and_writes():
    """Through the real Blender properties, on two very different plants."""
    params = SCENE.ps_params
    for species in ("corn", "tomato"):
        obj = add(species)
        before = obj.get("ps_params")
        for pid in param_panel.HINTS:
            if pid in param_panel.TWINS:
                continue
            name = param_panel.prop_name(pid)
            value = getattr(params, name)
            value = value if isinstance(value, (str, int, float)) \
                else tuple(value)
            entry = param_panel._ENTRIES[pid]
            if isinstance(value, float) and \
                    not entry["lo"] <= value <= entry["hi"]:
                continue
            setattr(params, name, value)  # its own value: nothing to store
            assert obj.get("ps_params") == before, (species, pid, value,
                                                    obj["ps_params"])
    animator.refresh_stale_plants()


def test_all_parameters_edit_the_plant():
    params = SCENE.ps_params
    obj = add("tomato")
    base = shape(obj)
    params.kLeafCompoundPinnateArrangement = "1"
    params.kLeafFaceColor = (1.0, 0.0, 0.0)
    params.kGeneralLineDivisions = 6
    params.kSeedlingLeafObject3D = "Leaf, violet 2"
    params.kLeafSCurve = (0.5, 0.2, 0.4, 0.9)  # late point before the early
    animator.refresh_stale_plants()
    own = json.loads(obj["ps_params"])
    assert len(own) == 5, own
    curve = own["pLeaf.sCurveParams"]
    assert curve[2] > curve[0] and curve[3] > curve[1], curve
    assert own["pLeaf.leafTdoParams.FaceColor"] == [255, 0, 0]
    assert shown(leaf_material(obj))[:3] == (1.0, 0.0, 0.0)
    edited = shape(obj)
    assert edited != base and params.kSeedlingLeafObject3D == "Leaf, violet 2"
    # presets, breeding and export all carry them
    PS.save_preset(preset_name="red", category="NEW", new_category="Cat")
    PS.load_preset(species_name="", preset_name="red", preset_category="Cat",
                   breed_name="")
    copy = active()
    copy["ps_seed"], copy["ps_day"] = obj["ps_seed"], obj["ps_day"]
    animator.refresh_stale_plants()
    assert json.loads(copy["ps_params"]) == own and shape(copy) == edited
    assert not operators._is_plain_species(copy)
    SCENE.ps_breeder.mutation_scale = 0
    kid = breed(obj)[0]
    SCENE.ps_breeder.mutation_scale = 100
    assert operators.params_for_object(kid).pGeneral.lineDivisions == 6
    # back to the species' own values: nothing is stored
    select(obj)
    params.kGeneralLineDivisions = 3
    assert "pGeneral.LineDivisions" not in json.loads(obj["ps_params"])
    PS.load_preset(species_name="rose", preset_name="", apply=True)
    assert "ps_params" not in obj


def test_panel_draws():
    """Draws every section open; Blender checks the names and types."""
    class Layout:
        def __init__(self):
            self.count = 0

        def prop(self, data, name, **_kw):
            if not name.startswith("["):
                data.bl_rna.properties[name]
                getattr(data, name)
            self.count += 1

        def panel(self, _idname, default_closed=False):
            return self, self

        def __getattr__(self, _name):  # row, column, label, operator...
            return lambda *a, **k: self

        def __setattr__(self, name, value):
            self.__dict__[name] = value

    layout = Layout()
    self = SimpleNamespace(layout=layout)
    ui_panel.PS_PT_panel._draw(self, bpy.context)
    seen = 0
    for i, section in enumerate(param_panel.SECTIONS):
        SCENE.ps_params.section = str(i)
        layout.count = 0
        param_panel.draw_all(layout, SCENE)
        seen += layout.count - 2  # search box and section menu
    assert seen == len(param_panel.HINTS) + 3 * 3, seen  # curves: 4 sliders
    SCENE.ps_params.search = "leaf color"
    layout.count = 0
    param_panel.draw_all(layout, SCENE)
    assert 1 < layout.count < 20, layout.count
    SCENE.ps_params.search = ""


def test_broken_plant_is_reported_once():
    obj = add("Daylily")
    good = shape(obj)
    obj["ps_custom_params"] = "{broken"
    obj["ps_day"] = 5
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        animator.refresh_stale_plants()
        animator.refresh_stale_plants()
    assert out.getvalue().count("cannot be rebuilt") == 1
    assert animator._poison[obj.name], "the panel shows this text"
    assert shape(obj) == good, "a failed rebuild must keep the old mesh"
    bpy.data.objects.remove(obj)


def test_relative_export_dir():
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HOME, "scene.blend"))
    SCENE.ps_props.export_dir = "//exports"
    PS.export_plant_config()
    assert os.listdir(os.path.join(HOME, "exports"))


def test_growth_render_from_jpeg_scene():
    """Drives the modal operator by hand: background Blender has no window."""
    fmt = SCENE.render.image_settings
    fmt.file_format, fmt.quality = 'JPEG', 70
    SCENE.render.engine = 'CYCLES'
    SCENE.cycles.samples = 1
    SCENE.render.resolution_x = SCENE.render.resolution_y = 32
    if SCENE.camera is None:
        cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        SCENE.collection.objects.link(cam)
        SCENE.camera = cam
    SCENE.frame_start, SCENE.frame_end = 1, 3
    SCENE.render.filepath = base = os.path.join(HOME, "grow_")
    nothing = lambda *a, **k: None  # noqa: E731
    context = SimpleNamespace(
        scene=SCENE, window=None,
        window_manager=SimpleNamespace(event_timer_add=nothing,
                                       event_timer_remove=nothing,
                                       modal_handler_add=nothing),
        workspace=SimpleNamespace(status_text_set=nothing))
    cls = operators.PS_OT_render_growth
    op = SimpleNamespace(report=lambda level, text: print("  ", level, text))
    op._restore = lambda ctx: cls._restore(op, ctx)
    op._encode = lambda scene: cls._encode(op, scene)
    cls.invoke(op, context, None)
    for _ in range(4):
        result = cls.modal(op, context, SimpleNamespace(type='TIMER'))
    assert result == {'FINISHED'}, result
    assert len(os.listdir(base + "0001-0003_PNG")) == 3
    assert shutil.which("ffmpeg") is None or \
        os.path.getsize(base + "0001-0003.mp4") > 0
    assert (fmt.file_format, SCENE.render.filepath) == ('JPEG', base)


def main():
    failed = []
    tests = [f for name, f in globals().items() if name.startswith("test_")]
    try:
        for test in tests:
            select(add("Daylily"))
            try:
                test()
                print("PASS", test.__name__)
            except Exception:
                import traceback
                traceback.print_exc(file=sys.stdout)
                print("FAIL", test.__name__)
                failed.append(test.__name__)
    finally:
        shutil.rmtree(HOME, ignore_errors=True)
    print(f"=== {len(tests) - len(failed)}/{len(tests)} passed ===")
    if failed:
        raise RuntimeError("smoke test failed: " + ", ".join(failed))


main()
