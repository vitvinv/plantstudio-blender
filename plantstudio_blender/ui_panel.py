"""N-panel UI for the PlantStudio-Blender addon.

Layout:
  - Add Plant menu: species, saved presets and breeds (picker.py)
  - Selected plant: age, growth % and seed (keyable), then collapsible
    wizard sections, growth curves and the list of all parameters
  - Breeder and Export, collapsed

Plants are picked in the viewport or Outliner (active object) — no separate
plant list. Per-plant knobs and age live on each object (ps_knobs / ps_day);
a depsgraph handler loads the active plant's knobs into the wizard.
"""

import json
import blf
import bpy
from bpy.types import Panel, PropertyGroup
from .animator import _poison, is_growth_animated
from .scene_bridge import plants
from bpy.props import (StringProperty, IntProperty, BoolProperty,
                       EnumProperty)

from .operators import stored_breeder_strategy

# last object name whose knobs were loaded into the wizard, so switching
# selection reloads knobs exactly once per switch
_active_knob_source = None


class PSProperties(bpy.types.PropertyGroup):
    export_dir: StringProperty(
        name="Export Dir",
        subtype='DIR_PATH',
        default="",
        description="Where exported configs go. Empty: $PLANTSTUDIO_PLANTS_DIR, "
                    "else ~/.plantstudio/exports",
    )


# ── shown while the scene has no plants ──

ORIGINAL_URL = "https://www.kurtz-fernhout.com/summary_plantstudio.html"
WELCOME = (
    "This add-on grew out of PlantStudio, a botanical illustration program "
    "that Cynthia Kurtz and Paul Fernhout made in the 1990s.",
    "They shared its source code with everyone, so its plants can now grow "
    "in Blender.",
    "Thank you, Cynthia and Paul!",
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
        description="How much the shape and growth of offspring differ from "
                    "their parents (100 = normal, 0 = no change)")
    shape_weight: IntProperty(
        name="Like parent A %", default=50, min=0, max=100,
        description="Whose shape and growth offspring take. 100: only parent "
                    "A's, 0: only parent B's")
    color_mutation: IntProperty(
        name="Mutation %", default=100, min=0, max=200,
        description="How much the colors of offspring differ from their "
                    "parents (100 = normal, 0 = no change)")
    color_weight: IntProperty(
        name="Like parent A %", default=50, min=0, max=100,
        description="Whose colors offspring take. 100: only parent A's, "
                    "0: only parent B's, between them: a mix")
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


def _section(layout, idname, title, **icon):
    """A collapsed section; returns its body, or None while it is closed."""
    header, body = layout.panel(idname, default_closed=True)
    header.label(text=title, **icon)
    return body


def _draw_export(layout, props):
    body = _section(layout, "ps_export", "Export", icon='EXPORT')
    if body:
        body.prop(props, "export_dir", text="Config export dir")
        body.operator("plantstudio.export_plant_config",
                      text="Export Plant Config")


def _paragraph(layout, text, width):
    """Text in lines of at most `width` pixels; Blender doesn't wrap labels."""
    prefs = bpy.context.preferences
    blf.size(0, prefs.ui_styles[0].widget.points * prefs.system.ui_scale)
    lines = [""]
    for word in text.split():
        longer = f"{lines[-1]} {word}".strip()
        if lines[-1] and blf.dimensions(0, longer)[0] > width:
            lines.append(word)
        else:
            lines[-1] = longer
    col = layout.column(align=True)
    col.scale_y = 0.8
    for line in lines:
        col.label(text=line)


def _draw_welcome(layout, region):
    """Shown while the scene has no plants."""
    from .picker import welcome_picture
    scale = bpy.context.preferences.system.ui_scale
    box = layout.box()
    width = min(region.width / scale - 60, 260)
    picture = welcome_picture(width)
    if picture and width > 60:
        box.template_icon(picture.icon_id, scale=width / 20)
    for text in WELCOME:
        _paragraph(box, text, region.width - 75 * scale)
    box.operator("wm.url_open", text="About PlantStudio",
                 icon='URL').url = ORIGINAL_URL


class PS_PT_panel(Panel):
    bl_label = "\u2698 PlantStudio-Blender"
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
        from . import param_panel, poser
        from .icons import STEPS, icon
        from .animator import edited_plants
        from .core.param_sections import id_for_path
        from .wizard import (SHAPE_KNOB_DEFS, STEP_NAMES, knobs_for_step,
                             placement_enabled)

        layout = self.layout
        props = context.scene.ps_props
        knobs = context.scene.ps_wizard_knobs

        obj = context.view_layer.objects.active
        is_plant = (obj is not None and obj.type == 'MESH'
                    and "ps_species" in obj)

        layout.menu("PS_MT_add", icon='ADD')

        if not is_plant:
            if plants():
                layout.label(text="Select a plant to edit it.", icon='INFO')
                _draw_export(layout, props)
            else:
                _draw_welcome(layout, context.region)
            return

        box = layout.box()
        # no line of its own: picker.py knows how far down the buttons are
        others = len(edited_plants()) - 1
        box.label(text=obj.name + (f" and {others} more" if others else ""),
                  icon='OUTLINER_OB_MESH')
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
        row.operator("plantstudio.random_seed", text="",
                     icon_value=icon("dice"))
        col = box.column(align=True)
        col.menu("PS_MT_apply", icon='ARROW_LEFTRIGHT')
        col.operator("plantstudio.save_preset", icon='FILE_TICK')
        col.operator("plantstudio.growth_stages", icon_value=icon("stages"))
        col.operator("plantstudio.toggle_smooth", icon='MOD_SMOOTH',
                     depress=bool(obj.get("ps_smooth")))
        col.operator("plantstudio.toggle_uv", icon='UV',
                     depress=bool(obj.get("ps_uv")))
        if "ps_stem_sides" in obj:
            col.prop(obj, '["ps_stem_sides"]', text="Stem sides")
        col.operator("plantstudio.convert_to_mesh", icon='MESH_DATA')
        if any(is_growth_animated(p) for p in plants()):
            note = box.box()
            text = note.column(align=True)  # aligned: no gaps between lines
            text.label(text="Growth is animated. Ctrl+F12 would", icon='INFO')
            text.label(text="render frozen plants. Use this:")
            note.operator("plantstudio.render_growth", icon='RENDER_ANIMATION')

        if error is None:
            poser.draw_section(layout, context, _section)

        # ── wizard sections ──
        can_repro = placement_enabled(knobs)
        for s, section_name in enumerate(STEP_NAMES):
            if s >= 5 and not can_repro:
                continue  # inflor drawing / flowers / fruits hidden
            body = _section(layout, f"ps_step_{s}", section_name,
                            icon_value=icon(STEPS[s]))
            if body:
                col = body.column(align=True)
                for defn in knobs_for_step(s):
                    if defn in SHAPE_KNOB_DEFS:
                        param_panel.draw_param(col, context.scene,
                                               id_for_path(defn[1]), defn[2])
                    else:
                        col.prop(knobs, defn[0])

        body = _section(layout, "ps_curves", "Growth curves",
                        icon='FCURVE')
        if body:
            for pid, title in param_panel.CURVES:
                if pid != "kFruitSCurve" or can_repro:
                    body.label(text=title)
                    param_panel.draw_curve(body, context.scene, pid)
        body = _section(layout, "ps_all_params", "All parameters",
                        icon='PRESET')
        if body:
            param_panel.draw_all(body, context.scene)

        # ── Breeder ──
        breeder = context.scene.ps_breeder
        body = _section(layout, "ps_breeder", "Breeder", icon='RNA')
        if body:
            col = body.column(align=True)
            col.label(text=f"Parent A: {obj.name}")
            others = [o for o in context.selected_objects
                      if o != obj and o.type == 'MESH' and "ps_species" in o]
            col.label(text="Parent B: " + (others[0].name if others
                                           else "none (select one to cross)"))
            col.prop(breeder, "offspring_count")
            col.prop(breeder, "breeding_seed")
            for title, mutation, weight in (
                    ("Shape and growth:", "mutation_scale", "shape_weight"),
                    ("Colors:", "color_mutation", "color_weight")):
                col = body.column(align=True)
                col.label(text=title)
                col.prop(breeder, mutation)
                if others:
                    col.prop(breeder, weight)
            col = body.column(align=True)
            col.prop(breeder, "in_row")
            col.operator("plantstudio.breed", icon='RNA')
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
