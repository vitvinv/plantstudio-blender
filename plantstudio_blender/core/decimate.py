"""Blender's Decimate modifier (Collapse mode) without Blender.

A port of bmesh_decimate_collapse.cc, BLI_quadric and BLI_heap (GPL-2.0-or-later,
Blender Authors). The result has the same vertices and faces as the modifier.
For that the port also follows Blender in what looks like detail: 32-bit
rounding, the order of the edges and which of two equal edges goes first.

To get exactly what the modifier gives, pass the vertices as the add-on's
objects have them: in meters (turtle scale 0.001), with z up. In other axes
another one of two equal edges may go first.
"""

from array import array

import numpy as np

__all__ = ["simplify_mesh"]

_INVALID = float(np.finfo(np.float32).max)  # cannot collapse for now
_EPSILON = float(np.finfo(np.float32).eps)
_FLAT = float(np.float32(1e-12))  # below this cost edges go by length
_BOUNDARY_WEIGHT = 100.0

_cell = array("f", [0.0])


def _f32(x):
    _cell[0] = x
    return _cell[0]


def _dot(a, b):
    return a[:, 0] * b[:, 0] + a[:, 1] * b[:, 1] + a[:, 2] * b[:, 2]


def _cross(a, b):
    return np.stack((a[:, 1] * b[:, 2] - a[:, 2] * b[:, 1],
                     a[:, 2] * b[:, 0] - a[:, 0] * b[:, 2],
                     a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]), axis=1)


def _unit(v, inverse=False):
    """Unit vectors, zero for the shortest ones. Blender has two versions of
    this, v / length and v * (1 / length); their last digits differ."""
    square = _dot(v, v)
    good = square > 1e-35
    length = np.sqrt(np.where(good, square, 1))[:, None]
    return np.where(good[:, None],
                    v * (1 / length) if inverse else v / length, 0)


def _vertex_normals(points, faces):
    """Mean of the faces' normals by their angle at the vertex, with Blender's
    formulas: Newell's for the faces and a fast acos for the angles."""
    here = points[faces]
    normals = np.zeros((len(faces), 3), dtype=np.float32)
    for i in range(3):
        a, b = here[:, i - 1], here[:, i]
        less, more = a - b, a + b
        normals += less[:, (1, 2, 0)] * more[:, (2, 0, 1)]
    normals = _unit(normals, inverse=True)
    normals[~normals.any(axis=1), 2] = 1
    cos = _dot(_unit((here[:, (2, 0, 1)] - here).reshape(-1, 3)),
               _unit((here[:, (1, 2, 0)] - here).reshape(-1, 3)))
    f32 = np.float32
    x = np.abs(cos)
    x = np.where(x < 1, 1 - (1 - x), f32(1))
    angle = np.sqrt(1 - x) * (
        f32(1.5707963267) + x * (f32(-0.213300989) + x * (
            f32(0.077980478) + x * f32(-0.02164095))))
    angle = np.where(cos < 0, f32(np.pi) - angle, angle)
    total = np.zeros_like(points)
    np.add.at(total, faces.ravel(),
              np.repeat(normals, 3, axis=0) * angle[:, None])
    loose = np.bincount(faces.ravel(), minlength=len(points)) == 0
    total[loose] = points[loose]
    return _unit(total)


def _edges_of(faces):
    """The edges in the order Blender makes them, and the edge from every
    corner to the next one."""
    ends = np.sort(np.stack((faces[:, (2, 0, 1)], faces), axis=2)
                   .reshape(-1, 2), axis=1).astype(np.int64)
    _, first, edge = np.unique((ends[:, 0] << 32) | ends[:, 1],
                               return_index=True, return_inverse=True)
    low = ends[first, 0]
    # big meshes: Blender sorts the edges into 8 tables
    order = np.lexsort((first, low & 7 if len(faces) >= 1000 else low * 0))
    place = np.empty_like(order)
    place[order] = np.arange(len(order))
    return ends[first[order]], place[edge].reshape(-1, 3)[:, (1, 2, 0)]


def _planes(normals, points):
    """Quadrics of planes: squared distance as a2 b2 c2 ab ac bc ad bd cd d2."""
    a, b, c = normals.T
    d = -_dot(normals, points.astype(float))
    return np.stack((a * a, b * b, c * c, a * b, a * c, b * c,
                     a * d, b * d, c * d, d * d), axis=1)


def _quadrics_of(points, faces, face_normals, edges, corner_edges):
    quadrics = np.zeros((len(points), 10))
    corners = points[faces]
    center = (corners[:, 0] + corners[:, 1] + corners[:, 2]) * (
        np.float32(1) / np.float32(3))
    np.add.at(quadrics, faces.ravel(), np.repeat(
        _planes(face_normals.astype(float), center), 3, axis=0))
    # an open border holds its place with a plane across the face
    uses = np.bincount(corner_edges.ravel(), minlength=len(edges))
    face_of = np.empty(len(edges), dtype=int)
    face_of[corner_edges.ravel()] = np.repeat(np.arange(len(faces)), 3)
    border = np.flatnonzero(uses == 1)
    a, b = points[edges[border, 0]], points[edges[border, 1]]
    across = _cross(b - a, face_normals[face_of[border]]).astype(float)
    length = np.sqrt(_dot(across, across))
    good = length > _EPSILON
    across = across[good] * (1 / length[good])[:, None]
    border = border[good]
    walls = _planes(across, (np.float32(0.5) * (a + b))[good])
    np.add.at(quadrics, edges[border].ravel(),
              np.repeat(walls * _BOUNDARY_WEIGHT, 2, axis=0))
    return quadrics


def _target(p, q, a, b):
    """The best point for an edge with quadrics p and q, ends a and b."""
    a2, b2, c2, ab, ac, bc, ad, bd, cd, _ = map(float.__add__, p, q)
    xx = b2 * c2 - bc * bc
    det = a2 * xx - ab * (ab * c2 - ac * bc) + ac * (ab * bc - ac * b2)
    if abs(det) > 1e-8:
        inv = 1.0 / det
        xx *= inv
        xy = (bc * ac - ab * c2) * inv
        xz = (ab * bc - b2 * ac) * inv
        yy = (a2 * c2 - ac * ac) * inv
        yz = (ab * ac - a2 * bc) * inv
        zz = (a2 * b2 - ab * ab) * inv
        return (-(xx * ad + xy * bd + xz * cd),
                -(xy * ad + yy * bd + yz * cd),
                -(xz * ad + yz * bd + zz * cd))
    return (0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]), 0.5 * (a[2] + b[2]))


def _error(q, x, y, z):
    a2, b2, c2, ab, ac, bc, ad, bd, cd, d2 = q
    return (a2 * (x * x) + ab * 2 * (x * y) + ac * 2 * (x * z) + ad * 2 * x
            + b2 * (y * y) + bc * 2 * (y * z) + bd * 2 * y
            + c2 * (z * z) + cd * 2 * z + d2)


def _dot32(a, b):
    return _f32(_f32(_f32(a[0] * b[0]) + _f32(a[1] * b[1]))
                + _f32(a[2] * b[2]))


def _minus32(a, b):
    return _f32(a[0] - b[0]), _f32(a[1] - b[1]), _f32(a[2] - b[2])


class _Heap:
    """Edges by cost. Python's heapq would order equal costs differently."""

    def __init__(self, size):
        self.tree = []
        self.place = [-1] * size
        self.cost = [0.0] * size

    def _up(self, i):
        tree, place, cost = self.tree, self.place, self.cost
        edge = tree[i]
        value = cost[edge]
        while i:
            parent = (i - 1) >> 1
            other = tree[parent]
            if cost[other] < value:
                break
            tree[i] = other
            place[other] = i
            i = parent
        tree[i] = edge
        place[edge] = i

    def _down(self, i):
        tree, place, cost = self.tree, self.place, self.cost
        size = len(tree)
        edge = tree[i]
        value = cost[edge]
        while True:
            child = 2 * i + 1
            if child >= size:
                break
            other = tree[child]
            least = cost[other]
            if child + 1 < size and cost[tree[child + 1]] < min(least, value):
                child += 1
                other = tree[child]
            elif not least < value:
                break
            tree[i] = other
            place[other] = i
            i = child
        tree[i] = edge
        place[edge] = i

    def set(self, edge, value):
        if self.place[edge] < 0:
            self.cost[edge] = value
            self.tree.append(edge)
            self._up(len(self.tree) - 1)
        elif value != self.cost[edge]:
            move = self._up if value < self.cost[edge] else self._down
            self.cost[edge] = value
            move(self.place[edge])

    def pop(self):
        tree = self.tree
        top, last = tree[0], tree.pop()
        self.place[top] = -1
        if tree:
            tree[0] = last
            self._down(0)
        return top

    def remove(self, edge):
        tree, place = self.tree, self.place
        i = place[edge]
        if i < 0:
            return
        while i:  # to the top, whatever it costs
            parent = (i - 1) >> 1
            tree[i] = tree[parent]
            place[tree[i]] = i
            i = parent
        tree[0] = edge
        self.pop()


class _Mesh:
    """Corner c belongs to face c // 3. rings holds the edges around every
    vertex and sides the corners whose edge is this one; both in the order
    of Blender's linked lists."""

    def __init__(self, points, faces):
        edges, corner_edges = _edges_of(faces)
        corners = points[faces]
        normals = _unit(_cross(corners[:, 0] - corners[:, 1],
                               corners[:, 1] - corners[:, 2]), inverse=True)
        self.quadrics = _quadrics_of(points, faces, normals, edges,
                                     corner_edges).tolist()
        self.normals = _vertex_normals(points, faces).tolist()
        self.points = points.tolist()
        self.ends = edges.tolist()
        self.corner_vertex = faces.ravel().tolist()
        self.corner_edge = corner_edges.ravel().tolist()
        self.rings = [[] for _ in self.points]
        for edge, (a, b) in enumerate(self.ends):
            self.rings[a].append(edge)
            self.rings[b].append(edge)
        self.sides = [[] for _ in self.ends]
        for corner, edge in enumerate(self.corner_edge):
            self._add_side(edge, corner)
        self.alive = [True] * len(faces)
        self.count = len(faces)
        self.heap = _Heap(len(self.ends))
        for edge in range(len(self.ends)):
            self.weigh(edge)

    def _add_side(self, edge, corner):
        sides = self.sides[edge]
        self.sides[edge] = [corner] + sides[1:] + sides[:1]
        self.corner_edge[corner] = edge

    def weigh(self, edge):
        if not 0 < len(self.sides[edge]) < 3:
            self.heap.remove(edge)
            return
        a, b = self.ends[edge]
        p, q = self.quadrics[a], self.quadrics[b]
        at = _target(p, q, self.points[a], self.points[b])
        cost = abs(_f32(_error(p, *at) + _error(q, *at)))
        if cost < _FLAT:  # flat: the shortest edges first
            apart = _minus32(self.points[a], self.points[b])
            cost = _f32(_f32(
                abs(_dot32(self.normals[a], self.normals[b]))
                / min(-_dot32(apart, apart), -_EPSILON)) - cost)
        self.heap.set(edge, cost)

    def _fan(self, vertex):
        """The corners at a vertex, from the one where Blender starts."""
        fan = [corner for edge in self.rings[vertex]
               for corner in self.sides[edge]
               if self.corner_vertex[corner] == vertex]
        if fan:
            first = next(self.sides[edge][0] for edge in self.rings[vertex]
                         if self.sides[edge])
            if self.corner_vertex[first] != vertex:
                first = first // 3 * 3 + (first + 1) % 3
            start = fan.index(first)
            fan = fan[start:] + fan[:start]
        return fan

    def _pinches(self, edge):
        """Would the collapse glue parts of the mesh together?"""
        a, b = self.ends[edge]
        around = set()
        for end in (a, b):
            for other in self.rings[end]:
                if not 0 < len(self.sides[other]) < 3:
                    return True
        for other in self.rings[a]:
            around.update(self.ends[other])
        for corner in self.sides[edge]:
            first = corner // 3 * 3
            around.difference_update(self.corner_vertex[first:first + 3])
        return any(end in around for other in self.rings[b]
                   for end in self.ends[other])

    def _flips(self, edge, at):
        """Would a face turn over or vanish?"""
        points, corner_vertex = self.points, self.corner_vertex
        tx, ty, tz = at
        for end in self.ends[edge]:
            hx, hy, hz = points[end]
            for other in self.rings[end]:
                if other == edge:
                    continue
                for corner in self.sides[other]:
                    if corner_vertex[corner] != end:
                        continue
                    first = corner // 3 * 3
                    before = first + (corner + 2) % 3
                    if self.corner_edge[before] == edge:
                        continue
                    px, py, pz = points[corner_vertex[before]]
                    x, y, z = points[corner_vertex[first + (corner + 1) % 3]]
                    x, y, z = px - x, py - y, pz - z
                    ax, ay, az = px - hx, py - hy, pz - hz
                    bx, by, bz = px - tx, py - ty, pz - tz
                    ax, ay, az = (y * az - z * ay, z * ax - x * az,
                                  x * ay - y * ax)
                    bx, by, bz = (y * bz - z * by, z * bx - x * bz,
                                  x * by - y * bx)
                    if ax * bx + ay * by + az * bz <= 0.01 * (
                            ax * ax + ay * ay + az * az
                            + bx * bx + by * by + bz * bz):
                        return True
        return False

    def _share(self, at, a, b):
        """How far along the edge the new point is."""
        if all(abs(p - q) <= _EPSILON for p, q in zip(a, b)):
            return 0.5
        along = _minus32(b, a)
        length = _dot32(along, along)
        return _f32(_dot32(along, _minus32(at, a)) / length) \
            if length > 0 else 0.0

    def collapse(self, edge):
        """Join the ends of an edge, or put the edge off."""
        heap, ends, rings, sides = self.heap, self.ends, self.rings, self.sides
        corner_edge, corner_vertex = self.corner_edge, self.corner_vertex
        keep, gone = ends[edge]
        if self._pinches(edge):
            return heap.set(edge, _INVALID)
        at = tuple(map(_f32, _target(
            self.quadrics[keep], self.quadrics[gone],
            self.points[keep], self.points[gone])))
        if self._flips(edge, at):
            return heap.set(edge, _INVALID)
        merged = []  # (edge that goes, edge that takes its place)
        for corner in sides[edge]:
            first = corner // 3 * 3
            pair = (corner_edge[first + (corner + 2) % 3],
                    corner_edge[first + (corner + 1) % 3])
            merged.append(pair if gone in ends[pair[0]] else pair[::-1])
        if len(merged) == 2 and set(merged[0]) & set(merged[1]):
            return heap.set(edge, _INVALID)

        share = self._share(at, self.points[keep], self.points[gone])
        for corner in sides[edge]:
            face = corner // 3
            self.alive[face] = False
            self.count -= 1
            for c in range(face * 3, face * 3 + 3):
                if corner_edge[c] != edge:
                    sides[corner_edge[c]].remove(c)
        sides[edge] = []
        rings[keep].remove(edge)
        rings[gone].remove(edge)
        for other in rings[gone]:
            for corner in sides[other]:
                if corner_vertex[corner] == gone:
                    corner_vertex[corner] = keep
                else:
                    corner = corner // 3 * 3 + (corner + 1) % 3
                    if corner_vertex[corner] == gone:
                        corner_vertex[corner] = keep
            pair = ends[other]
            pair[pair.index(gone)] = keep
        rings[keep] += rings[gone]
        rings[gone] = None
        for old, new in merged:
            while sides[old]:
                self._add_side(new, sides[old].pop(0))
            for end in ends[old]:
                rings[end].remove(old)
            heap.remove(old)

        self.points[keep] = at
        self.quadrics[keep] = list(map(
            float.__add__, self.quadrics[keep], self.quadrics[gone]))
        rest = _f32(1.0 - share)
        normal = [_f32(_f32(rest * p) + _f32(share * q)) for p, q
                  in zip(self.normals[keep], self.normals[gone])]
        square = _dot32(normal, normal)
        scale = _f32(1.0 / _f32(square ** 0.5)) if square > 1e-35 else 0.0
        self.normals[keep] = [_f32(x * scale) for x in normal]

        for other in rings[keep]:
            self.weigh(other)
        for corner in self._fan(keep):  # what was put off may work now
            outer = corner_edge[corner // 3 * 3 + (corner + 1) % 3]
            if heap.place[outer] < 0 or heap.cost[outer] == _INVALID:
                self.weigh(outer)


def simplify_mesh(vertices, faces, face_colors, ratio=0.2):
    """Decimate triangles to `ratio` of their number.

    Returns {"vertices", "faces", "face_colors"} like
    MeshBuffer.to_mesh_data(). Like the modifier it can stop earlier, when no
    edge is left that could go without breaking the shape.
    """
    faces = np.asarray(faces, dtype=np.int64).reshape(-1, 3)
    if ratio >= 1 or len(faces) <= 3:
        return {"vertices": list(vertices), "faces": faces.tolist(),
                "face_colors": list(face_colors)}
    target = int(np.float32(len(faces)) * np.float32(ratio))
    mesh = _Mesh(np.asarray(vertices, dtype=np.float32).reshape(-1, 3), faces)
    heap = mesh.heap
    while (mesh.count > target and heap.tree
           and heap.cost[heap.tree[0]] != _INVALID):
        mesh.collapse(heap.pop())
    number = {}
    points = []
    for vertex, point in enumerate(mesh.points):
        if mesh.rings[vertex] is not None:
            number[vertex] = len(points)
            points.append(tuple(point))
    kept = [face for face, alive in enumerate(mesh.alive) if alive]
    return {"vertices": points,
            "faces": [[number[v] for v in mesh.corner_vertex[f * 3:f * 3 + 3]]
                      for f in kept],
            "face_colors": [face_colors[f] for f in kept]}
