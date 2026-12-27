"""Turn the panel's icon drawings (art/icons/*.svg) into data/icons/*.png.

Usage: python scripts/make_icons.py path/to/chrome     (needs Pillow)

The PNGs are white on transparent; the add-on scales and tints them to match
Blender's own icons (plantstudio_blender/icons.py). Drawing rules, same as
Blender's: 16 x 16 canvas, 1 unit margin, 1 unit lines, 55% for minor parts.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "plantstudio_blender" / "data" / "icons"
SIZE = 128

if __name__ == "__main__":
    drawings = sorted((ROOT / "art" / "icons").glob("*.svg"))
    OUT.mkdir(exist_ok=True)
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
