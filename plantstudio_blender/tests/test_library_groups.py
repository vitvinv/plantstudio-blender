"""The species menu groups, and the bundled Plant Exchange species."""

import os

import pytest

from plantstudio_blender.core.draw import draw_plant
from plantstudio_blender.core.factory import grow_species
from plantstudio_blender.core.mesh_buffer import MeshBuffer
from plantstudio_blender.core.plant_library import SpeciesLibrary, iter_embedded_tdos
from plantstudio_blender.core.tdo_parser import TdoLibrary
from plantstudio_blender.core.turtle import MeshTurtle

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
LIB = SpeciesLibrary(DATA_DIR)
COMMUNITY = [s for s in LIB.species if s.category.startswith("community/")]
OWN = [s for s in LIB.species if not s.category.startswith("community/")]


def test_every_species_is_in_one_group():
    groups = LIB.menu_groups()
    shown = [n for names in groups.values() for n in names]
    assert len(shown) == len(set(shown))
    hidden = {s.name for s in LIB.species
              if not s.category.startswith("Tutorial")} - set(shown)
    assert hidden == {"flower to test all parts"}
    assert not any("version" in g or "Tutorial" in g for g in groups)
    assert "Daylily" in groups["Garden flowers"]


def test_community_names_are_free():
    # species are looked up by name: a clash would replace the plant in
    # users' scenes and presets
    assert len(COMMUNITY) == 71
    names = [s.name.lower() for s in COMMUNITY]
    assert len(set(names)) == len(names)
    assert not set(names) & {s.name.lower() for s in OWN}


def test_community_does_not_change_shared_3d_objects():
    # several species embed different shapes under one name
    first = {}
    for path in sorted(p for p in os.listdir(DATA_DIR) if p.endswith(".pla")):
        for s in LIB.categories[path[:-4]]:
            for tdo in iter_embedded_tdos(s.params):
                first.setdefault(tdo.name, tdo)
    assert all(LIB.embedded_tdos[name] is tdo for name, tdo in first.items())


@pytest.mark.parametrize("species", COMMUNITY, ids=lambda s: s.name)
def test_community_species_draws(species):
    tdos = TdoLibrary.from_file(os.path.join(DATA_DIR, "3D object library.tdo"))
    plant = grow_species(species, species.params.pGeneral.ageAtMaturity,
                         seed=280, tdo_library=tdos)
    buffer = MeshBuffer()
    draw_plant(plant, MeshTurtle(buffer))
    assert buffer.stats()[1] > 100
