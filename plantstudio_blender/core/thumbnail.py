"""Small pictures of plants for the plant picker.

Drawn with numpy (part of every Blender) instead of a render, so saved
presets can get a picture while the panel is drawn, and the bundled ones can
be made without Blender (scripts/make_previews.py).
"""

import struct
import zlib

import numpy as np

from .draw import draw_plant
from .factory import create_plant
from .mesh_buffer import MeshBuffer
from .turtle import MeshTurtle

SIZE = 256
_FINE = 2  # drawn this many times larger, then averaged down
_BACKGROUND = (150, 163, 170)  # both white petals and dark stems stand out
_LIGHT = np.array([0.35, -0.75, 0.55])


def draw_picture(params, day, seed, tdo_library, poses=None):
    """(SIZE, SIZE, 3) uint8 picture of the plant, top row first."""
    return picture_of(grow(params, day, seed, tdo_library, poses))


def grow(params, day, seed, tdo_library, poses=None):
    """The mesh buffer of a plant at that age."""
    plant = create_plant(params, seed=seed, tdo_library=tdo_library)
    plant.poses = poses or {}
    plant.growTo(day)
    turtle = MeshTurtle(MeshBuffer())
    draw_plant(plant, turtle)
    return turtle.mesh_buffer


def picture_of(buffer):
    side = SIZE * _FINE
    pixels = np.empty((side * side, 3))
    pixels[:] = _BACKGROUND
    if buffer.faces:
        at, colors = _dots(buffer, side)
        pixels[at] = colors  # sorted: the nearest dot is written last
    fine = pixels.reshape(SIZE, _FINE, SIZE, _FINE, 3)
    return fine.mean(axis=(1, 3)).round().astype(np.uint8)


def _dots(buffer, side):
    """Cover every triangle with dots: (pixel index, color), far to near."""
    x, y, z = np.array(buffer.vertices).T
    points = np.column_stack((-z, y, x))  # upright, like in Blender
    toward = np.array([0.35, -1.0, 0.25])  # to the viewer
    toward /= np.linalg.norm(toward)
    right = np.cross((0.0, 0.0, 1.0), toward)
    right /= np.linalg.norm(right)
    seen = points @ np.column_stack((right, -np.cross(toward, right), toward))
    low, high = seen[:, :2].min(axis=0), seen[:, :2].max(axis=0)
    scale = side * 0.92 / max((high - low).max(), 1e-9)
    seen[:, :2] = (seen[:, :2] - (low + high) / 2) * scale + side / 2

    faces = np.array(buffer.faces)
    a, b, c = (points[faces[:, i]] for i in range(3))
    normal = np.cross(b - a, c - a)
    normal /= np.maximum(np.linalg.norm(normal, axis=1), 1e-12)[:, None]
    front = np.array(buffer.face_colors, dtype=float)
    back = np.array([buffer.back_colors.get(part, color) for part, color
                     in zip(buffer.face_part_ids, buffer.face_colors)],
                    dtype=float)
    colors = np.where((normal @ toward)[:, None] >= 0, front, back)
    light = _LIGHT / np.linalg.norm(_LIGHT)
    colors *= (0.6 + 0.4 * np.abs(normal @ light))[:, None]

    a, b, c = (seen[faces[:, i]] for i in range(3))
    ab, ac = (b - a)[:, :2], (c - a)[:, :2]
    area = np.abs(ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]) / 2
    longest = np.sqrt(np.maximum(np.maximum((ab ** 2).sum(1), (ac ** 2).sum(1)),
                                 ((ab - ac) ** 2).sum(1)))
    count = np.ceil(3 * area + 2 * longest).astype(int) + 1
    face = np.repeat(np.arange(len(faces)), count)
    # evenly spread dots (the R2 sequence), folded into the triangle
    n = np.arange(len(face)) - np.repeat(np.cumsum(count) - count, count)
    u, v = (n * 0.7548776662466927) % 1, (n * 0.5698402909980532) % 1
    outside = u + v > 1
    u[outside], v[outside] = 1 - u[outside], 1 - v[outside]
    dots = (a[face] + (b - a)[face] * u[:, None] + (c - a)[face] * v[:, None])
    order = np.argsort(dots[:, 2], kind="stable")
    column, row = dots[order, :2].astype(int).clip(0, side - 1).T
    return row * side + column, colors[face[order]]


def save_png(path, picture):
    height, width, _ = picture.shape
    # each row stored as its difference from the row above packs well
    rows = np.diff(picture.astype(int), axis=0, prepend=0).astype(np.uint8)
    data = np.hstack((np.full((height, 1), 2, np.uint8),
                      rows.reshape(height, -1))).tobytes()

    def chunk(kind, body):
        return (struct.pack(">I", len(body)) + kind + body
                + struct.pack(">I", zlib.crc32(kind + body)))

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height,
                                             8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(data, 9)) + chunk(b"IEND", b""))
