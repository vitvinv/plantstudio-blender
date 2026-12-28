"""PlantStudio Blender extension.

The pure-Python growth core remains importable outside Blender. Blender-only
modules are loaded only while the extension is registered.
"""

import sys


bl_info = {
    "name": "PlantStudio-Blender",
    "author": "Kurtz-Fernhout Software (ported)",
    "version": (0, 9, 0),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar > PlantStudio-Blender",
    "description": "PlantStudio-Blender plant growth simulator with a live wizard and config export",
    "category": "Add Mesh",
}


def _module_is_ours(value):
    return getattr(value, "__module__", "").startswith(__name__ + ".")


def _unregister_loaded_classes(bpy):
    """Remove classes from any previous PlantStudio module revision."""
    for name in reversed(dir(bpy.types)):
        try:
            cls = getattr(bpy.types, name)
        except (AttributeError, RuntimeError):
            continue
        if not isinstance(cls, type) or not _module_is_ours(cls):
            continue
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass


def _unregister_loaded_handlers(bpy):
    for stack_names in ("depsgraph_update_post", "frame_change_post", "load_post"):
        stack = getattr(bpy.app.handlers, stack_names, [])
        for handler in list(stack):
            if _module_is_ours(handler):
                try:
                    stack.remove(handler)
                except (ValueError, RuntimeError):
                    pass


def _cancel_loaded_timers():
    module = sys.modules.get(f"{__name__}.wizard")
    cancel = getattr(module, "_cancel_timer", None) if module else None
    if cancel:
        try:
            cancel()
        except Exception:
            pass


def _free_loaded_pictures():
    for name in ("param_panel", "picker", "icons"):
        module = sys.modules.get(f"{__name__}.{name}")
        if module:
            module.free_pictures()


def _remove_loaded_tool():
    module = sys.modules.get(f"{__name__}.poser")
    if module:
        module.stop()


def _remove_scene_properties(bpy):
    for name in ("ps_props", "ps_wizard_knobs", "ps_breeder", "ps_params",
                 "ps_pose"):
        try:
            delattr(bpy.types.Scene, name)
        except AttributeError:
            pass


def _purge_submodules():
    prefix = __name__ + "."
    for name in list(sys.modules):
        if name.startswith(prefix):
            del sys.modules[name]
            # "from . import poser" would find the old module here
            globals().pop(name[len(prefix):], None)


def _clear_runtime_state(bpy):
    _cancel_loaded_timers()
    _free_loaded_pictures()
    _remove_loaded_tool()
    _unregister_loaded_handlers(bpy)
    _unregister_loaded_classes(bpy)
    _remove_scene_properties(bpy)


def register():
    import bpy

    # Blender can keep an installed package's submodules in sys.modules after
    # an install-over-enabled operation. Clear both RNA classes and Python
    # modules so the current archive cannot inherit an older UI revision.
    _clear_runtime_state(bpy)
    _purge_submodules()

    from .ui_panel import (PSProperties, PSBreederProps, PS_PT_panel,
                           _depsgraph_load_active_knobs)
    from .operators import (PS_OT_load_preset,
                            PS_OT_save_preset, PS_OT_random_seed,
                            PS_OT_toggle_smooth, PS_OT_toggle_uv,
                            PS_OT_convert_to_mesh,
                            PS_OT_growth_stages,
                            PS_OT_render_growth, PS_OT_render_growth_cancelled,
                            PS_OT_export_plant_config, PS_OT_breed,
                            PS_OT_breed_strategy_save,
                            PS_OT_breed_strategy_load)
    from .animator import (_frame_change_rebuild as _ps_frame_change_rebuild,
                           _upgrade_opened_file)
    from .wizard import PSWizardKnobs
    from .param_panel import PSParams
    from . import poser
    from .importer import PS_FH_pla, PS_OT_import_pla
    from .shapes import PS_OT_shape_from_mesh
    from .picker import (PS_MT_add, PS_MT_apply, PS_OT_gallery,
                         PS_OT_watch_picture, register_group_menus)

    classes = [
        PSProperties,
        PSBreederProps,
        PSWizardKnobs,
        PSParams,
        poser.PSPose,
        PS_MT_add,
        PS_MT_apply,
        PS_PT_panel,
        PS_OT_load_preset,
        PS_OT_gallery,
        PS_OT_watch_picture,
        PS_OT_import_pla,
        PS_FH_pla,
        PS_OT_shape_from_mesh,
        poser.PS_OT_pose_tool,
        poser.PS_OT_point_at_part,
        poser.PS_OT_pick_part,
        poser.PS_OT_hide_part,
        poser.PS_OT_reset_pose,
        PS_OT_save_preset,
        PS_OT_random_seed,
        PS_OT_toggle_smooth,
        PS_OT_toggle_uv,
        PS_OT_growth_stages,
        PS_OT_convert_to_mesh,
        PS_OT_render_growth,
        PS_OT_render_growth_cancelled,
        PS_OT_export_plant_config,
        PS_OT_breed,
        PS_OT_breed_strategy_save,
        PS_OT_breed_strategy_load,
    ]
    for cls in classes:
        bpy.utils.register_class(cls)
    register_group_menus()
    poser.start()
    bpy.types.Scene.ps_props = bpy.props.PointerProperty(type=PSProperties)
    bpy.types.Scene.ps_wizard_knobs = bpy.props.PointerProperty(type=PSWizardKnobs)
    bpy.types.Scene.ps_params = bpy.props.PointerProperty(type=PSParams)
    bpy.types.Scene.ps_pose = bpy.props.PointerProperty(type=poser.PSPose)
    bpy.types.Scene.ps_breeder = bpy.props.PointerProperty(type=PSBreederProps)
    if _depsgraph_load_active_knobs not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_depsgraph_load_active_knobs)
    if _ps_frame_change_rebuild not in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.append(_ps_frame_change_rebuild)
    bpy.app.handlers.load_post.append(_upgrade_opened_file)
    # the file that is already open; bpy.data is off limits during register()
    bpy.app.timers.register(_upgrade_opened_file, first_interval=0.1)
    # keeps direct ps_day edits + wizard knob changes rebuilding without any
    # keyframes present; the frame handler alone only fires on scrub/play
    from .wizard import _ensure_timer as _ps_ensure_timer
    _ps_ensure_timer()


def unregister():
    import bpy

    _clear_runtime_state(bpy)
    _purge_submodules()


if __name__ == "__main__":
    register()
