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
from plantstudio_blender import animator, operators, ui_panel, wizard  # noqa: E402

PS = bpy.ops.plantstudio
SCENE = bpy.context.scene
assert operators.USER_PRESETS_DIR.startswith(HOME), "would touch real presets"


class FakeLayout:
    """Hands menus real Blender operator properties, as layout.operator does."""

    def __init__(self):
        self.items = []

    def operator(self, idname, **_kw):
        self.items.append(bpy.types.WindowManager.operator_properties_last(idname))
        return self.items[-1]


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


def test_menus_draw():
    PS.save_preset(preset_name="mine", category="NEW", new_category="Cat")
    select(breed(active())[0])
    PS.save_preset(preset_name="kid", category="NEW")
    for cat in ("Garden flowers", "Cat", ui_panel.BREEDS):
        for apply in (False, True):
            layout = FakeLayout()
            ui_panel._make_category_draw(cat, apply)(
                SimpleNamespace(layout=layout), bpy.context)
            assert layout.items and all(i.apply == apply for i in layout.items)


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
    PS.add_plant()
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
