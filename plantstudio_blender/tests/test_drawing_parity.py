"""Details of the original's drawing that the port used to skip."""

import copy
import os

from plantstudio_blender.core import draw
from plantstudio_blender.core.breeding import set_value
from plantstudio_blender.core.factory import create_plant
from plantstudio_blender.core.mesh_buffer import MeshBuffer
from plantstudio_blender.core.normalize import normalize_params
from plantstudio_blender.core.param_sections import HINTS, id_for_path
from plantstudio_blender.core.pla_parser import registry_by_id
from plantstudio_blender.core.plant_library import SpeciesLibrary
from plantstudio_blender.core.tdo_parser import TdoLibrary
from plantstudio_blender.core.turtle import MeshTurtle

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
LIB = SpeciesLibrary(DATA_DIR)
TDOS = TdoLibrary.from_file(os.path.join(DATA_DIR, "3D object library.tdo"))


def drawn(species, sides=None, **values):
    """Mesh buffer of a grown species with some parameters changed."""
    source = LIB.get(species)
    params = copy.deepcopy(source.params)
    normalize_params(params)
    for pid, value in values.items():
        set_value(params, registry_by_id()[pid], value)
    plant = create_plant(params, seed=280, tdo_library=TDOS)
    plant.growTo(int(params.pGeneral.ageAtMaturity))
    turtle = MeshTurtle(MeshBuffer())
    if sides:
        turtle.stemSides = sides
    draw.draw_plant(plant, turtle)
    return turtle.mesh_buffer


def count(buffer, part):
    return sum(p == part for p in buffer.face_part_ids)


def test_stem_sides_only_change_stems():
    three, eight = drawn("tomato"), drawn("tomato", sides=8)
    leaf, stem = draw.kExportPartLeaf, draw.kExportPartInternode
    assert count(three, leaf) == count(eight, leaf) > 0
    assert count(eight, stem) > 2 * count(three, stem)


def test_back_colors_come_from_the_species():
    params = LIB.get("yellow tulip").params.leafTdoParams
    buffer = drawn("yellow tulip")
    assert buffer.back_colors[draw.kExportPartLeaf] == params.backfaceColor
    assert params.backfaceColor != params.faceColor
    assert draw.kExportPartInternode not in buffer.back_colors


def test_opposite_leaflets_share_the_rachis():
    petiole = draw.kExportPartPetiole
    alternate = drawn("tomato", kLeafCompoundNumLeaflets=7,
                      kLeafCompoundPinnateArrangement=0)
    opposite = drawn("tomato", kLeafCompoundNumLeaflets=7,
                     kLeafCompoundPinnateArrangement=1)
    leaf = draw.kExportPartLeaf
    assert count(alternate, leaf) == count(opposite, leaf) > 0
    assert count(opposite, petiole) < count(alternate, petiole)


def test_stipules_repeat():
    stipule = draw.kExportPartLeafStipule
    look = {"kStipuleObject3D": "Leaf, violet 2",
            "kStipuleScaleAtOptimalLeafBiomass": 20.0,
            "kStipuleFaceColor": (50, 200, 50)}
    one = count(drawn("tomato", kStipuleNumSections=1, **look), stipule)
    assert one and count(drawn("tomato", kStipuleNumSections=3, **look),
                         stipule) == 3 * one


def test_every_listed_parameter_has_a_hint():
    assert set(HINTS) <= set(registry_by_id()) and len(HINTS) == 340
    assert all(len(hint) > 10 for hint in HINTS.values())
    assert id_for_path("pAxillaryBud.object3D") == "kAxillaryBudObject3D"
