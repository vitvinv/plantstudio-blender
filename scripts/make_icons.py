"""Turn the panel's icon drawings (art/icons/*.svg) into data/icons/*.png,
and make the toolbar icon of the Pose Parts tool, data/icons/pose_tool.dat.

Usage: python scripts/make_icons.py path/to/chrome     (needs Pillow)

The PNGs are white on transparent; the add-on scales and tints them to match
Blender's own icons (plantstudio_blender/icons.py). Drawing rules, same as
Blender's: 16 x 16 canvas, 1 unit margin, 1 unit lines, 55% for minor parts.
"""

import math
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "plantstudio_blender" / "data" / "icons"
SIZE = 128


def make_tool_icon(path):
    """art/icons/pose.svg, filled, in Blender's toolbar format: triangles on a
    256 x 256 canvas, y up, one color per corner."""
    def curve(a, b, c, d):
        for i in range(13):
            t = i / 12
            yield tuple((1 - t) ** 3 * p + 3 * (1 - t) ** 2 * t * q
                        + 3 * (1 - t) * t * t * r + t ** 3 * s
                        for p, q, r, s in zip(a, b, c, d))

    def fan(points):
        return [(points[0], b, c) for b, c in zip(points[1:], points[2:])]

    def line(points, half):
        found = []
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            size = math.hypot(bx - ax, by - ay) / half
            x, y = (ay - by) / size, (bx - ax) / size
            found += fan([(ax - x, ay - y), (ax + x, ay + y),
                          (bx + x, by + y), (bx - x, by - y)])
        return found

    leaf = [*curve((3.6, 12.4), (2.8, 7.8), (5.2, 4.9), (10.6, 4.5)),
            *curve((10.6, 4.5), (11, 10), (8.2, 12.9), (3.6, 12.4))]
    turn = [*curve((6.5, 1.6), (11, 1.4), (14.4, 4.8), (14, 8.2))]
    white, green = b"\xe5\xe5\xe5\xff", b"\x75\xff\xaf\xff"
    parts = [(t, white) for t in
             fan(leaf) + line([(1.5, 14.5), (3.9, 12.1)], 0.5)] + [
        (t, green) for t in
        line(turn, 0.5) + [((11.8, 7.7), (15.8, 8), (13.6, 11))]]
    path.write_bytes(
        b"VCO\x00" + struct.pack("BBBB", 255, 255, 0, 0)
        + b"".join(struct.pack("BB", round(x * 255 / 16),
                               round(255 - y * 255 / 16))
                   for triangle, _ in parts for x, y in triangle)
        + b"".join(color * 3 for _, color in parts))


if __name__ == "__main__":
    drawings = sorted((ROOT / "art" / "icons").glob("*.svg"))
    OUT.mkdir(exist_ok=True)
    make_tool_icon(OUT / "pose_tool.dat")
    with tempfile.TemporaryDirectory() as folder:
        page, shot = Path(folder, "icons.html"), Path(folder, "icons.png")
        page.write_text(
            f"<style>body{{margin:0;color:#fff}}svg{{display:block;"
            f"width:{SIZE}px;height:{SIZE}px}}</style>"
            + "".join(d.read_text(encoding="utf-8") for d in drawings),
            encoding="utf-8")
        subprocess.run([
            sys.argv[1], "--headless", "--disable-gpu", "--hide-scrollbars",
            f"--user-data-dir={folder}/profile",
            "--force-device-scale-factor=1",
            "--default-background-color=00000000", f"--screenshot={shot}",
            f"--window-size={SIZE},{SIZE * len(drawings)}", page.as_uri()],
            check=True, capture_output=True, timeout=60)
        with Image.open(shot) as sheet:
            for i, drawing in enumerate(drawings):
                box = (0, i * SIZE, SIZE, (i + 1) * SIZE)
                alpha = sheet.convert("RGBA").crop(box).getchannel("A")
                icon = Image.new("LA", alpha.size, 255)
                icon.putalpha(alpha)
                icon.save(OUT / f"{drawing.stem}.png", optimize=True)
    print(f"{len(drawings)} icons in {OUT}")
