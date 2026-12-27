"""N-panel UI for the PlantStudio-Blender addon.

Layout:
  - Add Plant menu: species, saved presets, saved breeds, a default plant
  - Selected plant: age, growth % and seed (keyable), then collapsible
    wizard sections, growth curves and the list of all parameters
  - Breeder and Export, collapsed

Plants are picked in the viewport or Outliner (active object) — no separate
plant list. Per-plant knobs and age live on each object (ps_knobs / ps_day);
a depsgraph handler loads the active plant's knobs into the wizard.
"""

import os
import re
import json
import bpy
from bpy.types import Panel, PropertyGroup
from .animator import _poison, is_growth_animated
from .scene_bridge import plants
from bpy.props import (StringProperty, IntProperty, PointerProperty,
                       BoolProperty, EnumProperty)

from .operators import (get_library, USER_PRESETS_DIR, BREEDS_DIR,
                        stored_breeder_strategy)

# last object name whose knobs were loaded into the wizard, so switching
# selection reloads knobs exactly once per switch
_active_knob_source = None


def _library_categories():
    try:
        lib, _ = get_library()
        return list(lib.menu_groups()) if lib else []
    except Exception:
        return []


def _user_categories():
    cats = []
    if os.path.isdir(USER_PRESETS_DIR):
        for entry in sorted(os.listdir(USER_PRESETS_DIR)):
            if os.path.isdir(os.path.join(USER_PRESETS_DIR, entry)):
                cats.append(entry)
    return cats


def _all_categories():
    return sorted(set(_library_categories()) | set(_user_categories()))


BREEDS = "Breeds"  # menu of saved breeds, listed above the categories


def _category_entries(cat):
    """Fresh [(display name, operator property that names it)] for a menu."""
    if cat == BREEDS:
        return [(name, "breed_name") for name in _breed_names()]
    entries = []
    try:
        lib, _ = get_library()
        groups = lib.menu_groups() if lib else {}
        entries += [(n, "species_name") for n in groups.get(cat, [])]
    except Exception:
        pass
    cat_dir = os.path.join(USER_PRESETS_DIR, cat)
    if os.path.isdir(cat_dir):
        for fn in sorted(os.listdir(cat_dir)):
            if fn.endswith(".json"):
                entries.append((fn[:-5], "preset_name"))
    return entries


def _breed_names():
    """Saved breeds in ~/.plantstudio/breeds."""
    if not os.path.isdir(BREEDS_DIR):
        return []
    return [fn[:-5] for fn in sorted(os.listdir(BREEDS_DIR))
            if fn.endswith(".json") and not fn.endswith(".strategy.json")]


def _menu_id(cat, apply):
    return ("PS_MT_apply_" if apply else "PS_MT_preset_") \
        + re.sub(r"\W", "_", cat)


def _make_category_draw(cat, apply=False):
    def draw(self, context):
        for text, prop in _category_entries(cat):
            op = self.layout.operator("plantstudio.load_preset", text=text)
            # set every property: Blender can keep values from the last click
            op.species_name = op.preset_name = op.breed_name = ""
            setattr(op, prop, text)
            op.preset_category = cat if prop == "preset_name" else ""
            op.apply = apply
    return draw


def ensure_category_menu(cat):
    """Register (if missing) one category's submenus: add, and apply."""
    for apply in (False, True):
        menu_id = _menu_id(cat, apply)
        if menu_id not in dir(bpy.types):
            bpy.utils.register_class(type(menu_id, (bpy.types.Menu,), {
                "bl_idname": menu_id,
                "bl_label": cat,
                "draw": _make_category_draw(cat, apply),
            }))


def _draw_category_menus(layout, apply):
    if _breed_names():
        layout.menu(_menu_id(BREEDS, apply), text=BREEDS, icon='PARTICLE_DATA')
        layout.separator()
    for cat in _all_categories():
        ensure_category_menu(cat)
        layout.menu(_menu_id(cat, apply), text=cat, icon='FILE_FOLDER')


class PS_MT_presets(bpy.types.Menu):
    """Add a plant: a species, a saved preset or a saved breed"""
    bl_label = "Add Plant"
    bl_idname = "PS_MT_presets"

    def draw(self, context):
        self.layout.operator("plantstudio.add_plant", icon='ADD')
        self.layout.separator()
        _draw_category_menus(self.layout, apply=False)


class PS_MT_apply(bpy.types.Menu):
    """Turn the selected plants into another species, preset or breed"""
    bl_label = "Apply to Selected"
    bl_idname = "PS_MT_apply"

    def draw(self, context):
        _draw_category_menus(self.layout, apply=True)


def register_category_menus():
    """Register the submenu classes for every category (library + user)."""
    for cat in [BREEDS] + _all_categories():
        ensure_category_menu(cat)


class PSProperties(bpy.types.PropertyGroup):
    export_dir: StringProperty(
        name="Export Dir",
        subtype='DIR_PATH',
        default="",
        description="Where exported configs go. Empty: $PLANTSTUDIO_PLANTS_DIR, "
                    "else ~/.plantstudio/exports",
    )


# ── breeder ──

def _breeder_section_items(_self, _context):
    from .core.breeding import load_sections
    items = [(str(i), s["name"], "") for i, s in enumerate(load_sections())]
    return items or [("0", "General parameters", "")]


def _breeder_section_changed(self, context):
    """Load the picked section's values into the two sliders."""
    try:
        strategy = stored_breeder_strategy(self)
        index = int(self.section)
        self.section_mutation = int(strategy.mutationStrengths[index])
        self.section_weight = int(strategy.firstPlantWeights[index])
    except Exception:
        pass


def _breeder_value_changed(self, context):
    """Write the slider values back into the stored strategy."""
    try:
        strategy = stored_breeder_strategy(self)
        index = int(self.section)
        strategy.mutationStrengths[index] = int(self.section_mutation)
        strategy.firstPlantWeights[index] = int(self.section_weight)
        self.strategy_json = json.dumps(strategy.to_dict())
    except Exception:
        pass


class PSBreederProps(bpy.types.PropertyGroup):
    offspring_count: IntProperty(
        name="Offspring", default=3, min=1, max=20,
        description="How many offspring one Breed click creates")
    breeding_seed: IntProperty(
        name="Breeding seed", default=280, min=1,
        description="Same parents, seed and count give identical offspring. "
                    "Goes up by one after each Breed")
    in_row: BoolProperty(
        name="In a row", default=True,
        description="Line offspring up next to parent A. "
                    "Off: they all appear at the 3D cursor")
    mutation_scale: IntProperty(
        name="Mutation %", default=100, min=0, max=200,
        description="How much offspring differ from their parents (100 = normal)")
    show_advanced: BoolProperty(name="Advanced", default=False)
    section: EnumProperty(
        name="Section", items=_breeder_section_items,
        update=_breeder_section_changed,
        description="Part of the plant the two sliders below apply to")
    section_mutation: IntProperty(
        name="Mutation", default=60, min=0, max=100,
        update=_breeder_value_changed,
        description="How strongly this section mutates (0-100)")
    section_weight: IntProperty(
        name="Parent A weight", default=50, min=0, max=100,
        update=_breeder_value_changed,
        description="How much this section takes after parent A (0-100); the rest comes from parent B")
    strategy_json: StringProperty(
        name="Strategy", default="",
        description="Stored breeding strategy (per-section mutation/weights)")


@bpy.app.handlers.persistent
def _depsgraph_load_active_knobs(scene, depsgraph):
    """Load the active plant's stored knobs into the wizard on selection."""
    global _active_knob_source
    if bpy.app.background:
        return
    view_layer = bpy.context.view_layer
    obj = view_layer.objects.active if view_layer else None
    name = obj.name if (obj is not None and obj.type == 'MESH'
                        and "ps_species" in obj) else None
    if name == _active_knob_source:
        return
    _active_knob_source = name
    if name is None:
        return
    # guard against re-entrant depsgraph updates during data changes
    if getattr(bpy.context.scene, "ps_wizard_knobs", None) is None:
        return
    try:
        from . import wizard
        # loading programmatically must not fire _knob_update (which would
        # save the half-loaded group back onto the plant)
        wizard._loading = True
        try:
            wizard.load_knobs_from_obj(obj, bpy.context.scene.ps_wizard_knobs)
        finally:
            wizard._loading = False
    except Exception:
        pass


def _section(layout, idname, title, icon='NONE'):
    """A collapsed section; returns its body, or None while it is closed."""
    header, body = layout.panel(idname, default_closed=True)
    header.label(text=title, icon=icon)
    return body


def _draw_export(layout, props):
    body = _section(layout, "ps_export", "Export", 'EXPORT')
    if body:
        body.prop(props, "export_dir", text="Config export dir")
        body.operator("plantstudio.export_plant_config",
                      text="Export Plant Config")


class PS_PT_panel(Panel):
    bl_label = "PlantStudio-Blender"
    bl_idname = "PS_PT_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "PlantStudio-Blender"

    def draw(self, context):
        try:
            self._draw(context)
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.layout.label(text=f"PlantStudio-Blender error: {e}", icon='ERROR')

    def _draw(self, context):
        from . import param_panel
        from .wizard import knobs_for_step, STEP_NAMES, placement_enabled

        layout = self.layout
        props = context.scene.ps_props
        knobs = context.scene.ps_wizard_knobs

        obj = context.view_layer.objects.active
        is_plant = (obj is not None and obj.type == 'MESH'
                    and "ps_species" in obj)

        layout.menu("PS_MT_presets", icon='ADD')

        if not is_plant:
            layout.label(text="Select a plant to edit it.", icon='INFO')
            _draw_export(layout, props)
            return

        box = layout.box()
        box.label(text=obj.name, icon='OUTLINER_OB_MESH')
        error = _poison.get(obj.name)
        if error is not None:
            col = box.column(align=True)
            col.alert = True
            col.label(text="This plant can't be rebuilt.", icon='ERROR')
            col.label(text=error[:200])
        col = box.column(align=True)
        # ps_day / ps_pct / ps_seed are the plant's own age, growth-% mirror
        # and seed; drawn from the object so keyframes and per-plant values
        # just work (keyable by hovering + pressing I, or by any driver you
        # add to it). The animator keeps day and % in sync — whichever you
        # move last wins, so driving one plant's % and copying that driver
        # onto others makes them grow in lockstep.
        col.prop(obj, '["ps_day"]', text="Age (days)")
        col.prop(obj, '["ps_pct"]', text="Growth (% of full)")
        row = col.row(align=True)
        row.prop(obj, '["ps_seed"]', text="Seed")
        row.operator("plantstudio.random_seed", text="", icon='FILE_REFRESH')
        col = box.column(align=True)
        col.menu("PS_MT_apply", icon='FILE_FOLDER')
        col.operator("plantstudio.save_preset", icon='FILE_TICK')
        col.operator("plantstudio.growth_stages", icon='NLA')
        smooth = bool(obj.get("ps_smooth"))
        col.operator("plantstudio.toggle_smooth", depress=smooth,
                     icon='CHECKBOX_HLT' if smooth else 'CHECKBOX_DEHLT')
        if "ps_stem_sides" in obj:
            col.prop(obj, '["ps_stem_sides"]', text="Stem sides")
        col.operator("plantstudio.convert_to_mesh", icon='MESH_DATA')
        if any(is_growth_animated(p) for p in plants()):
            note = box.box()
            text = note.column(align=True)  # aligned: no gaps between lines
            text.label(text="Growth is animated. Ctrl+F12 would", icon='INFO')
            text.label(text="render frozen plants. Use this:")
            note.operator("plantstudio.render_growth", icon='RENDER_ANIMATION')

        # ── wizard sections ──
        can_repro = placement_enabled(knobs)
        for s, section_name in enumerate(STEP_NAMES):
            if s >= 5 and not can_repro:
                continue  # inflor drawing / flowers / fruits hidden
            body = _section(layout, f"ps_step_{s}", section_name)
            if body:
                col = body.column(align=True)
                for defn in knobs_for_step(s):
                    col.prop(knobs, defn[0])

        body = _section(layout, "ps_curves", "Growth curves", 'FCURVE')
        if body:
            for pid, title in param_panel.CURVES:
                if pid != "kFruitSCurve" or can_repro:
                    body.label(text=title)
                    param_panel.draw_curve(body, context.scene, pid)
        body = _section(layout, "ps_all_params", "All parameters", 'PRESET')
        if body:
            param_panel.draw_all(body, context.scene)

        # ── Breeder ──
        breeder = context.scene.ps_breeder
        body = _section(layout, "ps_breeder", "Breeder", 'PARTICLE_DATA')
        if body:
            col = body.column(align=True)
            col.label(text=f"Parent A: {obj.name}")
            others = [o for o in context.selected_objects
                      if o != obj and o.type == 'MESH' and "ps_species" in o]
            col.label(text="Parent B: " + (others[0].name if others
                                           else "none (select one to cross)"))
            col.prop(breeder, "offspring_count")
            col.prop(breeder, "breeding_seed")
            col.prop(breeder, "mutation_scale")
            col.prop(breeder, "in_row")
            col.operator("plantstudio.breed", icon='PLUS')
            body.prop(breeder, "show_advanced")
            if breeder.show_advanced:
                col = body.column(align=True)
                col.prop(breeder, "section", text="Section")
                col.prop(breeder, "section_mutation")
                col.prop(breeder, "section_weight")
                row = col.row(align=True)
                row.operator("plantstudio.breed_strategy_save", text="Save")
                row.operator("plantstudio.breed_strategy_load", text="Load")

        _draw_export(layout, props)
