"""Import of plant files (.pla) saved by the original PlantStudio.

Every plant of the file becomes a saved preset, in a category named after the
file. So imported plants show up in Add Plant, Apply to Selected and the
gallery, and scenes that use them don't need the .pla file.
"""

import json
import os
import traceback
import zlib

import bpy
from bpy.props import CollectionProperty, StringProperty

from .operators import (DEFAULT_DAY, USER_PRESETS_DIR, _sanitize_name,
                        get_library)


def _may_write(path, source):
    """Importing a file again replaces its plants, but not those of another
    file with the same name, nor what the user saved."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("source") == source
    except FileNotFoundError:
        return True
    except ValueError:
        return False


def import_plants(path, progress=lambda done, total: None):
    """Save the plants of a .pla file: (category, their names, problems)."""
    from .core.breeding import params_from_dict, params_to_dict
    from .core.normalize import normalize_params
    from .core.pla_parser import parse_pla_file
    from .core.posing import posing_of_file
    from .core.thumbnail import draw_picture, save_png
    plants = parse_pla_file(path)
    if not plants:
        raise ValueError("no PlantStudio plants in this file")
    file_name = os.path.splitext(os.path.basename(path))[0]
    category = _sanitize_name(file_name).rstrip(". ") or "Imported"
    folder = os.path.join(USER_PRESETS_DIR, category)
    # not the path itself: people share their presets
    source = zlib.crc32(os.fsencode(os.path.normcase(os.path.abspath(path))))
    names, problems = [], []
    for i, plant in enumerate(plants):
        progress(i, len(plants))
        base = _sanitize_name(plant.name) or "plant"
        name, count = base, 1
        while name.lower() in [n.lower() for n in names] or not _may_write(
                os.path.join(folder, f"{name}.json"), source):
            count += 1
            name = f"{base} {count}"
        try:
            normalize_params(plant.params)
            day = int(getattr(plant.params.pGeneral, "age", 0) or DEFAULT_DAY)
            params = params_to_dict(plant.params)
            # drawn first: a plant that can't grow is not saved
            posed = posing_of_file(plant.params, plant.poses)
            picture = draw_picture(params_from_dict(params), day,
                                   posed.get("seed", 280), get_library()[1],
                                   posed.get("poses"))
        except Exception as e:
            traceback.print_exc()
            problems.append(f"Not imported: {plant.name}: {e}")
            continue
        if plant.damaged_poses:
            problems.append(f"{plant.name}: left out {plant.damaged_poses} "
                            f"damaged pose(s)")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, f"{name}.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"name": name, "category": category, "day": day,
                       "source": source, "params": params, **posed}, f)
        save_png(os.path.join(folder, f"{name}.png"), picture)
        names.append(name)
    return category, names, problems


class PS_OT_import_pla(bpy.types.Operator):
    bl_idname = "plantstudio.import_pla"
    bl_label = "Import .pla Files"
    bl_description = ("Add the plants of original PlantStudio files to your "
                      "saved plants")
    # SKIP_SAVE: files dropped earlier must not be imported again
    directory: StringProperty(subtype='DIR_PATH', options={'SKIP_SAVE'})
    files: CollectionProperty(type=bpy.types.OperatorFileListElement,
                              options={'SKIP_SAVE'})
    filter_glob: StringProperty(default="*.pla", options={'HIDDEN'})

    def invoke(self, context, _event):
        from .picker import close_menu
        close_menu()
        if self.files:  # dropped into the window
            return self.execute(context)
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        from .picker import register_group_menus
        paths = [os.path.join(self.directory, f.name) for f in self.files
                 if f.name]
        if not paths:
            self.report({'ERROR'}, "Choose a .pla file")
            return {'CANCELLED'}
        wm = context.window_manager
        wm.progress_begin(0, len(paths))
        imported = {}
        for i, path in enumerate(paths):
            try:
                category, names, problems = import_plants(
                    path, lambda done, total: wm.progress_update(
                        i + done / total))
            except Exception as e:
                self.report({'ERROR'}, f"{os.path.basename(path)}: {e}")
                continue
            for problem in problems:
                self.report({'WARNING'}, problem)
            if names:
                imported[category] = len(names)
        wm.progress_end()
        if not imported:
            return {'CANCELLED'}
        register_group_menus()
        self.report({'INFO'}, f"Imported {sum(imported.values())} plant(s) to "
                              + ", ".join(imported))
        if not bpy.app.background:
            bpy.ops.plantstudio.gallery('INVOKE_DEFAULT',
                                        group=next(iter(imported)))
        return {'FINISHED'}


class PS_FH_pla(bpy.types.FileHandler):
    """Drop .pla files into the 3D viewport to import them"""
    bl_idname = "PS_FH_pla"
    bl_label = "PlantStudio plants"
    bl_import_operator = "plantstudio.import_pla"
    bl_file_extensions = ".pla"

    @classmethod
    def poll_drop(cls, context):
        return context.area is not None and context.area.type == 'VIEW_3D'
