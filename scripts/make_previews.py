"""Draw the pictures of the bundled species for the plant picker, and the
flower bed the panel shows before there are any plants (data/welcome.png).

Usage: python scripts/make_previews.py     (needs numpy; about a minute)
Run it after adding species or changing how plants are drawn.
"""

import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DATA = ROOT / "plantstudio_blender" / "data"
OUT = DATA / "previews"

# the flower bed: species, place from left to right, depth, height
BED = (
    ("sunflower", -0.35, -0.6, 1.6), ("fireweed", 0.5, -0.6, 1.5),
    ("phlox", -0.7, -0.4, 1.15), ("iris", 0.75, -0.2, 1.0),
    ("Daylily", 0.1, -0.2, 1.15), ("red tulip", -0.3, 0.2, 0.8),
    ("yellow tulip", 0.35, 0.3, 0.7), ("coreopsis", -0.65, 0.4, 0.5),
    ("daisy", 0.05, 0.6, 0.45), ("lily-of-the-valley", 0.6, 0.6, 0.4),
    ("African violet", -0.25, 0.8, 0.28),
)


def draw(names):
    from plantstudio_blender.core.defaults import make_default_params
    from plantstudio_blender.core.plant_library import SpeciesLibrary
    from plantstudio_blender.core.posing import posing_of_file
    from plantstudio_blender.core.tdo_parser import TdoLibrary
    from plantstudio_blender.core.thumbnail import draw_picture, save_png
    library = SpeciesLibrary(str(DATA))
    tdos = TdoLibrary.from_file(str(DATA / "3D object library.tdo"))
    for name in names:
        species = library.get(name)
        params = species.params if species else make_default_params()
        # the age a new plant gets (PS_OT_load_preset)
        day = int(getattr(params.pGeneral, "age", 0) or 0) or 60
        posed = posing_of_file(params, species.poses if species else {})
        save_png(OUT / f"{name}.png", draw_picture(
            params, day, posed.get("seed", 280), tdos, posed.get("poses")))


def draw_bed():
    import numpy as np
    from plantstudio_blender.core.mesh_buffer import MeshBuffer
    from plantstudio_blender.core.plant_library import SpeciesLibrary
    from plantstudio_blender.core.tdo_parser import TdoLibrary
    from plantstudio_blender.core.thumbnail import grow, picture_of, save_png
    library = SpeciesLibrary(str(DATA))
    tdos = TdoLibrary.from_file(str(DATA / "3D object library.tdo"))
    bed = MeshBuffer()
    for number, (name, across, depth, height) in enumerate(BED):
        params = library.get(name).params
        plant = grow(params, int(params.pGeneral.age or 60), 280, tdos)
        points = np.array(plant.vertices)  # x is up, z across, y away
        low, high = points.min(axis=0), points.max(axis=0)
        points -= (low[0], (low[1] + high[1]) / 2, (low[2] + high[2]) / 2)
        points *= height / (high[0] - low[0])
        points += (0, -depth, -across)
        first = len(bed.vertices)
        bed.vertices += points.tolist()
        bed.faces += [[i + first for i in face] for face in plant.faces]
        bed.face_colors += plant.face_colors
        bed.face_part_ids += [(number, part) for part in plant.face_part_ids]
        bed.back_colors.update({(number, part): color for part, color
                                in plant.back_colors.items()})
    save_png(DATA / "welcome.png", picture_of(bed))


if __name__ == "__main__":
    from plantstudio_blender.core.plant_library import SpeciesLibrary
    names = [name for group in SpeciesLibrary(str(DATA)).menu_groups().values()
             for name in group] + ["Default plant"]
    OUT.mkdir(exist_ok=True)
    jobs = min(4, os.cpu_count() or 1)
    with ProcessPoolExecutor(jobs) as pool:
        list(pool.map(draw, [names[i::jobs] for i in range(jobs)]))
    draw_bed()
    print(f"{len(names)} pictures in {OUT}, and welcome.png")
