"""PlantStudio-Blender growth animation and mesh refresh.

A plant's age is its own `ps_day` custom property — animate it with
keyframes or drivers, whatever you already use. `ps_pct` (0-100% of the
plant's full-growth day, ps_maturity) mirrors ps_day, so either can be
keyed or driven; see reconcile_growth(). Refresh paths:
- frame_change_post: rebuilds plants whose ps_day/ps_pct moved (scrub/play;
  Blender evaluates keyed/driven properties before this handler runs)
- depsgraph_update_post -> debounced timer: rebuilds plants whose ps_day
  was edited directly, and the active plant after wizard knob edits
"""

import sys

import bpy

from .scene_bridge import (STEM_SIDES, is_plant as _is_plant,
                           plants as _plants, upgrade_old_plants)

try:
    _persistent = bpy.app.handlers.persistent
except AttributeError:
    _persistent = lambda fn: fn  # bpy-stubbed tests import this module headless

# plants whose rebuild raised (name -> error): skip until their data changes,
# so one bad plant can't retry-crash every frame. The panel shows the error.
_poison = {}


def _active_plant():
    view_layer = bpy.context.view_layer
    obj = view_layer.objects.active if view_layer else None
    return obj if _is_plant(obj) else None


def edited_plants():
    """The plants that sliders change: the active one, then, when it is
    selected itself, the other selected ones."""
    active = _active_plant()
    if active is None:
        return []
    if not active.select_get():
        return [active]
    # not context.selected_objects: timers have no window
    return [active] + [o for o in bpy.context.view_layer.objects.selected
                       if _is_plant(o) and o != active]


def mark_edited(obj):
    """The plant's settings changed: the timer rebuilds it."""
    obj["ps_built_day"] = -1
    _poison.pop(obj.name, None)  # the change may fix a plant that failed


_GROWTH_PATHS = ('["ps_day"]', '["ps_pct"]', '["ps_seed"]')


def action_fcurves(obj):
    """The f-curves that animate this object ([] when it has no action)."""
    ad = obj.animation_data
    action = ad.action if ad is not None else None
    if action is None:
        return []
    if hasattr(action, "layers"):  # Blender 4.4+ slotted actions: no action.fcurves
        if ad.action_slot is None:
            return []
        from bpy_extras import anim_utils
        channelbag = anim_utils.action_get_channelbag_for_slot(action, ad.action_slot)
        return channelbag.fcurves if channelbag else []
    return action.fcurves


def is_growth_animated(obj):
    """True when a keyframe or driver moves the plant's age (ps_day/ps_pct).

    shortcut: NLA strips are not inspected, upgrade if growth is animated there.
    """
    ad = obj.animation_data
    if ad is None:
        return False
    if any(d.data_path in _GROWTH_PATHS for d in ad.drivers):
        return True
    return any(f.data_path in _GROWTH_PATHS for f in action_fcurves(obj))


def _is_stale(obj, day):
    """True when the mesh was built from another age, seed or stem shape."""
    sides = obj.get("ps_stem_sides", STEM_SIDES)
    return (int(obj.get("ps_built_day", -2)) != day
            or int(obj.get("ps_built_seed", -2)) != int(obj.get("ps_seed", -1))
            or obj.get("ps_built_sides", STEM_SIDES) != sides)


def reconcile_growth(obj):
    """Sync the day/pct pair, then rebuild if either moved.

    ps_day (days) and ps_pct (percent of full growth) both describe the
    plant's age; users edit or keyframe/drive either one. The last-built
    state (ps_built_day) is the anchor: whichever property moved away from
    it wins. A ps_pct move recomputes ps_day (so a driver on ps_pct wins
    over ps_day); a ps_day move just re-mirrors ps_pct. Then rebuild the
    mesh when the age changed. Returns the rebuilt object or None.
    """
    from .core.growth import PCT_PROP, pct_for_days, days_for_pct
    day = max(0, int(obj.get("ps_day", 0)))
    maturity = int(obj.get("ps_maturity", 0) or 0)
    if maturity <= 0:  # legacy object: no pct mirror, days-only staleness
        return rebuild_plant_at_day(obj) if _is_stale(obj, day) else None
    built_day = int(obj.get("ps_built_day", -2))
    if built_day < 0:  # knob edit / never built: just rebuild (old behavior)
        return rebuild_plant_at_day(obj)
    pct = float(obj.get(PCT_PROP, pct_for_days(day, maturity)))
    anchor = pct_for_days(built_day, maturity)
    d_pct = abs(pct - anchor)                           # ps_pct moved
    d_day = abs(pct_for_days(day, maturity) - anchor)   # ps_day moved
    if d_pct > 0.05 and d_pct >= d_day:
        # ps_pct moved (driver/keyframe/slider) — it wins over ps_day
        obj["ps_day"] = day = days_for_pct(pct, maturity)
        if day == built_day:
            # slider wiggle inside the built day: same mesh, snap the %
            # back to its canonical value so it can't sit off-mirror
            obj[PCT_PROP] = anchor
            return None
    else:
        # ps_day moved (or nothing moved) — mirror it into ps_pct
        obj[PCT_PROP] = pct_for_days(day, maturity)
    return rebuild_plant_at_day(obj) if _is_stale(obj, day) else None


def _moved(obj):
    """What was dragged since the last build: "ps_day", "ps_pct" or None."""
    from .core.growth import PCT_PROP, pct_for_days
    built_day = int(obj.get("ps_built_day", -2))
    if built_day < 0:
        return None
    day = max(0, int(obj.get("ps_day", 0)))
    maturity = int(obj.get("ps_maturity", 0) or 0)
    if maturity > 0:
        anchor = pct_for_days(built_day, maturity)
        d_pct = abs(float(obj.get(PCT_PROP, anchor)) - anchor)
        if d_pct > 0.05 and d_pct >= abs(pct_for_days(day, maturity) - anchor):
            return PCT_PROP
    return "ps_day" if day != built_day else None


def _share_edits():
    """Age, growth and stem sides are drawn straight from the active plant
    and have no update callback, so the other selected plants get them here.
    The seed stays each plant's own: the same one would make them twins."""
    active, *others = edited_plants() or [None]
    if not others:
        return
    moved = None if is_growth_animated(active) else _moved(active)
    if moved:
        for obj in others:
            if not is_growth_animated(obj):
                obj[moved] = active[moved]
    sides = active.get("ps_stem_sides", STEM_SIDES)
    if sides != active.get("ps_built_sides", STEM_SIDES):
        for obj in others:
            obj["ps_stem_sides"] = sides


# the last grown plant: drawing it again (posing, stem sides, UV map) is much
# faster than growing it
_grown = (None, None)  # (growth_key, plant)


def growth_key(obj):
    """Everything on the object that decides how the plant grows."""
    return tuple(obj.get(key) for key in (
        "ps_species", "ps_base_species", "ps_custom_params", "ps_custom_name",
        "ps_knobs", "ps_params", "ps_seed", "ps_day"))


def grown_plant(obj):
    """The simulated plant of an object at its age, with its poses."""
    global _grown
    from .operators import params_for_object, get_library
    from .core.factory import create_plant
    from .core.posing import from_json
    key = growth_key(obj)
    if _grown[0] != key:
        plant = create_plant(params_for_object(obj), seed=int(obj["ps_seed"]),
                             tdo_library=get_library()[1])
        plant.growTo(max(0, int(obj.get("ps_day", 0))))
        _grown = (key, plant)
    plant = _grown[1]
    plant.poses = from_json(obj.get("ps_poses"))
    return plant


# the last drawn plant: the mesh and the Posing tool show the same one
_drawn = (None, None)  # (drawing_key, MeshBuffer)


def drawing_key(obj):
    """Everything on the object that decides where its faces are."""
    return growth_key(obj) + (obj.get("ps_poses"),
                              obj.get("ps_stem_sides", STEM_SIDES))


def drawn_plant(obj):
    """The plant's MeshBuffer, from the last rebuild if nothing changed."""
    global _drawn
    from .scene_bridge import draw_to_buffer
    key = drawing_key(obj)
    if _drawn[0] != key:
        _drawn = (key, draw_to_buffer(
            grown_plant(obj), obj.get("ps_stem_sides", STEM_SIDES)))
    return _drawn[1]


def rebuild_plant_at_day(obj):
    """Rebuild a plant object's mesh in place at its current ps_day.

    Re-simulates from the object's saved wizard knobs (ps_knobs) and seed;
    preserves transform, name and object reference. growTo clamps the day
    at ageAtMaturity (matches the original PlantStudio). Returns the object
    or None when obj is not a rebuildable plant.
    """
    global _drawn
    if not _is_plant(obj):
        return None
    from .scene_bridge import rebuild_plant_mesh

    try:
        plant = grown_plant(obj)
        buffer = rebuild_plant_mesh(obj, plant)
    except Exception as e:
        _poison[obj.name] = str(e)
        raise
    from .core.growth import PCT_PROP, pct_for_days
    obj["ps_day"] = plant.age
    # maturity from the simulated plant (also upgrades pre-ps_pct objects)
    obj["ps_maturity"] = int(getattr(plant.pGeneral, "ageAtMaturity", 100) or 100)
    obj[PCT_PROP] = pct_for_days(plant.age, obj["ps_maturity"])
    obj["ps_built_day"] = plant.age
    obj["ps_built_seed"] = plant.seed
    obj["ps_built_sides"] = obj.get("ps_stem_sides", STEM_SIDES)
    _drawn = (drawing_key(obj), buffer)
    _poison.pop(obj.name, None)
    return obj


def _report_failed(obj):
    """Say why a plant stopped rebuilding (once: it is skipped afterwards)."""
    import traceback
    _poison[obj.name] = str(sys.exc_info()[1])
    print(f"PlantStudio: '{obj.name}' cannot be rebuilt and is frozen until "
          f"its settings change:")
    traceback.print_exc()


def refresh_stale_plants():
    """Rebuild every plant whose age, growth-%, or knobs were edited.

    shortcut: all of them in one go, so dragging a slider with dozens of
    plants selected stutters; spread them over timer ticks if that hurts.
    """
    _share_edits()
    for obj in _plants():
        if obj.name in _poison:
            continue
        try:
            reconcile_growth(obj)
        except Exception:
            _report_failed(obj)


@_persistent
def _upgrade_opened_file(_path=None, _=None):
    """load_post handler, and a one-shot timer when the add-on is enabled."""
    upgrade_old_plants()


@_persistent
def _frame_change_rebuild(scene=None, depsgraph=None):
    """Playback/scrub: follow keyed or driver-driven ps_day/ps_pct/ps_seed.

    No fcurve reading: Blender evaluates all animation (5.x slotted actions,
    drivers) into the property BEFORE frame_change_post fires, so comparing
    against what the mesh was built at covers every animation method.
    """
    if bpy.app.background:
        return
    try:
        rendering = bpy.app.is_job_running("RENDER")
    except AttributeError:  # older Blender / bpy-stubbed tests
        rendering = False
    if rendering:
        # A render job runs this handler on its own thread; rewriting a mesh
        # there races the main thread's viewport depsgraph (access violation
        # in a TBB worker, Blender 5.2/5.3). Grow from the main thread
        # instead: plantstudio.render_growth.
        print("PlantStudio: growth is not rebuilt during a render job; "
              "use 'Render Growth Animation' in the PlantStudio panel")
        return
    for obj in _plants():
        if obj.name in _poison:
            continue
        try:
            reconcile_growth(obj)
        except Exception:
            _report_failed(obj)
