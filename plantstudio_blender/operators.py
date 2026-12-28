"""Blender operators for the PlantStudio-Blender addon."""

import os
import json
import random
import re
import shutil
import subprocess
import bpy
from bpy.types import Operator
from bpy.props import IntProperty, StringProperty, BoolProperty, EnumProperty

from .core.plant_library import SpeciesLibrary
from .core.posing import posing_of_file
from .core.tdo_parser import TdoLibrary
from .scene_bridge import (ensure_collection, build_plant_object,
                           COLLECTION_NAME, is_plant as _is_plant,
                           plant_object_name, plants as plant_objects,
                           set_smooth)

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
# presets are user data: keep them out of the addon folder so updating or
# reinstalling the addon never wipes them (mirrors ~/.plantstudio/exports)
USER_PRESETS_DIR = os.path.join(os.path.expanduser("~"), ".plantstudio",
                                "presets")
BREEDS_DIR = os.path.join(os.path.expanduser("~"), ".plantstudio", "breeds")

DEFAULT_DAY = 60  # age of a new plant whose source doesn't say


def _random_seed():
    return random.randint(1, 9999)


# module-level cache: parsing 9 .pla files on every UI draw is slow
_lib_cache = None
_tdo_cache = None


def get_library():
    """Get the cached species library + tdo library (parsed once)."""
    global _lib_cache, _tdo_cache
    if _lib_cache is None:
        _lib_cache = SpeciesLibrary(DATA_DIR)
    if _tdo_cache is None:
        path = os.path.join(DATA_DIR, "3D object library.tdo")
        _tdo_cache = TdoLibrary.from_file(path) if os.path.exists(path) else None
        # Make species-embedded 3D objects (inline in .pla files) resolvable
        # by name: shape knobs store names, and a knob may name an object
        # that only exists embedded in a species (e.g. 'Petal, daylily').
        # Library entries win; per-species geometry is preserved by keeping
        # the embedded Tdo on the params (see apply_object3d_name).
        if _tdo_cache is not None and _lib_cache is not None:
            missing = [t for name, t in _lib_cache.embedded_tdos.items()
                       if _tdo_cache.get(name) is None]
            if missing:
                _tdo_cache.merge(missing)
    return _lib_cache, _tdo_cache


def _default_species():
    """A species wrapper whose params are the original PlantStudio defaults."""
    from .core.defaults import make_default_params
    params = make_default_params()
    return _named_params(params, "plant")


def _named_params(params, name):
    """Wrap raw params so they carry a species-like name."""
    class _Named:
        pass
    n = _Named()
    n.params = params
    n.name = name
    return n


def _create_plant_object(params, base_species, seed, day, context, name=None,
                         select=True, extra=None):
    """Grow + link a new plant at the 3D cursor. extra: more properties of
    the object (see load_source)."""
    from .core.posing import from_json
    from .wizard import load_knobs_to_namespace, save_knobs_to_obj
    _, tdo_lib = get_library()
    coll = ensure_collection(COLLECTION_NAME)
    wrapped = _named_params(params, name or "plant")
    extra = extra or {}
    obj = build_plant_object(wrapped, seed, day, coll, tdo_lib,
                             from_json(extra.get("ps_poses")))
    for key, value in extra.items():
        obj[key] = value
    obj.location = context.scene.cursor.location
    obj["ps_base_species"] = base_species
    # store the full knob set on the object so refreshes rebuild exactly
    # what was created (per-plant knobs, no global wizard state)
    save_knobs_to_obj(obj, load_knobs_to_namespace(params))
    if select:
        for other in list(context.selected_objects):
            other.select_set(False)
        context.view_layer.objects.active = obj
        obj.select_set(True)
    return obj


def selected_plants(context):
    """The selected plants, or the active one when nothing is selected."""
    found = [o for o in context.selected_objects if _is_plant(o)]
    active = context.view_layer.objects.active
    return found or ([active] if _is_plant(active) else [])


def _sanitize_name(name):
    """Make a name safe to use as a file/folder name."""
    return re.sub(r'[\\/:*?"<>|]', "", str(name)).strip()


def _plant_id(species, seed):
    """Canonical plant id: lowercase slug species + seed (e.g. daylily_280)."""
    slug = re.sub(r'[^a-z0-9]+', '_', str(species).strip().lower()).strip('_')
    return f"{slug}_{int(seed):d}"


def export_dir_for(context):
    """Resolve the target directory for exported plant configs.

    Order: scene property (panel "Config export dir") ->
    $PLANTSTUDIO_PLANTS_DIR -> ~/.plantstudio/exports (created on demand).
    """
    props = getattr(context.scene, "ps_props", None)
    if props is not None and getattr(props, "export_dir", ""):
        # bpy.path: "//exports" means "next to the .blend file"
        return os.path.abspath(bpy.path.abspath(props.export_dir))
    env = os.environ.get("PLANTSTUDIO_PLANTS_DIR")
    if env:
        return os.path.abspath(env)
    default = os.path.join(os.path.expanduser("~"), ".plantstudio", "exports")
    os.makedirs(default, exist_ok=True)
    return default


def _user_preset_categories():
    cats = []
    if os.path.isdir(USER_PRESETS_DIR):
        for entry in sorted(os.listdir(USER_PRESETS_DIR)):
            if os.path.isdir(os.path.join(USER_PRESETS_DIR, entry)):
                cats.append(entry)
    return cats


def _preset_category_items(self, context):
    items = [(c, c, "") for c in _user_preset_categories()]
    items.append(("NEW", "New category...", ""))
    return items or [("NEW", "New category...", "")]


def _params_from_user_preset(category, name):
    """Load a saved preset: (params from defaults/species + knobs + edited
    parameters, base species name, age, extra object properties)."""
    from .core.tdo_parser import AssetError
    from .wizard import (KNOB_DEFS, SHAPE_KNOB_DEFS, COLOR_KNOB_DEFS,
                         DEFAULT_TDO_NAME, apply_knobs_to_params)
    from types import SimpleNamespace
    path = os.path.join(USER_PRESETS_DIR, _sanitize_name(category),
                        f"{_sanitize_name(name)}.json")
    if not os.path.exists(path):
        raise AssetError(
            f"preset '{name}' not found in category '{category}' "
            f"(expected {path})")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if "knobs" not in data:  # imported: has all parameters, no species
        return _whole_plant(data, name)
    knobs_ns = SimpleNamespace()
    saved = data.get("knobs", {})
    for pn, _path, _label, _lo, _hi, _default, _step in KNOB_DEFS:
        setattr(knobs_ns, pn, float(saved.get(pn, _default)))
    for pn, _path, _label, _step in SHAPE_KNOB_DEFS:
        setattr(knobs_ns, pn, str(saved.get(pn, DEFAULT_TDO_NAME)))
    for pn, _path, _label, _step in COLOR_KNOB_DEFS:
        color = saved.get(pn)
        if color:
            setattr(knobs_ns, pn, tuple(float(c) for c in color))
        else:
            setattr(knobs_ns, pn, (0.2, 0.6, 0.3))
    base_name = data.get("base_species", "")
    base = None
    if base_name:
        lib, _ = get_library()
        base = lib.get(base_name)
    if base is None:
        base = _default_species()
    params = apply_knobs_to_params(base, knobs_ns)
    extra = {}
    if data.get("params"):
        from .core.breeding import apply_values
        apply_values(params, data["params"])
        extra["ps_params"] = json.dumps(data["params"])
    extra.update(_saved_poses(data))
    # presets saved before 0.8 have no age
    return (params, base_name or "", int(data.get("day") or DEFAULT_DAY),
            extra)


def _get_species(name):
    """Get a species by name (library or default)."""
    lib, _ = get_library()
    s = lib.get(name)
    if s is not None:
        return s
    return _default_species()


def base_species_for_object(obj):
    """What a plant's wizard knobs apply on top of: bred params
    (ps_custom_params JSON) or the library species."""
    raw = obj.get("ps_custom_params")
    if raw:
        from .core.breeding import params_from_dict
        return _named_params(params_from_dict(json.loads(raw)),
                             str(obj.get("ps_custom_name") or obj.name))
    # ps_base_species "" means "PlantStudio defaults": a preset that happens
    # to be named like a library species must not turn into that species
    return _get_species(obj.get("ps_base_species", obj["ps_species"]))


def params_for_object(obj, own_params=True):
    """A plant object's live params: its base, its wizard knobs, then what
    was edited under All Parameters (unless own_params is off)."""
    from types import SimpleNamespace
    from .wizard import (load_knobs_from_params, load_knobs_from_obj,
                         apply_knobs_to_params)
    base = base_species_for_object(obj)
    knobs = SimpleNamespace()
    load_knobs_from_params(base, knobs)   # full wizard defaults
    load_knobs_from_obj(obj, knobs)       # this plant's stored overrides
    params = apply_knobs_to_params(base, knobs)
    if own_params and obj.get("ps_params"):
        from .core.breeding import apply_values
        apply_values(params, json.loads(obj["ps_params"]))
    return params


def load_source(species_name="", preset_category="", preset_name="",
                breed_name=""):
    """What to grow: (params, base species, name, age, extra object
    properties). Nothing named: PlantStudio's default plant."""
    import copy
    if breed_name:
        return _breed_source(breed_name)
    if species_name:
        lib, _ = get_library()
        species = lib.get(species_name)
        if species is None:
            raise ValueError(f"species '{species_name}' not found")
        params = copy.deepcopy(species.params)
        # the species' own saved drawing age (kStateAge), so a new plant
        # looks like it does in the original PlantStudio
        day = int(getattr(getattr(params, "pGeneral", None), "age", 0) or 0)
        extra = _saved_poses(posing_of_file(params, species.poses))
        return params, species.name, species.name, day or DEFAULT_DAY, extra
    if preset_name:
        params, base_name, day, extra = _params_from_user_preset(
            preset_category, preset_name)
        return params, base_name, preset_name, day, extra
    return _default_species().params, "", "plant", DEFAULT_DAY, {}


def _saved_poses(data):
    """Object properties for the poses in saved plant data. They only fit the
    plant that grows from the same seed."""
    if not data.get("poses"):
        return {}
    return {"ps_poses": json.dumps(data["poses"]),
            "ps_seed": int(data["seed"])}


def _poses_to_save(obj):
    """The reverse of _saved_poses."""
    if not obj.get("ps_poses"):
        return {}
    return {"poses": json.loads(obj["ps_poses"]), "seed": int(obj["ps_seed"])}


def _breed_source(breed_name):
    path = os.path.join(BREEDS_DIR, f"{_sanitize_name(breed_name)}.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    params, base_name, day, extra = _whole_plant(data, breed_name)
    if data.get("parents"):
        extra["ps_parents"] = data["parents"]
    if data.get("strategy"):
        extra["ps_strategy"] = json.dumps(data["strategy"])
    return params, base_name, breed_name, day, extra


def _whole_plant(data, name):
    """A saved plant that carries all its parameters and has no species:
    (params, base species name, age, extra object properties)."""
    from .core.breeding import params_from_dict
    raw = data.get("params", {})
    return (params_from_dict(raw), "", int(data.get("day") or DEFAULT_DAY),
            {"ps_custom_params": json.dumps(raw), "ps_custom_name": name,
             **_saved_poses(data)})


class PS_OT_load_preset(Operator):
    bl_idname = "plantstudio.load_preset"
    bl_label = "Add Plant"
    bl_options = {'REGISTER', 'UNDO'}
    # at most one is set; none: PlantStudio's default plant
    species_name: StringProperty(name="Species", default="")
    preset_name: StringProperty(name="Preset", default="")
    preset_category: StringProperty(name="Preset category", default="")
    breed_name: StringProperty(name="Breed", default="")
    apply: BoolProperty(
        name="Apply to selected", default=False, options={'SKIP_SAVE'},
        description="Change the selected plants instead of adding a new one")
    # a menu row: its tooltip tells picker.py where the menu is
    show_picture: BoolProperty(default=False, options={'SKIP_SAVE', 'HIDDEN'})

    @classmethod
    def description(cls, context, properties):
        if properties.show_picture:
            from .picker import show_picture
            show_picture(context, properties)
        if properties.apply:
            return ("Turn the selected plants into this one. They keep their "
                    "place, growth, animation and seed (a plant with posed "
                    "parts brings its own seed)")
        return "Add this plant at the 3D cursor"

    def execute(self, context):
        from .picker import close_menu
        close_menu()
        try:
            params, base_name, name, day, extra = load_source(
                self.species_name, self.preset_category, self.preset_name,
                self.breed_name)
        except Exception as e:
            self.report({'ERROR'}, f"Cannot load plant: {e}")
            return {'CANCELLED'}
        if self.apply:
            return self._apply(context, params, base_name, name, extra)
        obj = _create_plant_object(
            params, base_name, extra.get("ps_seed") or _random_seed(), day,
            context, name=name, extra=extra)
        self.report({'INFO'}, f"Added {name} (age {int(obj['ps_day'])})")
        return {'FINISHED'}

    def _apply(self, context, params, base_name, name, extra):
        from . import ui_panel
        from .animator import _report_failed, rebuild_plant_at_day
        from .core.growth import PCT_PROP, days_for_pct, pct_for_days
        from .wizard import load_knobs_to_namespace, save_knobs_to_obj
        targets = selected_plants(context)
        if not targets:
            self.report({'ERROR'}, "Select a PlantStudio plant")
            return {'CANCELLED'}
        maturity = int(params.pGeneral.ageAtMaturity)
        failed = []
        for obj in targets:
            old_name = str(obj["ps_species"]).replace(" ", "_")
            # same growth, not the same day: species mature at different ages
            pct = float(obj.get(PCT_PROP, pct_for_days(
                int(obj["ps_day"]), int(obj.get("ps_maturity", 100)))))
            for key in ("ps_custom_params", "ps_custom_name", "ps_parents",
                        "ps_strategy", "ps_params", "ps_poses",
                        "ps_pose_part"):
                if key in obj:
                    del obj[key]
            obj["ps_species"] = name
            obj["ps_base_species"] = base_name
            obj["ps_maturity"] = maturity
            obj["ps_day"] = days_for_pct(pct, maturity)
            save_knobs_to_obj(obj, load_knobs_to_namespace(params))
            for key, value in extra.items():
                obj[key] = value
            # rename only names we gave ourselves ("Daylily_280.001")
            if re.fullmatch(re.escape(old_name) + r"_\d+(\.\d+)?", obj.name):
                obj.name = plant_object_name(name, int(obj["ps_seed"]))
            try:
                rebuild_plant_at_day(obj)
            except Exception:
                _report_failed(obj)
                failed.append(obj.name)
        ui_panel._active_knob_source = None  # reload the wizard sliders
        if failed:
            self.report({'ERROR'}, "Cannot rebuild: " + ", ".join(failed))
        else:
            self.report({'INFO'}, f"Applied {name} to {len(targets)} plant(s)")
        return {'FINISHED'}


class PS_OT_save_preset(Operator):
    bl_idname = "plantstudio.save_preset"
    bl_label = "Save Preset"
    bl_description = "Save the selected plant as a preset you can load later"
    preset_name: StringProperty(name="Name", default="", maxlen=64)
    category: EnumProperty(name="Category", items=_preset_category_items)
    new_category: StringProperty(name="New category", default="", maxlen=64)

    def invoke(self, context, event):
        # prefill the name from the selected plant
        if not self.preset_name:
            obj = context.active_object
            if _is_plant(obj):
                self.preset_name = obj.get("ps_base_species", "") or \
                    obj.name.split("_")[0]
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "preset_name")
        layout.prop(self, "category")
        if self.category == "NEW":
            layout.prop(self, "new_category")
        obj = context.active_object
        if _is_plant(obj):
            path = self._path(obj)
            if os.path.exists(path):
                name = os.path.basename(path)[:-len(".json")]
                layout.label(text=f"Replaces your saved '{name}'",
                             icon='ERROR')

    def _path(self, obj):
        """The file the plant is saved to; bred plants have their own folder."""
        name = _sanitize_name(self.preset_name) or "preset"
        if "ps_parents" in obj:
            return os.path.join(BREEDS_DIR, f"{name}.json")
        category = _sanitize_name(
            self.new_category if self.category == "NEW" else self.category)
        return os.path.join(USER_PRESETS_DIR, category or "My Presets",
                            f"{name}.json")

    def execute(self, context):
        obj = context.active_object
        if not _is_plant(obj):
            self.report({'ERROR'}, "Select a PlantStudio plant")
            return {'CANCELLED'}
        path = self._path(obj)
        folder, name = os.path.split(path[:-len(".json")])
        os.makedirs(folder, exist_ok=True)
        if "ps_parents" in obj:
            return self._save_breed(obj, name, path)
        category = os.path.basename(folder)
        preset = {
            "name": name,
            "category": category,
            "day": int(obj.get("ps_day", DEFAULT_DAY)),
            **_poses_to_save(obj),
        }
        if obj.get("ps_custom_params"):  # imported: no species to build on
            from .core.breeding import params_to_dict
            preset["params"] = params_to_dict(params_for_object(obj))
        else:
            # rebuild the knob namespace exactly like
            # animator.rebuild_plant_at_day: species defaults + this plant's
            # stored overrides (ps_knobs)
            from types import SimpleNamespace
            from .wizard import (load_knobs_from_params, load_knobs_from_obj,
                                 _knobs_to_dict)
            knobs = SimpleNamespace()
            load_knobs_from_params(base_species_for_object(obj), knobs)
            load_knobs_from_obj(obj, knobs)
            preset["base_species"] = obj.get("ps_base_species", "")
            preset["knobs"] = _knobs_to_dict(knobs)
            if obj.get("ps_params"):
                preset["params"] = json.loads(obj["ps_params"])
        with open(path, "w", encoding="utf-8") as f:
            json.dump(preset, f, indent=2)
        from .picker import register_group_menus
        register_group_menus()
        self.report({'INFO'}, f"Saved preset '{name}' to category '{category}'")
        return {'FINISHED'}

    def _save_breed(self, obj, name, path):
        """Bred plants save as breed files: full params, rebuildable."""
        from .core.breeding import params_to_dict
        breed = {
            "name": name,
            "parents": list(obj.get("ps_parents", [])),
            "strategy": json.loads(obj["ps_strategy"])
            if obj.get("ps_strategy") else None,
            # live params: wizard edits made after breeding are saved too
            "params": params_to_dict(params_for_object(obj)),
            "day": int(obj.get("ps_day", DEFAULT_DAY)),
            **_poses_to_save(obj),
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(breed, f, indent=2)
        from .picker import register_group_menus
        register_group_menus()
        self.report({'INFO'}, f"Saved breed '{name}' to {BREEDS_DIR}")
        return {'FINISHED'}


class _SelectedPlantsOperator:
    """Shared by the buttons that act on every selected plant."""
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return bool(selected_plants(context))


class PS_OT_random_seed(_SelectedPlantsOperator, Operator):
    bl_idname = "plantstudio.random_seed"
    bl_label = "Random Seed"
    bl_description = "Give every selected plant a new random seed"

    def execute(self, context):
        from .animator import refresh_stale_plants
        for obj in selected_plants(context):
            obj["ps_seed"] = _random_seed()
        refresh_stale_plants()
        return {'FINISHED'}


class PS_OT_toggle_smooth(_SelectedPlantsOperator, Operator):
    bl_idname = "plantstudio.toggle_smooth"
    bl_label = "Smooth Shading"
    bl_description = ("Smooth or flat shading for every selected plant. "
                      "It stays when the plant regrows")

    def execute(self, context):
        targets = selected_plants(context)
        smooth = not targets[0].get("ps_smooth", False)
        for obj in targets:
            obj["ps_smooth"] = smooth
            set_smooth(obj.data, smooth)
        return {'FINISHED'}


class PS_OT_toggle_uv(_SelectedPlantsOperator, Operator):
    bl_idname = "plantstudio.toggle_uv"
    bl_label = "UV Map"
    bl_description = ("For textures. A leaf or petal fills the whole picture, "
                      "with its tip up; stems repeat it. Off by default: it "
                      "makes exported files bigger")

    def execute(self, context):
        from .animator import mark_edited, refresh_stale_plants
        targets = selected_plants(context)
        uv = not targets[0].get("ps_uv", False)
        for obj in targets:
            obj["ps_uv"] = uv
            mark_edited(obj)
        refresh_stale_plants()
        return {'FINISHED'}


class PS_OT_growth_stages(_SelectedPlantsOperator, Operator):
    bl_idname = "plantstudio.growth_stages"
    bl_label = "Growth Stages in a Row"
    bl_description = ("Copy the active plant at several ages, from young to "
                      "full grown, in a row next to it")
    count: IntProperty(name="Stages", default=5, min=2, max=20)

    def execute(self, context):
        from .animator import rebuild_plant_at_day
        active = context.view_layer.objects.active
        parent = active if _is_plant(active) else selected_plants(context)[0]
        maturity = int(parent.get("ps_maturity", 100))
        stages = []
        source = parent
        # oldest first: it has every part, and the younger copies then share
        # its materials
        for i in range(self.count, 0, -1):
            day = max(1, round(maturity * i / self.count))
            obj = source.copy()
            obj.data = source.data.copy()
            obj.animation_data_clear()  # a keyframed age would move it back
            obj.constraints.clear()
            obj.parent = None
            obj.matrix_world = parent.matrix_world
            obj.name = "{}_day_{}".format(plant_object_name(
                str(parent["ps_species"]), int(parent["ps_seed"])), day)
            obj["ps_day"] = day
            obj["ps_built_day"] = -1
            parent.users_collection[0].objects.link(obj)
            try:
                rebuild_plant_at_day(obj)
            except Exception as e:
                bpy.data.objects.remove(obj)
                self.report({'ERROR'}, f"Cannot grow day {day}: {e}")
                break
            stages.insert(0, obj)
            source = obj
        _place_in_row(context, parent, stages)
        self.report({'INFO'}, f"Made {len(stages)} growth stages")
        return {'FINISHED'}


class PS_OT_convert_to_mesh(_SelectedPlantsOperator, Operator):
    bl_idname = "plantstudio.convert_to_mesh"
    bl_label = "Convert to Mesh"
    bl_description = ("Turn the selected plants into ordinary meshes you can "
                      "edit by hand. They stop growing and leave this panel")

    def execute(self, context):
        from .animator import _GROWTH_PATHS, action_fcurves
        targets = selected_plants(context)
        for obj in targets:
            anim = obj.animation_data
            if anim is not None:
                for driver in list(anim.drivers):
                    if driver.data_path in _GROWTH_PATHS:
                        anim.drivers.remove(driver)
                # an action shared with other plants still animates them
                if anim.action is not None and anim.action.users == 1:
                    fcurves = action_fcurves(obj)
                    for curve in list(fcurves):
                        if curve.data_path in _GROWTH_PATHS:
                            fcurves.remove(curve)
            for key in [k for k in obj.keys() if k.startswith("ps_")]:
                del obj[key]
        self.report({'INFO'}, f"Converted {len(targets)} plant(s) to meshes")
        return {'FINISHED'}


class PS_OT_render_growth(Operator):
    bl_idname = "plantstudio.render_growth"
    bl_label = "Render Growth Animation"
    bl_description = ("Render the frame range with growing plants: PNG frames, "
                      "then an mp4 via ffmpeg (if installed). Esc cancels")

    # modal + timer: one blocking frame per tick, so the window redraws
    # (progress bar, status text) between frames. A real render job would
    # keep it fully responsive but is the thread that crashes on regrowth.
    def invoke(self, context, event):
        scene = context.scene
        fmt = scene.render.image_settings
        # <name>0000-0210_PNG/<name>0000-0210_00001.png + <name>0000-0210.mp4
        self._base = scene.render.filepath
        self._abs_base = bpy.path.abspath(self._base)
        self._span = f"{scene.frame_start:04d}-{scene.frame_end:04d}"
        self._png_dir = f"{self._abs_base}{self._span}_PNG"
        self._stem = os.path.basename(self._abs_base) + self._span
        os.makedirs(self._png_dir, exist_ok=True)
        self._frame0 = scene.frame_current
        # ffmpeg and the Esc cleanup both look for .png, whatever format the
        # scene is set to; order matters when restoring (media type first)
        self._saved_format = [(k, getattr(fmt, k)) for k in
                              ("media_type", "file_format", "color_mode",
                               "color_depth") if hasattr(fmt, k)]
        self._frames = list(range(scene.frame_start, scene.frame_end + 1,
                                  scene.frame_step))
        self._n = 0
        if hasattr(fmt, "media_type"):
            fmt.media_type = 'IMAGE'
        fmt.file_format = 'PNG'
        wm = context.window_manager
        self._timer = wm.event_timer_add(0.1, window=context.window)
        wm.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _restore(self, context):
        scene = context.scene
        fmt = scene.render.image_settings
        wm = context.window_manager
        wm.event_timer_remove(self._timer)
        context.workspace.status_text_set(None)
        scene.render.filepath = self._base
        for key, value in self._saved_format:
            setattr(fmt, key, value)
        scene.frame_set(self._frame0)

    def modal(self, context, event):
        if event.type == 'ESC':
            self._restore(context)
            bpy.ops.plantstudio.render_growth_cancelled(
                'INVOKE_DEFAULT', png_dir=self._png_dir, stem=self._stem,
                count=self._n)
            return {'CANCELLED'}
        if event.type != 'TIMER':
            return {'PASS_THROUGH'}
        if self._n < len(self._frames):
            scene = context.scene
            try:
                scene.frame_set(self._frames[self._n])  # main thread: plants regrow
                self._n += 1
                scene.render.filepath = os.path.join(
                    self._png_dir, f"{self._stem}_{self._n:05d}")
                bpy.ops.render.render(write_still=True)  # blocking, no job
            except Exception as e:
                self._restore(context)
                self.report({'ERROR'}, f"Render failed: {e}")
                return {'CANCELLED'}
            total = len(self._frames)
            # status text instead of wm.progress_*: that widget shows a raw
            # float ("74.41") that doesn't fit the status bar
            context.workspace.status_text_set(
                f"Growth render: frame {self._n}/{total} "
                f"({100 * self._n // total}%) - Esc to cancel")
            return {'RUNNING_MODAL'}
        self._restore(context)
        return self._encode(context.scene)

    def _encode(self, scene):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.report({'WARNING'}, f"ffmpeg not on PATH; PNG frames are in {self._png_dir}")
            return {'FINISHED'}
        mp4 = f"{self._abs_base}{self._span}.mp4"
        r = subprocess.run(
            [ffmpeg, "-y", "-framerate", str(scene.render.fps / scene.render.fps_base),
             "-i", os.path.join(self._png_dir, f"{self._stem}_%05d.png"),
             # only this run's frames: the folder may hold a longer old run
             "-frames:v", str(self._n),
             # yuv420p needs even dimensions
             "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", mp4],
            capture_output=True, text=True)
        if r.returncode:
            self.report({'ERROR'}, f"ffmpeg failed: {r.stderr.strip()[-300:]}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Wrote {mp4}")
        return {'FINISHED'}


class PS_OT_render_growth_cancelled(Operator):
    """Dialog after Esc: OK deletes the frames rendered so far, Cancel keeps them."""
    bl_idname = "plantstudio.render_growth_cancelled"
    bl_label = "Render cancelled"
    bl_options = {'INTERNAL'}

    png_dir: StringProperty(options={'HIDDEN'})
    stem: StringProperty(options={'HIDDEN'})
    count: IntProperty(options={'HIDDEN'})

    def invoke(self, context, event):
        if not self.count:  # nothing rendered: just drop the empty folder
            self._delete_frames()
            return {'CANCELLED'}
        return context.window_manager.invoke_props_dialog(
            self, title="Render cancelled", confirm_text="Delete PNGs")

    def draw(self, context):
        col = self.layout.column()
        col.label(text=f"{self.count} frames were rendered to")
        col.label(text=self.png_dir)
        col.label(text="Delete them? (Cancel keeps them)")

    def _delete_frames(self):
        # only this run's files: the folder may hold older frames
        for name in os.listdir(self.png_dir):
            if name.startswith(self.stem + "_") and name.endswith(".png"):
                os.remove(os.path.join(self.png_dir, name))
        try:
            os.rmdir(self.png_dir)  # only if now empty
        except OSError:
            pass

    def execute(self, context):
        self._delete_frames()
        self.report({'INFO'}, "Deleted PNG frames")
        return {'FINISHED'}


def _is_plain_species(obj):
    """True when species + seed alone describe the plant: a library species
    that was neither bred nor edited in the wizard."""
    from .wizard import _knobs_to_dict, load_knobs_to_namespace
    name = obj["ps_species"]
    lib, _ = get_library()
    species = lib.get(name)
    if (species is None or obj.get("ps_custom_params") or obj.get("ps_params")
            or obj.get("ps_base_species", name) != name):
        return False
    own = _knobs_to_dict(load_knobs_to_namespace(species))
    for knob, value in json.loads(obj.get("ps_knobs", "{}")).items():
        default = own.get(knob, value)
        if isinstance(value, str) or isinstance(default, str):
            if value != default:
                return False
            continue
        pairs = zip(value, default) if isinstance(value, list) \
            else [(value, default)]
        # the sliders store 32-bit floats
        if any(abs(a - b) > 1e-4 * max(1.0, abs(b)) for a, b in pairs):
            return False
    return True


class PS_OT_export_plant_config(Operator):
    bl_options = {'REGISTER', 'UNDO'}
    bl_idname = "plantstudio.export_plant_config"
    bl_label = "Export Plant Config"
    bl_description = ("Write one JSON config per plant (id, species, seed, date; "
                      "all parameters if you edited or bred it) to the config "
                      "export dir, for regenerating plants outside Blender")

    def execute(self, context):
        from datetime import date, timedelta

        selected = plant_objects()
        if not selected:
            self.report({'ERROR'}, "No PlantStudio plants in the scene")
            return {'CANCELLED'}

        plants_dir = export_dir_for(context)
        os.makedirs(plants_dir, exist_ok=True)

        planted = date.today()
        seen = set()
        warnings = []
        exported = []
        for obj in selected:
            name = obj.name
            species = str(obj["ps_species"])
            seed = int(obj["ps_seed"])
            day = int(obj["ps_day"])
            plant_id = _plant_id(species, seed)
            if plant_id in seen:
                warnings.append(
                    f"'{name}' skipped: plant_id '{plant_id}' already exported "
                    f"by another checked plant (same species + seed) — not "
                    f"overwriting")
                continue
            seen.add(plant_id)
            planted_date = (planted - timedelta(days=day)).isoformat()
            out_path = os.path.join(plants_dir, f"{plant_id}.json")
            config = {
                "plant_id": plant_id,
                "species": species,
                "seed": seed,
                "planted_date": planted_date,
            }
            if not _is_plain_species(obj):
                from .core.breeding import params_to_dict
                config["params"] = params_to_dict(params_for_object(obj))
            if obj.get("ps_poses"):
                config["poses"] = json.loads(obj["ps_poses"])
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=2)
                f.write("\n")
            exported.append(f"Exported {plant_id} (day {day}, "
                            f"planted {planted_date})")

        for w in warnings:
            self.report({'WARNING'}, w)
        for line in exported:
            self.report({'INFO'}, line)
        if not exported:
            self.report({'ERROR'}, "Nothing exported — check a valid plant")
            return {'CANCELLED'}
        self.report({'INFO'}, f"{len(exported)} config(s) written to "
                              f"{plants_dir}")
        return {'FINISHED'}


# ── plant breeder ──

def stored_breeder_strategy(props):
    """The strategy as edited per section, without the general sliders.

    Never edited: the original's default, medium mutation everywhere."""
    from .core.breeding import PdBreedingStrategy
    data = json.loads(props.strategy_json) if props.strategy_json else None
    return PdBreedingStrategy.from_dict(data) if data else PdBreedingStrategy()


def get_breeder_strategy(props):
    """The strategy to breed with: the stored one moved by the general
    sliders, which are separate for the shape and for the colors.

    Use only for breeding. Writing this one back to strategy_json would
    apply the sliders again on every edit."""
    strategy = stored_breeder_strategy(props)
    strengths, weights = strategy.mutationStrengths, strategy.firstPlantWeights
    strategy.mutationStrengths = _scaled(strengths, props.mutation_scale)
    strategy.firstPlantWeights = _leaned(weights, props.shape_weight)
    strategy.colorStrengths = _scaled(strengths, props.color_mutation)
    strategy.colorWeights = _leaned(weights, props.color_weight)
    return strategy


def _scaled(strengths, percent):
    return [min(100, round(s * percent / 100)) for s in strengths]


def _leaned(weights, general):
    """Parent A weights of the sections, moved by the general slider: 50
    keeps them as they are, at 0 and 100 one parent gives everything."""
    if general <= 50:
        return [round(w * general / 50) for w in weights]
    return [round(100 - (100 - w) * (100 - general) / 50) for w in weights]


def _x_range(obj):
    """(left, right) edge of an object along world X."""
    from mathutils import Vector
    if not obj.data.vertices:  # age 0: nothing drawn
        return (obj.matrix_world.translation.x,) * 2
    xs = [(obj.matrix_world @ Vector(c)).x for c in obj.bound_box]
    return min(xs), max(xs)


def _place_in_row(context, parent, children):
    """Line the children up to the right of the parent, after any plant that
    already stands there (so the next Breed click continues the row)."""
    context.view_layer.update()  # matrix_world of what was just created
    origin = parent.matrix_world.translation.copy()
    edge = max([_x_range(parent)[1]] + [
        _x_range(o)[1] for o in plant_objects()
        if o not in children and o.matrix_world.translation.x >= origin.x
        and abs(o.matrix_world.translation.y - origin.y) < 0.001])
    for obj in children:
        left, right = _x_range(obj)
        offset = obj.matrix_world.translation.x - left
        gap = 0.1 * (right - left)
        obj.location = (edge + gap + offset, origin.y, origin.z)
        edge += gap + right - left


class PS_OT_breed(Operator):
    bl_idname = "plantstudio.breed"
    bl_label = "Breed"
    bl_description = ("Cross the active plant (parent A) with another selected "
                      "plant (parent B). With no parent B, mutate parent A")
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from .core.breeding import PdRandom, breed, params_to_dict
        active = context.view_layer.objects.active
        selected = [o for o in context.selected_objects if _is_plant(o)]
        parent_a = active if _is_plant(active) else \
            (selected[0] if selected else None)
        if parent_a is None:
            self.report({'ERROR'}, "Select a PlantStudio plant to breed from")
            return {'CANCELLED'}
        parent_b = next((o for o in selected if o != parent_a), None)
        props = context.scene.ps_breeder
        strategy = get_breeder_strategy(props)
        params_a = params_for_object(parent_a)
        params_b = params_for_object(parent_b) if parent_b is not None else None
        rng = PdRandom()
        rng.setSeed(int(props.breeding_seed))
        short = re.sub(r'[^A-Za-z0-9_]+', '_',
                       str(parent_a.get("ps_base_species")
                           or parent_a["ps_species"]))[:20].strip('_') or "plant"
        day = int(parent_a.get("ps_day", DEFAULT_DAY))
        children = []
        for i in range(int(props.offspring_count)):
            child_params = breed(params_a, params_b, strategy, rng)
            child_seed = 1 + int(rng.zeroToOne() * 9998)
            name = f"{short}_breed_{i + 1}"
            obj = _create_plant_object(child_params, "", child_seed, day,
                                       context, name=name, select=False)
            obj["ps_custom_params"] = json.dumps(params_to_dict(child_params))
            obj["ps_custom_name"] = name
            obj["ps_parents"] = [str(parent_a["ps_species"])] + (
                [str(parent_b["ps_species"])] if parent_b is not None else [])
            obj["ps_strategy"] = json.dumps(strategy.to_dict())
            children.append(obj)
        if props.in_row:
            _place_in_row(context, parent_a, children)
        cross = f" × {parent_b['ps_species']}" if parent_b is not None \
            else " (mutation only)"
        self.report({'INFO'}, f"Bred {len(children)} offspring from "
                              f"{parent_a['ps_species']}{cross}, "
                              f"seed {int(props.breeding_seed)}")
        props.breeding_seed += 1  # the next click gives new offspring
        return {'FINISHED'}


class PS_OT_breed_strategy_save(Operator):
    bl_idname = "plantstudio.breed_strategy_save"
    bl_label = "Save Strategy"
    bl_description = "Save the per-section breeding settings for reuse"
    bl_options = {'REGISTER', 'UNDO'}
    strategy_name: StringProperty(name="Name", default="", maxlen=64)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, "strategy_name")

    def execute(self, context):
        name = _sanitize_name(self.strategy_name) or "strategy"
        props = context.scene.ps_breeder
        data = {"breeding_strategy": stored_breeder_strategy(props).to_dict()}
        os.makedirs(BREEDS_DIR, exist_ok=True)
        path = os.path.join(BREEDS_DIR, f"{name}.strategy.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        self.report({'INFO'}, f"Saved breeding strategy '{name}'")
        return {'FINISHED'}


def _strategy_file_items(self, context):
    items = []
    if os.path.isdir(BREEDS_DIR):
        for fn in sorted(os.listdir(BREEDS_DIR)):
            if fn.endswith(".strategy.json"):
                items.append((fn[:-len(".strategy.json")], fn[:-len(".strategy.json")], ""))
    return items or [("NONE", "No saved strategies", "")]


class PS_OT_breed_strategy_load(Operator):
    bl_idname = "plantstudio.breed_strategy_load"
    bl_label = "Load Strategy"
    bl_description = "Load a saved breeding strategy"
    bl_options = {'REGISTER', 'UNDO'}
    strategy_name: EnumProperty(name="Strategy", items=_strategy_file_items)

    def execute(self, context):
        if self.strategy_name == "NONE":
            self.report({'ERROR'}, "No saved strategies in ~/.plantstudio/breeds")
            return {'CANCELLED'}
        path = os.path.join(BREEDS_DIR, f"{self.strategy_name}.strategy.json")
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            self.report({'ERROR'}, f"Cannot load strategy: {e}")
            return {'CANCELLED'}
        props = context.scene.ps_breeder
        props.strategy_json = json.dumps(data.get("breeding_strategy", {}))
        # re-pick the section so its two sliders show the loaded values
        # (stale sliders would overwrite them on the next drag)
        props.section = props.section
        self.report({'INFO'}, f"Loaded breeding strategy '{self.strategy_name}'")
        return {'FINISHED'}
