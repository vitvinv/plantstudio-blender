"""Parse PlantStudio .tdo 3D object files.

Format (text):
    Name=Tutorial leaf
      Point=0 0 0
      Triangle=1 2 3
"""


class AssetError(Exception):
    """Raised when a required asset (TDO / 3D object) cannot be loaded.

    The message names the exact asset and the reason it failed, so
    missing/broken references surface instead of silently falling
    back to a primitive placeholder.
    """


class Tdo:
    def __init__(self, name, points, triangles, uvs=None):
        self.name = name
        self.points = points          # list of (x, y, z)
        self.triangles = triangles    # list of (i, j, k) 1-based indices
        # texture position of every triangle's corners, (u, v) * 3, of a mesh
        # that has a UV map; None: corner_uvs() works them out
        self.uvs = uvs
        self._fitted_uvs = None

    def corner_uvs(self):
        """The shape spread over a whole square picture: the stem end is at
        its bottom, the tip at its top, the front faces the viewer."""
        if self.uvs is not None:
            return self.uvs
        if self._fitted_uvs is None and self.triangles:
            used = [self.points[i - 1]
                    for i in {i for tri in self.triangles for i in tri}]
            # shapes grow along -Y and many of them also bend along Z
            _, tip_y, tip_z = max(used, key=lambda p: p[1] ** 2 + p[2] ** 2)
            along = [p[1] * tip_y + p[2] * tip_z for p in used]
            across = [-p[0] for p in used]
            left, low = min(across), min(along)
            width = (max(across) - left) or 1.0
            height = (max(along) - low) or 1.0
            self._fitted_uvs = [tuple(uv for i in tri for uv in (
                (-self.points[i - 1][0] - left) / width,
                (self.points[i - 1][1] * tip_y + self.points[i - 1][2] * tip_z
                 - low) / height)) for tri in self.triangles]
        return self._fitted_uvs or []

    def __repr__(self):
        return f"Tdo({self.name!r}, {len(self.points)} pts, {len(self.triangles)} tris)"


def parse_tdo_file(path):
    """Parse a .tdo file into a list of Tdo objects."""
    with open(path, encoding="latin-1") as f:
        return parse_tdo_text(f.read())


def parse_tdo_text(text):
    """Parse .tdo content from a string (used for embedded TDOs in .pla)."""
    tdos = []
    current = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("Name="):
            current = Tdo(line[len("Name="):].strip(), [], [])
            tdos.append(current)
        elif line.startswith("Point=") and current is not None:
            vals = line[len("Point="):].split()
            current.points.append((float(vals[0]), float(vals[1]), float(vals[2])))
        elif line.startswith("Triangle=") and current is not None:
            vals = line[len("Triangle="):].split()
            current.triangles.append((int(vals[0]), int(vals[1]), int(vals[2])))
    return tdos


def parse_tdo_compact(text):
    """Parse the original PlantStudio inline TDO format.

    'N[name],P[x y z],P[x y z],T[i j k],T[i j k],...' — this is how
    parameters.tab / umakepm.py store the default 3D objects. Returns a
    Tdo (or None if the text is not in this format).
    """
    raw = str(text).strip()
    if not raw or not raw[0].isalpha():
        return None
    tdo = None
    for tok in raw.split(","):
        tok = tok.strip()
        if len(tok) < 2:
            continue
        body = tok[2:-1]
        if tok[0] == "N":
            tdo = Tdo(body, [], [])
        elif tok[0] == "P" and tdo is not None:
            vals = body.split()
            if len(vals) >= 3:
                tdo.points.append((float(vals[0]), float(vals[1]), float(vals[2])))
        elif tok[0] == "T" and tdo is not None:
            vals = body.split()
            if len(vals) >= 3:
                tdo.triangles.append((int(vals[0]), int(vals[1]), int(vals[2])))
    return tdo


class TdoLibrary:
    """Named 3D object library loaded from a .tdo file."""

    def __init__(self, tdos=None):
        self._by_name = {}
        for t in (tdos or []):
            self._by_name[t.name] = t

    def get(self, name):
        return self._by_name.get(name)

    def merge(self, tdos, override=False):
        """Add TDOs to the library; returns the number added.

        Used to make species-embedded 3D objects (inline in .pla files)
        resolvable by name: the wizard shape knobs roundtrip object3D as a
        name string, so a knob may name an embedded-only object such as
        'Petal, daylily'. With override=False (default) existing entries
        win — the .tdo library takes precedence over same-name embedded
        objects, while per-species geometry is preserved separately by
        keeping embedded Tdo objects on the params themselves.
        """
        added = 0
        for t in tdos:
            if not t.name:
                continue
            if not override and t.name in self._by_name:
                continue
            self._by_name[t.name] = t
            added += 1
        return added

    def require(self, name, owner=None):
        """Return the named TDO or raise AssetError naming it.

        owner: where the reference came from (e.g. 'species gilia /
        pLeaf.leafTdoParams.object3D'), included in the error message.
        """
        if name is None:
            raise AssetError(
                f"cannot load 3D object: reference is None"
                + (f" (referenced by {owner})" if owner else ""))
        result = self._by_name.get(name)
        if result is None:
            raise AssetError(
                f"3D object '{name}' not found in the TDO library"
                + (f" (referenced by {owner})" if owner else "")
                + f"; library has {len(self._by_name)} objects")
        return result

    def names(self):
        return list(self._by_name.keys())

    def __len__(self):
        return len(self._by_name)

    @classmethod
    def from_file(cls, path):
        return cls(parse_tdo_file(path))


def apply_object3d_name(container, name, default_name=None):
    """Assign an object3D TDO reference by name, preserving embedded geometry.

    Species .pla files embed their own copies of 3D objects (a Tdo instance
    on the params). The wizard shape knobs roundtrip object3D as a NAME
    string; without this preservation, applying the knobs replaced the
    species' own embedded object with the library's same-name object — or,
    for embedded-only objects ('Petal, daylily'), with a placeholder —
    which is how flowers turned into placeholder blobs after dialing the
    age up and down.

    Keep the embedded Tdo when:
    - its own name matches the incoming knob name, or
    - it has no usable name and the knob holds the library fallback name
      (the roundtrip substituted the fallback for an unnamed embedded TDO).
    """
    if isinstance(container, dict):
        current = container.get("object3D")
    else:
        current = getattr(container, "object3D", None)
    if isinstance(name, str) and isinstance(current, Tdo):
        cur_name = getattr(current, "name", None)
        if (cur_name and cur_name == name) or \
                (not cur_name and name == default_name):
            return
    if isinstance(container, dict):
        container["object3D"] = name
    else:
        setattr(container, "object3D", name)
