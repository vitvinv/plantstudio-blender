"""Posing: single parts turned, resized or hidden (core/posing.py)."""

import os

import pytest

from plantstudio_blender.core import posing
from plantstudio_blender.core.draw import draw_plant
from plantstudio_blender.core.factory import create_plant
from plantstudio_blender.core.mesh_buffer import MeshBuffer
from plantstudio_blender.core.plant_library import SpeciesLibrary
from plantstudio_blender.core.tdo_parser import TdoLibrary
from plantstudio_blender.core.turtle import MeshTurtle

DATA = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
LIBRARY = SpeciesLibrary(DATA)
TDOS = TdoLibrary.from_file(os.path.join(DATA, "3D object library.tdo"))


def posed(category, name):
    return next(s for s in LIBRARY.categories[category] if s.name == name)


def fuchsia(poses=None):
    plant = create_plant(posed("community/Garden flowers", "fuchsia"),
                         seed=13, tdo_library=TDOS)
    plant.growTo(61)
    plant.poses = poses or {}
    return plant


def draw(plant, **options):
    turtle = MeshTurtle(MeshBuffer())
    draw_plant(plant, turtle, **options)
    return turtle.mesh_buffer


def drawn(plant, **options):
    """{part number: its faces as corner points}"""
    buffer = draw(plant, **options)
    faces = {}
    ends = [first for first, _ in buffer.owners[1:]] + [len(buffer.faces)]
    for (first, number), end in zip(buffer.owners, ends):
        faces.setdefault(number, []).extend(
            [buffer.vertices[i] for i in face]
            for face in buffer.faces[first:end])
    return faces


def extent(points):
    return max(max(axis) - min(axis) for axis in zip(*points))


def corners(faces):
    return [point for face in faces for point in face]


@pytest.mark.parametrize("category, name, number_of_poses, idle", [
    ("Tutorial Lesson - Posing", "Black-eyed Susan", 17, 0),
    ("community/Garden flowers", "fuchsia", 26, 2)])  # two change nothing
def test_poses_of_the_original_find_their_parts(category, name,
                                                number_of_poses, idle):
    species = posed(category, name)
    assert len(species.poses) == number_of_poses
    saved = posing.posing_of_file(species.params, species.poses)
    assert len(saved["poses"]) == number_of_poses - idle
    plant = create_plant(species, seed=saved["seed"], tdo_library=TDOS)
    plant.growTo(int(species.params.pGeneral.age))
    before = draw(plant).vertices
    plant.poses = posing.from_json(posing.to_json(saved["poses"]))
    assert len(posing.looks_of(plant)) == number_of_poses - idle
    assert draw(plant).vertices != before
    plant.poses = {}
    assert draw(plant).vertices == before  # nothing stays on the plant


def test_poses_wait_until_the_plant_is_back():
    species = posed("community/Garden flowers", "fuchsia")
    saved = posing.posing_of_file(species.params, species.poses)
    other = create_plant(species, seed=saved["seed"] + 1, tdo_library=TDOS)
    other.growTo(61)
    other.poses = saved["poses"]
    assert posing.looks_of(other) == {}


def test_hidden_part_takes_what_grows_on_it():
    plant = fuchsia()
    parts = posing.parts_of(plant)
    every = drawn(plant)
    stem = parts[10]
    posing.set_value(plant, stem, "hide", True)
    above, left = set(), posing._grows_on(stem)
    while left:
        part = left.pop()
        above.add(part.partID)
        left += posing._grows_on(part)
    rest = drawn(plant)
    assert set(every) - set(rest) == ({10} | above) & set(every)
    # the others don't move
    assert all(rest[number] == every[number] for number in rest)
    assert set(drawn(plant, show_hidden=True)) == set(every)
    leaf = parts[11]
    assert leaf.getName() == "leaf" and 11 in above
    posing.set_value(plant, leaf, "hide", False)
    assert set(drawn(plant)) - set(rest) == {11}


def test_turning_a_stem_carries_what_grows_on_it():
    plant = fuchsia()
    parts = posing.parts_of(plant)
    before = drawn(plant)
    posing.set_value(plant, parts[10], "y", 40.0)
    after = drawn(plant)
    assert after[11] != before[11]
    assert extent(corners(after[11])) == pytest.approx(
        extent(corners(before[11])), rel=0.5)
    assert after[5] == before[5]  # below it


def test_size_of_one_part_and_of_everything_above():
    plant = fuchsia()
    parts = posing.parts_of(plant)
    before = drawn(plant)
    posing.set_value(plant, parts[11], "scale", 300.0)
    assert extent(corners(drawn(plant)[11])) > \
        1.5 * extent(corners(before[11]))
    plant.poses = {}
    posing.set_value(plant, parts[10], "scale", 300.0)
    assert drawn(plant)[11] == before[11]  # only the stem: no 3D objects
    posing.set_value(plant, parts[10], "above", True)
    grown = extent(corners(drawn(plant)[11]))
    assert grown > 1.5 * extent(corners(before[11]))
    # its own size wins, and going back to the branch's leaves no pose
    posing.set_value(plant, parts[11], "scale", 100.0)
    assert extent(corners(drawn(plant)[11])) == pytest.approx(
        extent(corners(before[11])))
    posing.set_value(plant, parts[11], "scale", 300.0)
    assert set(plant.poses) == {10}


def test_only_changes_are_kept():
    plant = fuchsia()
    leaf = posing.parts_of(plant)[11]
    posing.set_value(plant, leaf, "x", 10.0)
    posing.set_value(plant, leaf, "length", 50.0)
    pose = plant.poses[11]
    assert pose == {"part": "leaf", "sway": round(leaf.randomSwayIndex, 6),
                    "x": 10.0, "length": 50.0}
    posing.set_value(plant, leaf, "x", 0.0)
    posing.set_value(plant, leaf, "length", 100.0)
    assert plant.poses == {}


def test_poses_stay_while_the_plant_grows():
    plant = fuchsia()
    leaf = posing.parts_of(plant)[11]
    posing.set_value(plant, leaf, "x", 10.0)
    poses = plant.poses
    for day in (30, 45, 70):
        plant = fuchsia(poses) if day == 61 else create_plant(
            posed("community/Garden flowers", "fuchsia"), seed=13,
            tdo_library=TDOS)
        plant.growTo(day)
        plant.poses = poses
        assert (11 in posing.looks_of(plant)) == (
            11 in posing.parts_of(plant)), day


def test_every_face_has_an_owner():
    plant = fuchsia()
    buffer = draw(plant)
    assert buffer.owners[0][0] == 0
    assert {number for _, number in buffer.owners} <= \
        set(posing.parts_of(plant))
