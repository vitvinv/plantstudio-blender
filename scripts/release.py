"""Build the PlantStudio-Blender distribution zip and publish it as a GitHub release.

Usage:
    python scripts/release.py            # build zip + create/update GitHub release
    python scripts/release.py --zip-only # only rebuild plantstudio_blender.zip
    python scripts/release.py --dry-run  # print the plan, change nothing

The release version is read from bl_info["version"] in
plantstudio_blender/__init__.py — that is the single source of truth for the
git tag (vX.Y.Z). A missing release is created; an existing one gets the fresh
zip uploaded with --clobber, so re-running the command always updates the
artifact on GitHub.

The README download link points at
    <repo>/releases/latest/download/plantstudio_blender.zip
which GitHub resolves to the newest release's asset automatically, so the
"Click here" link never goes stale after a new release.

Requires: git and the GitHub CLI (gh) on PATH, authenticated.
Stdlib only — no third-party dependencies.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ADDON_DIR = REPO_ROOT / "plantstudio_blender"
INIT_FILE = ADDON_DIR / "__init__.py"
ZIP_PATH = REPO_ROOT / "plantstudio_blender.zip"
REPO = "vitvinv/plantstudio-blender"
RELEASE_URL = (
    f"https://github.com/{REPO}/releases/latest/download/plantstudio_blender.zip"
)

EXCLUDE_DIRS = {"__pycache__", ".pytest_cache", ".hypothesis", "htmlcov"}
EXCLUDE_NAMES = {".DS_Store", "Thumbs.db"}
EXCLUDE_SUFFIXES = (".pyc", ".pyo", ".coverage", ".zip", ".tgz")

VERSION_RE = re.compile(r'"version"\s*:\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)')
TAG_RE = re.compile(r"v(\d+)\.(\d+)\.(\d+)")
# blender_manifest.toml line written into the zip gets the bl_info version
MANIFEST_VERSION_RE = re.compile(r'^version\s*=\s*"[^"]*"', re.MULTILINE)


def read_version() -> str:
    text = INIT_FILE.read_text(encoding="utf-8")
    m = VERSION_RE.search(text)
    if not m:
        sys.exit(
            f'ERROR: could not find bl_info "version": (maj, min, pat) in {INIT_FILE}'
        )
    return ".".join(m.groups())


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if check and res.returncode != 0:
        print(res.stdout, end="")
        print(res.stderr, end="")
        sys.exit(f"ERROR: command failed: {' '.join(cmd)}")
    return res


def git_clean() -> bool:
    res = run(["git", "status", "--porcelain"], check=False)
    return res.returncode == 0 and res.stdout.strip() == ""


def build_zip() -> Path:
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()
    files = sorted(
        p
        for p in ADDON_DIR.rglob("*")
        if p.is_file()
        and not any(part in EXCLUDE_DIRS for part in p.relative_to(ADDON_DIR).parts)
        and p.name not in EXCLUDE_NAMES
        and not p.name.endswith(EXCLUDE_SUFFIXES)
    )
    if not files:
        sys.exit(f"ERROR: no files found under {ADDON_DIR}")
    version = read_version()
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            if f.name == "blender_manifest.toml":
                # keep the manifest version in sync with bl_info (single
                # source of truth) so the zipped manifest never lags
                text = MANIFEST_VERSION_RE.sub(
                    f'version = "{version}"',
                    f.read_text(encoding="utf-8"), count=1)
                zf.writestr(f.relative_to(REPO_ROOT).as_posix(), text)
            else:
                zf.write(f, arcname=f.relative_to(REPO_ROOT).as_posix())
    return ZIP_PATH


def last_tag(version: str) -> str | None:
    """Newest existing vX.Y.Z tag other than the current version, if any."""
    for sort_flag in ("--sort=-version:refname", ""):
        cmd = ["git", "tag"] + ([sort_flag] if sort_flag else [])
        res = run(cmd, check=False)
        if res.returncode != 0:
            continue
        tags = [
            t.strip()
            for t in res.stdout.splitlines()
            if TAG_RE.fullmatch(t.strip()) and t.strip() != f"v{version}"
        ]
        return tags[0] if tags else None
    return None


# Hand-written, user-friendly release notes. End users are not programmers,
# so each release gets plain-language highlights instead of raw commit titles.
# Falls back to the commit log for versions without an entry here.
FRIENDLY_CHANGES = {
    "0.9.0": [
        "Import plants made in the original PlantStudio. Choose Import .pla "
        "Files at the end of the Add Plant menu, or drop the files into the "
        "3D viewport. They stay in the menu, with pictures.",
        "Posing: pick a leaf, a stem or a flower right in the viewport, then "
        "turn it, resize it or hide it. The changes stay while the plant "
        "grows.",
        "Your own leaves, petals and fruits: click the eyedropper next to a "
        "shape and choose any mesh in the scene.",
        "Select several plants and the sliders change all of them.",
        "Breeding: shape and colors have separate sliders. You can keep the "
        "shape of one parent and take the colors of the other.",
        "Save Preset tells you when it is about to replace a preset with the "
        "same name.",
        "The sliders in the plant's sections no longer take keyframes: those "
        "changed whatever plant was selected. Age, Growth and Seed still do.",
        "UV Map, a new button for image textures on leaves, petals and "
        "stems. It is off by default to keep exported files small.",
        "For scripts that run without Blender: core/decimate.py now gives "
        "exactly the same mesh as the Decimate modifier.",
    ],
    "0.8.0": [
        "See plants before you add them. Move the mouse over the names in the "
        "Add Plant menu and their pictures appear next to it. Gallery View "
        "shows a whole group at once. Your own presets and breeds get "
        "pictures too.",
        "71 new plants, 129 in total. PlantStudio users made them and gave "
        "them away: iris, dandelion, fuchsia, mistletoe, ferns, and plenty "
        "of imaginary ones.",
        "Colors match the original PlantStudio (they used to look washed "
        "out). Leaves and petals can have a different color on the back.",
        "A shorter panel. Age, growth and seed stay in view, and the rest is "
        "folded into sections with their own icons.",
        "Apply to Selected turns plants you have already placed into another "
        "species, preset or breed. They keep their place, growth, seed and "
        "animation.",
        "Growth Stages in a Row copies a plant at several ages, from young "
        "to full grown.",
        "All 340 working parameters of the original can be edited, with "
        "search and the original's hints. There are growth curves too, and "
        "you can make stems rounder (the default is still 3 sides, to keep "
        "meshes light).",
        "New buttons: random seed, Smooth Shading and Convert to Mesh. They "
        "work on all selected plants.",
        "Breeding: offspring line up next to their parent, and every click "
        "gives new ones. Mutation % now changes the shape as well.",
        "Fixes: presets and breeds load again, presets remember the plant's "
        "age, bred plants keep their tilt, and your own materials stay when "
        "a plant regrows. Plants also rebuild faster.",
        "If you are updating: Load Preset and Create are now one Add Plant "
        "menu, and new plants appear at the 3D cursor. Colors in your old "
        "files are corrected when you open them. Some plants will look a "
        "little different once they regrow, because paired leaflets and "
        "stipules are now drawn like in the original.",
    ],
    "0.7.0": [
        "Render Growth Animation: plants now grow properly in rendered "
        "animations, and Blender no longer crashes while rendering them.",
        "Shorter, clearer README and panel hints; tooltips now say what a "
        "button does in a sentence.",
    ],
    "0.6.0": [
        "New Plant Breeder: pick two plants as parents and cross them into "
        "offspring. You choose how many offspring a Breed click creates, and "
        "the same parents with the same seed always produce the same "
        "offspring — so your experiments are repeatable.",
        "Fine-tune the cross in the advanced breeder settings: per plant "
        "section (trunk, leaves, flowers...), set how strongly it mutates "
        "and how much it takes after each parent. Breeding setups can be "
        "saved and loaded.",
        "Bred plants carry their full recipe inside them, so they load and "
        "rebuild on their own — no need to keep the parent species around.",
        "Your favorite offspring can be saved and show up in a new Breeds "
        "menu right next to Load Preset.",
        "Saved presets and breeds now live in a folder in your home "
        "directory (~/.plantstudio) instead of inside the addon, so "
        "installing a new version no longer wipes them.",
        "Fixes: the Save Preset button works again (it used to crash every "
        "time) and now sits right on the New Plant row.",
    ],
    "0.5.0": [
        "Plants can now grow with animation: keyframe a plant's age (or growth %), "
        "then scrub or play the timeline and watch it grow. Different species can "
        "grow at the same time and finish together.",
        "New Growth (%) slider that stays in sync with the plant's Age (days).",
        "Bushes and shrubs are back to their correct original size.",
        "Fixes: the growth sliders respond reliably again, rendering no longer "
        "crashes, and new plants are tidily grouped in their own collection.",
    ],
}


# A release that came out right after another one repeats its list: the
# "latest" page is the only one most people open.
ALSO_NEW = {"0.9.0": ("0.8.0", "Also new since 0.7.0")}


def release_notes(version: str) -> str:
    changes = FRIENDLY_CHANGES.get(version)
    if changes is None:
        prev = last_tag(version)
        if prev:
            log = run(["git", "log", "--oneline", f"{prev}..HEAD"]).stdout.strip()
        else:
            log = run(["git", "log", "--oneline", "-20"]).stdout.strip()
        changes = log.splitlines() or [f"Initial release of version {version}."]
    bullets = "\n".join(f"- {c}" for c in changes)
    if version in ALSO_NEW:
        earlier, title = ALSO_NEW[version]
        bullets += f"\n\n## {title}\n\n" + "\n".join(
            f"- {c}" for c in FRIENDLY_CHANGES[earlier])
    return (
        "I hope you enjoy this tool as much as I do. Have fun!\n\n"
        f"## What's New\n\n{bullets}\n\n"
        "**Install:** drag `plantstudio_blender.zip` into the Blender window and "
        "confirm the install prompt, or use Edit → Preferences → Add-ons → Install "
        "from Disk."
    )


def release_exists(version: str) -> bool:
    res = run(["gh", "release", "view", f"v{version}", "--repo", REPO], check=False)
    return res.returncode == 0


def check_readme_link() -> bool:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    return "releases/latest/download/plantstudio_blender.zip" in readme


def publish(version: str, dry_run: bool) -> None:
    if not git_clean():
        sys.exit(
            "ERROR: working tree has uncommitted changes — commit or stash first, "
            "so the release matches pushed code."
        )
    tag = f"v{version}"
    existing = release_exists(version)
    if dry_run:
        print(f"[dry-run] git: clean")
        print(f"[dry-run] release {tag}: "
              + ("exists — zip would be re-uploaded" if existing else "missing — would be created"))
        print(f"[dry-run] asset: plantstudio_blender.zip "
              + (f"({ZIP_PATH.stat().st_size} bytes on disk)" if ZIP_PATH.exists() else "(to be built)"))
        print(f"[dry-run] README download URL: {RELEASE_URL}")
        return
    zip_path = build_zip()
    notes = release_notes(version)
    if existing:
        print(f"Release {tag} exists — uploading fresh zip (--clobber)...")
        run(["gh", "release", "upload", tag, str(zip_path), "--repo", REPO, "--clobber"])
    else:
        print(f"Creating release {tag}...")
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
            f.write(notes)
            notes_file = f.name
        try:
            run(
                ["gh", "release", "create", tag, str(zip_path), "--repo", REPO,
                 "--title", f"PlantStudio-Blender {version}", "--notes-file", notes_file]
            )
        finally:
            os.unlink(notes_file)
    print(f"OK: {RELEASE_URL} now serves the current {tag} zip.")


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--zip-only", action="store_true",
                    help="only rebuild plantstudio_blender.zip, no git/gh interaction")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the plan without building or publishing anything")
    args = ap.parse_args()

    os.chdir(REPO_ROOT)
    version = read_version()
    print(f"bl_info version: {version}")

    if args.zip_only:
        p = build_zip()
        with zipfile.ZipFile(p) as zf:
            n = len(zf.infolist())
        print(f"Built {p} ({p.stat().st_size} bytes, {n} entries)")
        return

    if not check_readme_link():
        print(f"WARNING: README.md does not contain the latest-download link "
              f"({RELEASE_URL}). Update the Download section before publishing.")

    publish(version, dry_run=args.dry_run)


if __name__ == "__main__":
    main()