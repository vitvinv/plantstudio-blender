# PlantStudio-Blender ⚘

<p align="center">
  <img src="assets/gifs/clover0000-0210_.gif" alt="Clover growth animation" width="32%">
  <img src="assets/gifs/daylily0000-0210_.gif" alt="Daylily growth animation" width="32%">
  <img src="assets/gifs/maiden_grass0000-0210_.gif" alt="Thin shrub growth animation" width="32%">
</p>

A Blender extension that brings [**PlantStudio Botanical Illustration Software**](https://www.kurtz-fernhout.com/summary_plantstudio.html) into Blender. It comes with 129 plants: wildflowers, grasses, vegetables, garden flowers, shrubs, and some that never existed. Grow them, reshape them with sliders, cross them in a breeder, and animate their growth.

<p align="center">
  <img src="assets/plants.png" alt="Eleven of the bundled plants in a row" width="100%">
</p>

> Try the [original](https://www.kurtz-fernhout.com/download_new.html) or a WIP [browser version](https://plantstudio.com/plantstudio-js-alpha1/tests-interactive/Application-test.html) by Paul Fernhout & Cynthia Kurtz.

A fair warning: I'm not a programmer. I made this add-on with the help of a coding agent as a stylized plant-generation engine for my art project, and the agent wrote most of this Readme too. For now, my plan is to recreate PlantStudio as faithfully as possible in a modern environment, with a few quality-of-life improvements.

---

## Install

1. Download [plantstudio_blender.zip](https://github.com/vitvinv/plantstudio-blender/releases/latest/download/plantstudio_blender.zip) from [Releases](https://github.com/vitvinv/plantstudio-blender/releases).
2. Drag the zip into the Blender window and click **Install**. (Or: Edit → Preferences → Add-ons → Install from Disk.)
3. Make sure "PlantStudio-Blender" is enabled, then press **N** in the 3D viewport and open the *PlantStudio-Blender* tab.

Needs Blender 4.2 or newer. Version 0.9.0 was tested on 4.2 LTS, 4.5 LTS and 5.3. No external Python packages.

## Quick start

1. **Add Plant** → open a group and move the mouse over the names to see the plants. Click to add it at the 3D cursor.
2. Select the plant in the viewport or Outliner. The panel now edits it.
3. Drag **Age (days)** or **Growth (%)** to watch it grow. Change the seed for a different shape.
4. Open a wizard section and tweak its sliders. The mesh rebuilds as you drag.
5. **Save Preset** keeps your changes for next time.

<p align="center">
  <img src="assets/gallery.png" alt="Gallery View with the garden flowers" width="80%">
</p>

## The panel

<p align="center">
  <img src="assets/panel.png" alt="A daylily and the PlantStudio-Blender panel in the 3D viewport" width="80%">
</p>

| Part | What it does |
|---|---|
| **Add Plant** | Adds a library species, one of your presets or breeds, or a plain default plant at the 3D cursor. Move the mouse over the names to see their pictures. **Gallery View** shows a whole group at once: click a plant to add it. **Import .pla Files** adds plants made in the original PlantStudio (see below). |
| **Selected plant** | Age, Growth (% of full) and Seed; the dice gives every selected plant a new random seed. With several plants selected, the sliders change all of them (except Seed). |
| **Apply to Selected** | The same menu, but it turns the selected plants into the one you click. They keep their place, growth, seed and animation (a plant with posed parts brings its own seed). |
| **Save Preset** | Saves the plant with its settings and age. It shows up in **Add Plant** with its own picture. If the name is taken, the dialog tells you that the old preset will be replaced. |
| **Growth Stages in a Row** | Copies the active plant at several ages, from young to full grown, and lines the copies up next to it. Set the number of stages in the box that opens at the bottom left. |
| **Smooth Shading** | Smooth or flat shading; it stays when the plant regrows. |
| **UV Map** | For image textures (see [Materials](#materials)). Off by default, because it makes exported files about 30% bigger. |
| **Stem sides** | 3 to 20 sides per stem. The default 3 keeps the mesh light; more sides look rounder. |
| **Convert to Mesh** | Makes the selected plants ordinary meshes for hand editing. They stop growing. |
| **Posing** | Turn, resize or hide single leaves, stems and flowers (see [Posing](#posing)). |
| **Wizard sections** | Meristems, Internodes, Leaves, Compound leaves, Inflorescence placement and drawing, Flowers, Fruits. The last three appear only once the plant can flower. |
| **Growth curves** | When the plant, its leaves and its fruit grow fast or slow. Each curve goes through two points that you set by age and size. |
| **All parameters** | All 340 working parameters of the original, by section or by search. Hover one to read the original's hint. |
| **Breeder** | Cross two plants into offspring (see below). |
| **Export** | Writes one JSON config per plant (`plant_id`, `species`, `seed`, `planted_date`, plus `params` if you edited or bred it) to the *Config export dir*, for headless or CI regeneration. |

Plants are ordinary Blender objects in the `PlantStudio Plants` collection. Delete them with **X**.

<p align="center">
  <img src="assets/seeds.png" alt="Seven wild pinks of different shapes" width="100%">
  <br><sub>The same wild pink with seven different seeds</sub>
</p>

<p align="center">
  <img src="assets/stages.png" alt="A phlox at eight ages, from seedling to full bloom" width="100%">
  <br><sub>Growth Stages in a Row: a phlox at eight ages</sub>
</p>

### Posing

Click **Pick a Part** in the *Posing* section, or the leaf in the toolbar, and move the mouse over the selected plant: the part under it lights up. Click a part and change it with the sliders. A stem takes everything that grows on it along, so bending the lowest one bends the whole plant.

- **H** hides the picked part. Hidden parts show as gray ghosts while you pick: click one and press **H** to bring it back.
- **Esc** ends picking.
- The changes stay when the plant grows, and they are saved in the `.blend` file, presets, breeds and exported configs. Plants from `.pla` files keep the poses their authors gave them.
- Another seed grows other parts, so the changes wait until you go back to the seed you made them on.
- The library's fuchsia was posed by its author, so every fuchsia you add is the same plant. Change its seed to get a different one, without the poses.

### Importing .pla files

Choose **Add Plant → Import .pla Files**, or drop the files into the 3D viewport. Every file becomes a group of its own in **Add Plant**, with a picture for each plant, and stays there for your next projects. Importing a file again replaces its plants. Plants from another file with the same name and presets you saved yourself are never touched.

### Your own leaf or petal

Leaves, petals, fruits and other parts take their shape from a list of 3D objects. To use a mesh of your own, click the eyedropper next to the shape and choose any mesh in the scene.

Model the part as seen from the top: the tip points up (+Y), the front faces you (+Z), and the origin is where the part joins the plant. Its real size doesn't matter, since the size sliders set it. Keep it light, because a plant repeats it many times; the limit is 2,000 triangles.

The shape is stored in the plant, so it goes into presets and offspring, and you can delete the mesh you modeled.

### Breeder

<p align="center">
  <img src="assets/breeding.png" alt="A red tulip, an iris and their five offspring" width="100%">
  <br><sub>A red tulip (left), an iris (right) and five of their offspring</sub>
</p>

This works like the original's Breeding Room. The active plant is parent A. Select a second plant to make it parent B; with no parent B, offspring are mutations of A.

Set **Offspring** and **Breeding seed**, then press **Breed**. Offspring appear as `<parent>_breed_N` at the parent's age, in a row next to it (turn off **In a row** to get them at the 3D cursor). The seed goes up by one after each click, so clicking again gives new offspring. The same parents, seed, and count always give the same offspring.

**Shape and growth** and **Colors** have their own sliders. **Mutation %** scales how much offspring differ from their parents, and **Like parent A %** sets whose traits they take. For example, you can keep the shape of one parent and take the colors of the other. **Advanced** sets mutation and parent weight per section, and saves or loads the strategy.

Bred plants carry their full parameters, so they survive `.blend` save/reopen and can be edited in the wizard. **Save Preset** on a bred plant adds it to **Add Plant → Breeds**.

### Animating growth

Age is the plant's own property. Hover **Age (days)** or **Growth (%)** and press **I** to keyframe it, then scrub or play the timeline. Each plant animates on its own. To make different species finish growing together, key **Growth (%)** instead of days.

**Rendering:** use **Render Growth Animation** (it appears once a plant is animated), not Ctrl+F12. Blender's render thread can't safely regrow meshes, so Ctrl+F12 leaves plants frozen.

- Frames go to `<Output path><start>-<end>_PNG/`, then `ffmpeg` (must be on `PATH`) encodes `<Output path><start>-<end>.mp4`. Without ffmpeg you keep the PNGs.
- **Esc** cancels and offers to delete the frames rendered so far.
- Command-line renders (`blender -b -a`) also leave plants frozen, so render from the panel.

### Materials

Each plant part (leaf, petiole, petals...) has its own material slot. Edit the material or assign your own: it stays when the plant regrows.

Leaves, petals and other flat parts can have a different color on the back. In the material these are two shaders: *Principled BSDF* is the front and *PlantStudio Back* is the back. glTF has no two-sided colors, so exported files get the front color only.

For image textures, turn on **UV Map** and connect a picture to *Base Color*. A leaf or petal fills the whole picture, with its tip at the top; on stems the picture repeats. Your own meshes keep the UV map you gave them.

Plants made before 0.8 looked paler than the original. Their colors are corrected when you open the file; materials you restyled are left alone.

## Where your files go

Presets and breeds live outside the add-on, so updating never wipes them.

| What | Where |
|---|---|
| Presets and imported plants | `~/.plantstudio/presets/<category>/<name>.json`, with the picture next to it |
| Breeds and strategies | `~/.plantstudio/breeds/` |
| Exported configs | *Config export dir* in the panel, else `$PLANTSTUDIO_PLANTS_DIR`, else `~/.plantstudio/exports` |

---

## For developers

The simulation core (`plantstudio_blender/core/`) has no Blender dependency. It runs on Python 3.11+ for batch generation, tests, or server-side use.

`simplify_mesh(vertices, faces, face_colors, ratio)` in `core/decimate.py` is Blender's Decimate modifier (Collapse) for such scripts. It gives the same vertices and faces as the modifier, and needs only numpy.

Run the tests with:

```bash
python -m pytest plantstudio_blender/tests/ -q
```

The tests run without Blender. To check the add-on inside Blender itself (your saved presets are not touched):

```bash
blender -b --factory-startup --python-exit-code 1 --python scripts/blender_smoke.py
python scripts/make_previews.py   # redraw the species pictures (after adding species)
python scripts/make_icons.py path/to/chrome   # after editing art/icons/*.svg
```

<details>
<summary>Project layout</summary>

```
plantstudio_blender/
├── core/               # Headless simulation and drawing (no bpy)
│   ├── plant.py        # whole-plant growth, biomass allocation
│   ├── meristem.py     # branching, phytomer/inflorescence creation
│   ├── internode.py, leaf.py, inflorescence.py
│   ├── turtle.py       # 3D turtle graphics -> mesh buffer
│   ├── draw.py         # high-level drawing dispatch
│   ├── params.py, pla_parser.py, tdo_parser.py, normalize.py
│   ├── factory.py      # create_plant() / grow_species()
│   ├── breeding.py     # breeder: inherit() + strategy
│   ├── posing.py       # changes of single parts
│   ├── decimate.py     # the Decimate modifier without Blender (numpy)
│   ├── param_sections.* # the original's parameter list with hints
│   ├── thumbnail.py    # plant pictures for the menus (numpy)
│   ├── rng.py          # deterministic LFSR matching the original
│   └── ...             # math, growth %, species library, defaults
├── ui_panel.py         # N-panel
├── operators.py        # create, load, save, breed, render, export
├── picker.py           # Add Plant menus, plant pictures
├── poser.py            # posing: pick a part, change it with sliders
├── importer.py         # import of .pla files
├── shapes.py           # your own meshes as plant parts
├── icons.py            # the add-on's own icons
├── wizard.py           # sliders <-> parameters, live rebuild timer
├── param_panel.py      # all parameters, growth curves
├── scene_bridge.py     # mesh build, materials, collections
├── animator.py         # age/growth sync, frame-change handler
├── data/               # bundled .pla species, 3D object library (.tdo), pictures, icons
│   └── community/      # user-made species from the PlantStudio Plant Exchange
└── tests/
art/icons/              # icon drawings, SVG (not shipped)
tools/                  # validation and comparison scripts (not shipped)
scripts/                # maintainer scripts (not shipped)
```

</details>

<details>
<summary>How plants grow</summary>

PlantStudio uses a meristem-driven biomass model:

1. Apical and axillary meristems accumulate biomass each day.
2. When a meristem crosses a threshold, it creates a phytomer: an internode, a leaf, and axillary buds.
3. Branching is probabilistic, controlled by `branchingIndex`, `branchingDistance`, `branchingAngle`, and the sympodial/monopodial setting.
4. Biomass allocation follows an S-curve toward `ageAtMaturity`. After flowering starts, a fraction goes to reproductive structures.
5. Inflorescences form on reproductive meristems. Flowers grow, open, and may set fruit.
6. One seeded random generator drives every stochastic decision, so the same seed gives an identical plant.

The parameter registry maps field IDs (e.g. `kGeneralAgeAtMaturity`) to access strings (e.g. `pGeneral.ageAtMaturity`). `.pla` files reference parameters by field ID, so new parameters don't break old files.

</details>

<details>
<summary>File formats</summary>

| Format | Purpose |
|---|---|
| `.pla` | Plant species definition. Latin-1 text: `[Species Name] start PlantStudio plant <v2.0>`, then `Param Name [kFieldID] =value`. Can embed custom 3D parts. |
| `.tdo` | 3D object library. `Name=…`, `Point=x y z`, `Triangle=i j k` (1-based). |
| preset `.json` | `{name, category, base_species, day, knobs}`, plus `params` with what you changed under *All parameters*. Imported plants have no `knobs`: their `params` hold the full parameter set. |
| breed `.json` | `{name, parents, strategy, params, day}`: the offspring's full parameter set. |
| config `.json` | `{plant_id, species, seed, planted_date}` (ISO date). Edited and bred plants also have `params`, the full parameter set, because species + seed no longer describe them. |

</details>

---

## Plans

- [x] Make sure every plant matches the original library
- [x] Add a plant breeder
- [x] Add some human touch to this page
- [x] Polish the UI
- [x] Import external `.pla` files
- [x] Optimize materials
- [x] UVs for leaf and petal textures
- [x] Pose single leaves, stems and flowers
- [x] Add the decimation algorithm for headless mode

## Compared with the original

| Original feature | Status |
|---|---|
| Plant breeder (Breeding Room) | Present |
| Wizard | Present (8 sections) |
| Parameter panel | Present (*All parameters*, with the original's hints) |
| Species libraries | Present: the original library plus 71 user-made plants from the Plant Exchange |
| Time series / animation | Present (*Growth Stages in a Row*; keyframe age or growth %) |
| Posing single parts | Present |
| External `.pla` import | Present |
| 3D object (TDO) editor | Replaced by Blender: any mesh can become a leaf, petal or fruit |
| Hints and help | Hints are tooltips; the help file is not included. |
| Plant statistics | Missing (low priority) |
| Multi-plant arrangement | Mostly covered by Blender's own tools |
| DXF/POV/BMP export, image hoses | Superseded by Blender |

## License

GPL-3.0, see `LICENSE`. The [original PlantStudio source](https://github.com/pdfernhout/PlantStudio) (Delphi) is © Cynthia F. Kurtz and Paul D. Fernhout, released under GPL-3.0 or later. The Python port and Blender addon are derivative works.

The species in `data/community/` come from the [PlantStudio Plant Exchange](https://www.kurtz-fernhout.com/PlantStudio/exchange.htm), where their authors placed them in the public domain.
