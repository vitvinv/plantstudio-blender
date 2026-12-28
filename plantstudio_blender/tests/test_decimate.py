"""Tests of core/decimate.py, the Decimate modifier without Blender.
scripts/blender_smoke.py compares it with the modifier on real plants."""

import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from plantstudio_blender.core.decimate import simplify_mesh
from plantstudio_blender.core.draw import draw_plant
from plantstudio_blender.core.factory import grow_species
from plantstudio_blender.core.mesh_buffer import MeshBuffer
from plantstudio_blender.core.plant_library import SpeciesLibrary
from plantstudio_blender.core.tdo_parser import TdoLibrary
from plantstudio_blender.core.turtle import MeshTurtle

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")

# what the modifier of Blender 4.5.1 and 5.3.1 makes of sheet() at ratio 0.2
BLENDER_POINTS = [
    (0, 0, 0), (0.5006181, -8.25782627e-06, 0.000443204626), (0.620867074,
    -9.58314849e-05, 0.0184449125), (0.751086235, 5.2567998e-06,
    0.0636052489), (0.918507516, 4.12959525e-05, 0.174371645), (1.12443542,
    5.02307557e-06, 0.391138941), (0.481175989, 0.375517696,
    0.000698278775), (0.617685854, 0.321631283, 0.0156941265), (0.878551543,
    0.335797012, 0.146590292), (1.00393486, 0.354602844, 0.255008161), (0,
    0.625, 0), (0.62758404, 0.624977887, 0.0239341035), (0.752503037,
    0.625020564, 0.0649961233), (0.923406303, 0.625096977, 0.183540776),
    (1.12422335, 0.625020206, 0.391342372), (0.410029858, 0.624983966,
    0.00143598334)
]
BLENDER_FACES = [
    [1, 6, 0], [1, 7, 6], [1, 2, 7], [2, 3, 7], [3, 4, 8], [4, 9, 8], [4, 5,
    9], [10, 0, 6], [6, 7, 11], [7, 3, 12], [7, 12, 11], [3, 8, 13], [3, 13,
    12], [8, 9, 13], [9, 5, 14], [9, 14, 13], [6, 15, 10], [6, 11, 15]
]


def sheet():
    """A sheet, flat on the left and bent on the right: 90 triangles."""
    points = [(x / 8, y / 8,
               max(0, x - 4) ** 2 / 64 + (x * y % 3) / 256 * (x > 3))
              for y in range(6) for x in range(10)]
    faces = []
    for y in range(5):
        for x in range(9):
            a = y * 10 + x
            faces += [[a, a + 1, a + 11], [a, a + 11, a + 10]]
    return points, faces


def test_same_as_the_modifier():
    points, faces = sheet()
    out = simplify_mesh(points, faces, range(len(faces)), ratio=0.2)
    assert out["faces"] == BLENDER_FACES
    assert np.array_equal(np.float32(out["vertices"]),
                          np.float32(BLENDER_POINTS))


def test_faces_keep_their_colors():
    points, faces = sheet()
    colors = ["left" if x < 4 else "right"
              for _ in range(5) for x in range(9) for _ in "ab"]
    out = simplify_mesh(points, faces, colors, ratio=0.5)
    assert len(out["face_colors"]) == len(out["faces"]) == 45
    for face, color in zip(out["faces"], out["face_colors"]):
        middle = sum(out["vertices"][i][0] for i in face) / 3
        assert (color == "left") == (middle < 0.5), (middle, color)


def test_nothing_to_do():
    points, faces = sheet()
    colors = list(range(len(faces)))
    assert simplify_mesh(points, faces, colors, ratio=1.0) == {
        "vertices": points, "faces": faces, "face_colors": colors}
    # the modifier leaves such small meshes alone as well
    assert simplify_mesh(points, faces[:3], colors[:3])["faces"] == faces[:3]


@pytest.mark.parametrize("name", ["phlox", "sunflower", "Daylily"])
def test_plants(name):
    tdos = TdoLibrary.from_file(os.path.join(DATA_DIR,
                                             "3D object library.tdo"))
    plant = grow_species(SpeciesLibrary(DATA_DIR).get(name), 200, seed=280,
                         tdo_library=tdos)
    buffer = MeshBuffer()
    turtle = MeshTurtle(buffer)
    turtle.setScale_pixelsPerMm(0.001)
    draw_plant(plant, turtle)
    data = buffer.to_mesh_data()
    out = simplify_mesh(data["vertices"], data["faces"], data["face_colors"])
    assert len(out["faces"]) == int(len(data["faces"]) * 0.2)
    assert set(out["face_colors"]) <= set(data["face_colors"])
    corners = np.array(out["vertices"])[np.array(out["faces"])]
    area = np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0],
                                   corners[:, 2] - corners[:, 0]), axis=1)
    assert (area > 0).all()
