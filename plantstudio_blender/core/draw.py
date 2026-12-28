"""Part drawing — ports the PlantStudio part draw() methods to the MeshTurtle.

Each part draws itself into the turtle's mesh buffer:
- internode: stem pipe (tapered, curved segments)
- leaf: petiole pipe + leaf TDO (or compound leaflets)
- meristem/inflorescence/flower: TDO objects (buds, petals)
"""

from . import math3d as umath
from .meristem import (kDirectionRight, kArrangementOpposite, kActivityDraw,
                       kGenderFemale, kGenderMale)
from .traverser import PdTraverser
# single shared helper (inflorescence imports draw only lazily inside
# methods, so this top-level import cannot cycle)
from .inflorescence import _gp

from .posing import PLAIN, looks_of

kDontTaper = 0

# Plant part export indices — exact port of U3dexport.pas kExportPart*.
# Every triangle/pipe emitted for a part is tagged with one of these ids so
# headless censuses and 3D exports can be compared per part type against the
# original PlantStudio (which layers exports by the same taxonomy).
kExportPartMeristem = 0
kExportPartInternode = 1
kExportPartSeedlingLeaf = 2
kExportPartLeaf = 3
kExportPartFirstPetiole = 4
kExportPartPetiole = 5
kExportPartLeafStipule = 6
kExportPartInflorescenceStalkFemale = 7
kExportPartInflorescenceInternodeFemale = 8
kExportPartInflorescenceBractFemale = 9
kExportPartInflorescenceStalkMale = 10
kExportPartInflorescenceInternodeMale = 11
kExportPartInflorescenceBractMale = 12
kExportPartPedicelFemale = 13
kExportPartFlowerBudFemale = 14
kExportPartStyleFemale = 15
kExportPartStigmaFemale = 16
kExportPartFilamentFemale = 17
kExportPartAntherFemale = 18
kExportPartFirstPetalsFemale = 19
kExportPartSecondPetalsFemale = 20
kExportPartThirdPetalsFemale = 21
kExportPartFourthPetalsFemale = 22
kExportPartFifthPetalsFemale = 23
kExportPartSepalsFemale = 24
kExportPartPedicelMale = 25
kExportPartFlowerBudMale = 26
kExportPartFilamentMale = 27
kExportPartAntherMale = 28
kExportPartFirstPetalsMale = 29
kExportPartSepalsMale = 30
kExportPartUnripeFruit = 31
kExportPartRipeFruit = 32
kExportPartRootTop = 33
kExportPartLast = 33

PART_NAMES = {
    kExportPartMeristem: "meristem",
    kExportPartInternode: "internode",
    kExportPartSeedlingLeaf: "seedling leaf",
    kExportPartLeaf: "leaf",
    kExportPartFirstPetiole: "seedling petiole",
    kExportPartPetiole: "petiole",
    kExportPartLeafStipule: "leaf stipule",
    kExportPartInflorescenceStalkFemale: "inflorescence stalk female",
    kExportPartInflorescenceInternodeFemale: "inflorescence internode female",
    kExportPartInflorescenceBractFemale: "inflorescence bract female",
    kExportPartInflorescenceStalkMale: "inflorescence stalk male",
    kExportPartInflorescenceInternodeMale: "inflorescence internode male",
    kExportPartInflorescenceBractMale: "inflorescence bract male",
    kExportPartPedicelFemale: "pedicel female",
    kExportPartFlowerBudFemale: "flower bud female",
    kExportPartStyleFemale: "style female",
    kExportPartStigmaFemale: "stigma female",
    kExportPartFilamentFemale: "filament female",
    kExportPartAntherFemale: "anther female",
    kExportPartFirstPetalsFemale: "petals row 1 female",
    kExportPartSecondPetalsFemale: "petals row 2 female",
    kExportPartThirdPetalsFemale: "petals row 3 female",
    kExportPartFourthPetalsFemale: "petals row 4 female",
    kExportPartFifthPetalsFemale: "petals row 5 female",
    kExportPartSepalsFemale: "sepals female",
    kExportPartPedicelMale: "pedicel male",
    kExportPartFlowerBudMale: "flower bud male",
    kExportPartFilamentMale: "filament male",
    kExportPartAntherMale: "anther male",
    kExportPartFirstPetalsMale: "petals row 1 male",
    kExportPartSepalsMale: "sepals male",
    kExportPartUnripeFruit: "unripe fruit",
    kExportPartRipeFruit: "ripe fruit",
    kExportPartRootTop: "root top",
}

# original short names (U3dexport.getInfoForDXFPartType) — match the group
# suffixes PlantStudio writes into part-tagged OBJ exports
PART_SHORT_NAMES = {
    kExportPartMeristem: "Mrstm",
    kExportPartInternode: "Intrnd",
    kExportPartSeedlingLeaf: "1stLeaf",
    kExportPartLeaf: "Leaf",
    kExportPartFirstPetiole: "1stPetiole",
    kExportPartPetiole: "Petiole",
    kExportPartLeafStipule: "Stipule",
    kExportPartInflorescenceStalkFemale: "1Pdncle",
    kExportPartInflorescenceInternodeFemale: "1InfInt",
    kExportPartInflorescenceBractFemale: "1Bract",
    kExportPartInflorescenceStalkMale: "2Pdncle",
    kExportPartInflorescenceInternodeMale: "2InfInt",
    kExportPartInflorescenceBractMale: "2Bract",
    kExportPartPedicelFemale: "1Pdcel",
    kExportPartFlowerBudFemale: "1Bud",
    kExportPartStyleFemale: "Style",
    kExportPartStigmaFemale: "Stigma",
    kExportPartFilamentFemale: "1Flmnt",
    kExportPartAntherFemale: "1Anther",
    kExportPartFirstPetalsFemale: "1Petal1",
    kExportPartSecondPetalsFemale: "1Petal2",
    kExportPartThirdPetalsFemale: "1Petal3",
    kExportPartFourthPetalsFemale: "1Petal4",
    kExportPartFifthPetalsFemale: "1Petal5",
    kExportPartSepalsFemale: "1Sepal",
    kExportPartPedicelMale: "2Pdcel",
    kExportPartFlowerBudMale: "2Bud",
    kExportPartFilamentMale: "2Flmnt",
    kExportPartAntherMale: "2Anther",
    kExportPartFirstPetalsMale: "2Petal1",
    kExportPartSepalsMale: "2Sepal",
    kExportPartUnripeFruit: "FruitU",
    kExportPartRipeFruit: "FruitR",
    kExportPartRootTop: "Root",
}

# female (base) -> male export part, for gendered inflorescence/flower parts
_MALE_PART_FOR_FEMALE = {
    kExportPartInflorescenceStalkFemale: kExportPartInflorescenceStalkMale,
    kExportPartInflorescenceInternodeFemale: kExportPartInflorescenceInternodeMale,
    kExportPartInflorescenceBractFemale: kExportPartInflorescenceBractMale,
    kExportPartPedicelFemale: kExportPartPedicelMale,
    kExportPartFlowerBudFemale: kExportPartFlowerBudMale,
    kExportPartFilamentFemale: kExportPartFilamentMale,
    kExportPartAntherFemale: kExportPartAntherMale,
    kExportPartFirstPetalsFemale: kExportPartFirstPetalsMale,
    kExportPartSepalsFemale: kExportPartSepalsMale,
}

# flower TDO row key -> base (female) export part
ROW_KEY_TO_BASE_PART = {
    "kBud": kExportPartFlowerBudFemale,
    "kPistils": kExportPartStigmaFemale,
    "kStamens": kExportPartAntherFemale,
    "kFirstPetals": kExportPartFirstPetalsFemale,
    "kSecondPetals": kExportPartSecondPetalsFemale,
    "kThirdPetals": kExportPartThirdPetalsFemale,
    "kFourthPetals": kExportPartFourthPetalsFemale,
    "kFifthPetals": kExportPartFifthPetalsFemale,
    "kSepals": kExportPartSepalsFemale,
}


def real_dxf_index(part, index):
    """Port of PdPlantPart.realDxfIndexForBaseDXFPart (Upart.pas).

    Draw calls pass the female/base part index; the part's own state resolves
    it: leaves use the seedling-leaf/first-petiole variants, and male flowers
    or inflorescences use the male part variants.
    """
    if index == kExportPartLeaf and getattr(part, "isSeedlingLeaf", False):
        return kExportPartSeedlingLeaf
    if index == kExportPartPetiole and getattr(part, "isSeedlingLeaf", False):
        return kExportPartFirstPetiole
    if getattr(part, "gender", kGenderFemale) == kGenderMale:
        return _MALE_PART_FOR_FEMALE.get(index, index)
    return index


def require_color(color, owner):
    """Return the faceColor or raise AssetError naming the missing asset."""
    from .tdo_parser import AssetError
    if color is None:
        raise AssetError(
            f"missing faceColor for {owner} — the .pla file does not "
            f"define a face color for this 3D object")
    return color


def resolve_tdo(plant, tdo, owner=None):
    """Resolve a TDO reference (Tdo object or name string) via the library.

    Raises AssetError for missing/broken references — no silent fallback
    to a primitive placeholder. owner names where the reference came from.
    """
    from .tdo_parser import AssetError
    if tdo is None:
        raise AssetError(
            f"cannot load 3D object: reference is None"
            + (f" (referenced by {owner})" if owner else ""))
    if isinstance(tdo, str):
        lib = getattr(plant, "tdoLibrary", None)
        if lib is None:
            raise AssetError(
                f"cannot load 3D object '{tdo}': plant has no TDO library attached"
                + (f" (referenced by {owner})" if owner else ""))
        return lib.require(tdo, owner=owner)
    return tdo


def _look(part):
    """How posing changes a part."""
    return part.plant.looks.get(part.partID, PLAIN)


def _turn(part):
    """Turn what comes next by the part's pose. Parts that begin with a stem
    turn in _draw_stem_segment instead."""
    look, turtle = _look(part), part.plant.turtle
    turtle.rotateX(look.x * 256 / 360)
    turtle.rotateY(look.y * 256 / 360)
    turtle.rotateZ(look.z * 256 / 360)


def _draw_tdo(part, tdo, scale, color, **tags):
    """Draw a 3D object that belongs to a part."""
    turtle = part.plant.turtle
    turtle.mesh_buffer.start_part(part.partID)
    turtle.drawTriangleSet(tdo, scale * _look(part).scale / 100, color, **tags)


def draw_plant(plant, turtle, show_hidden=False):
    """Draw the whole plant into the turtle's mesh buffer."""
    plant.turtle = turtle
    plant.looks = looks_of(plant)
    if show_hidden:
        plant.looks = {number: look._replace(hide=False)
                       for number, look in plant.looks.items()}
    if plant.firstPhytomer is not None:
        turtle.push()
        # Saved posing rotation from the .pla (kStateRotationX/Y/Z, degrees),
        # as applied by the original's PdPlant.draw (uplant.py:544-549):
        # rotateZ(64), then rotateX/Y/Z(pose * 256/360), before traversing.
        # WILDFLOWERS ROUND 5 STATUS (violet triage, unresolved):
        # violet's saved xRotation is -50.5 deg and the reference OBJ is drawn
        # tilted by it (ref height 75.9 mm vs our un-posed 61.1 mm). Applying
        # the literal original transform to our buffer does NOT reproduce the
        # reference (see data/scratch/violet_pose_sweep.py variants), so the
        # exact frame relationship between the original's screen-draw basis
        # and this buffer is still unknown. To avoid regressing the 5 already-
        # validated folders, the pose is applied as the conservative yaw
        # (original algebra: pose rotations act on the un-rotated frame):
        # - pose 0 (all Round 1/2/4 anchor-folder plants): exactly identity
        # - pose != 0 (violet, and every saved-posed plant): drawn un-posed,
        #   i.e. height/depth row residuals for saved-posed plants are a
        #   DOCUMENTED ACCEPTED RESIDUAL until the frame map is solved.
        pGeneral = plant.pGeneral
        turtle.rotateX(getattr(pGeneral, "xRotation", 0.0) * 256.0 / 360.0)
        turtle.rotateY(getattr(pGeneral, "yRotation", 0.0) * 256.0 / 360.0)
        turtle.rotateZ(getattr(pGeneral, "zRotation", 0.0) * 256.0 / 360.0)
        traverser = PdTraverser(plant)
        traverser.traverseWholePlant(kActivityDraw)
        turtle.pop()
    plant.turtle = None


# ── internode drawing ──

def draw_internode(part):
    turtle = part.plant.turtle
    if turtle is None or _look(part).hide:
        return
    if part.isFirstPhytomer and \
            getattr(part.plant.params.pRoot, "showsAboveGround", False):
        _draw_root_top(part)
    zAngle = part.internodeAngle
    if part.phytomerAttachedTo is not None:
        if part.phytomerAttachedTo.leftBranchPlantPart is part:
            zAngle = zAngle + part.plant.pMeristem.branchingAngle
        elif part.phytomerAttachedTo.rightBranchPlantPart is part:
            zAngle = zAngle + part.plant.pMeristem.branchingAngle
            turtle.rotateX(128)
    length = max(0.0, part.propFullLength() *
                       part.plant.pInternode.lengthAtOptimalFinalBiomassAndExpansion_mm)
    width = max(0.0, part.propFullWidth() *
                      part.plant.pInternode.widthAtOptimalFinalBiomassAndExpansion_mm)
    # NOTE: no fallback for 0-length params — the original draws zero-length
    # internodes for such species (e.g. daylily: a leaf fan with no visible
    # vegetative stem). Verified against the PlantStudio OBJ reference.
    color = require_color(part.internodeColor,
                          f"species '{part.plant.name}' internode faceColor")
    _draw_stem_segment(part, length, width, zAngle, 0, color, kDontTaper,
                       kExportPartInternode, turned=True)


def _back_color(tdo_params):
    """Color of a 3D object's back side, None when it has none of its own."""
    return getattr(tdo_params, "backfaceColor", None)


def _draw_root_top(part):
    """Port of PdInternode.drawRootTop (uintern.pas): the top of the root
    drawn above ground on the first phytomer, 5 TDO sections in a circle."""
    plant = part.plant
    turtle = plant.turtle
    pRoot = plant.params.pRoot
    tdo_container = getattr(pRoot, "tdoParams", None)
    if tdo_container is None:
        return
    tdo = getattr(tdo_container, "object3D", None)
    if tdo is None:
        return
    scale_at_full = getattr(tdo_container, "scaleAtFullSize", 0.0) or 0.0
    scale = umath.safedivExcept(plant.age, plant.pGeneral.ageAtMaturity, 0) \
        * scale_at_full / 100.0
    if scale <= 0:
        return
    color = require_color(tdo_container.faceColor,
                          f"species '{plant.name}' pRoot.tdoParams.faceColor")
    r_tdo = resolve_tdo(plant, tdo,
                        owner=f"species '{plant.name}' pRoot.tdoParams.object3D")
    numParts = 5
    for _ in range(numParts):
        turtle.rotateX(256 / numParts)
        turtle.push()
        turtle.rotateZ(64)
        turtle.rotateY(-64)
        turtle.rotateX(_angle_with_sway(part, getattr(tdo_container, "xRotationBeforeDraw", 0.0)))
        turtle.rotateY(_angle_with_sway(part, getattr(tdo_container, "yRotationBeforeDraw", 0.0)))
        turtle.rotateZ(_angle_with_sway(part, getattr(tdo_container, "zRotationBeforeDraw", 0.0)))
        _draw_tdo(part, r_tdo, scale, color, part_id=kExportPartRootTop,
                  back_color=_back_color(tdo_container))
        turtle.pop()


def _draw_stem_segment(part, length, width, angleZ, angleY, color, taperIndex, dxfIndex,
                       turned=False):
    """Draw a curved stem segment as pipe side faces only. turned: the part's
    pose turns it (the first stem of a part; the others follow it).

    The original never draws pipe end caps — neither the screen path
    (KfTurtle.drawInMillimeters -> drawLineFromTo) nor the export path
    (write3DExportLine -> drawFileExportPipeFaces writes side quads only) —
    so cap-free pipes are the faithful geometry.

    Zero-length segments are DRAWN, not skipped: the original's only length
    gate is `ifExporting_excludeStem` (upart.py:256), which applies to POV
    export exclusively. In the OBJ path a length-0 stem still emits
    lineDivisions pipes whose entry/exit rings differ by the per-division
    rotation — real geometry with small area (Wildflowers round 5: thistle
    pedicels 1800 faces/41.5 mm2, violet peduncles 168 faces/0.9 mm2)."""
    turtle = part.plant.turtle
    if turtle is None:
        return
    pGeneral = part.plant.pGeneral
    lineDivisions = max(1, int(getattr(pGeneral, "lineDivisions", 3)))
    look = _look(part)
    length *= look.length / 100
    width *= look.width / 100
    realAngleZ = angleZ
    realAngleY = angleY
    if turned:
        turtle.rotateX(look.x * 256 / 360)
        realAngleY += look.y * 256 / 360
        realAngleZ += look.z * 256 / 360
    turtle.mesh_buffer.start_part(part.partID)
    if lineDivisions > 1:
        turnPortionZ = realAngleZ / lineDivisions
        turnPortionY = realAngleY / lineDivisions
        drawPortion = length / lineDivisions
    else:
        turnPortionZ = realAngleZ
        turnPortionY = realAngleY
        drawPortion = length
    startWidth = width
    if taperIndex > 0:
        endWidth = startWidth * taperIndex / 100.0
    else:
        endWidth = width

    # Reuse each division's exit ring as the next division's entry ring. This
    # keeps curved stems welded instead of creating duplicate internal shells.
    # The FIRST division's entry ring is its exit ring: the original builds
    # startPoints for segmentNumber <= 0 from the current pose AFTER
    # drawStemSegment's per-division rotateY/rotateZ (upart.py:313-316, 336),
    # so a zero-length first division emits zero-area faces (welded away here)
    # and never a twisted pre/post-rotation band (Wildflowers round 5: thistle
    # pedicel area 1.5x until this basis convention was corrected).
    prev_basis = None
    stroke_id = turtle.next_stroke_id()
    for i in range(lineDivisions):
        isLast = (i >= lineDivisions - 1)
        if not isLast:
            segmentTurnZ = turnPortionZ
            segmentTurnY = turnPortionY
            segmentLength = drawPortion
        else:
            segmentTurnZ = realAngleZ - (turnPortionZ * (lineDivisions - 1))
            segmentTurnY = realAngleY - (turnPortionY * (lineDivisions - 1))
            segmentLength = length - (drawPortion * (lineDivisions - 1))
        if taperIndex > 0 and lineDivisions > 1:
            startPortionWidth = startWidth - (i / (lineDivisions - 1)) * (startWidth - endWidth)
            if not isLast:
                endPortionWidth = startWidth - ((i + 1) / (lineDivisions - 1)) * (startWidth - endWidth)
            else:
                endPortionWidth = endWidth
        else:
            startPortionWidth = width
            endPortionWidth = width
        turtle.rotateY(segmentTurnY)
        turtle.rotateZ(segmentTurnZ)
        end_basis = turtle.ring_basis()
        start_basis = end_basis if prev_basis is None else prev_basis
        prev_basis = end_basis
        # draw pipe for this segment
        start_pos = turtle.position()
        turtle.moveInMillimeters(segmentLength)
        end_pos = turtle.position()
        turtle.drawPipe(start_pos, end_pos,
                        startPortionWidth * turtle.scale_pixelsPerMm * 0.5,
                        endPortionWidth * turtle.scale_pixelsPerMm * 0.5,
                        turtle.stemSides, color,
                        basis_start=start_basis, basis_end=end_basis,
                        part_id=dxfIndex,
                        segment_index=i, segment_count=lineDivisions,
                        stroke_id=stroke_id)


# ── leaf drawing ──

def draw_leaf(leaf, direction):
    turtle = leaf.plant.turtle
    if turtle is None or leaf.hasFallenOff or _look(leaf).hide:
        return
    turtle.push()
    if direction == kDirectionRight:
        turtle.rotateX(128)
    pLeaf = leaf.plant.pLeaf
    # the original uses the STORED propFullSize (set at creation, updated
    # during grow) — recomputing from liveBiomass shrinks leaves that lost
    # biomass via post-flowering streaming
    propFullSize = leaf.propFullSize
    length = pLeaf.petioleLengthAtOptimalBiomass_mm * propFullSize
    if leaf.isSeedlingLeaf:
        length = length / 2
    width = pLeaf.petioleWidthAtOptimalBiomass_mm * propFullSize
    angle = _angle_with_sway(leaf, pLeaf.petioleAngle)
    petioleColor = require_color(pLeaf.petioleColor,
                                 f"species '{leaf.plant.name}' petioleColor")

    if leaf.isSeedlingLeaf:
        _draw_stem_segment(leaf, length, width, angle, 0, petioleColor,
                           pLeaf.petioleTaperIndex,
                           real_dxf_index(leaf, kExportPartPetiole),
                           turned=True)
        st = getattr(leaf.plant.params, "seedlingTdoParams", None)
        seed_scale = getattr(st, "scaleAtFullSize", 0) or \
            getattr(leaf.plant.pSeedlingLeaf, "scaleAtFullSize", 20) or 20
        scale = propFullSize * (seed_scale / 100.0)
        _draw_leaf_tdo(leaf, scale)
    else:
        stipule_container = getattr(leaf.plant.params, "stipuleTdoParams", None)
        if stipule_container is not None and \
                getattr(stipule_container, "scaleAtFullSize", 0) > 0:
            # NOTE: stipuleTdoParams lives at the params root in this port
            # (pLeaf has no such attribute — the original's TPlantLeafParams
            # does, but our parser hoists it)
            _draw_stipule(leaf)
        if pLeaf.compoundNumLeaflets <= 1:
            _draw_stem_segment(leaf, length, width, angle, 0, petioleColor,
                               pLeaf.petioleTaperIndex, kExportPartPetiole,
                               turned=True)
            _draw_leaflet(leaf, _leaf_scale(leaf))
        else:
            # compound leaves draw their main petiole first (original
            # drawWithDirection, kDontTaper), then the rachis/petiolet
            # structure — the port previously skipped the main petiole
            _draw_stem_segment(leaf, length, width, angle, 0, petioleColor,
                               kDontTaper, kExportPartPetiole, turned=True)
            _draw_compound_leaf(leaf, length, width, angle, petioleColor)
    turtle.pop()


def _draw_leaf_tdo(leaf, scale):
    """Draw a seedling leaf: reuse the regular leaf TDO unless the species
    defines a specific seedling leaf object (params.seedlingTdoParams)."""
    turtle = leaf.plant.turtle
    if turtle is None:
        return
    tdo = getattr(leaf.plant.params, "seedlingTdoParams", None)
    if tdo is None or tdo.object3D is None:
        tdo = leaf.plant.params.leafTdoParams
    if tdo is None or tdo.object3D is None:
        from .tdo_parser import AssetError
        raise AssetError(
            f"seedling leaf 3D object reference missing for species "
            f"'{leaf.plant.name}' (seedlingTdoParams.object3D "
            f"and pLeaf.leafTdoParams.object3D are both unset)")
    faceColor = require_color(tdo.faceColor,
                             f"species '{leaf.plant.name}' seedling leafTdoParams.faceColor")
    turtle.rotateX(_angle_with_sway(leaf, tdo.xRotationBeforeDraw))
    turtle.rotateY(_angle_with_sway(leaf, tdo.yRotationBeforeDraw))
    turtle.rotateZ(_angle_with_sway(leaf, tdo.zRotationBeforeDraw))
    turtle.rotateZ(-64)
    r_tdo = resolve_tdo(leaf.plant, tdo.object3D,
                        owner=f"species '{leaf.plant.name}' leafTdoParams.object3D")
    _draw_tdo(leaf, r_tdo, scale, faceColor,
              part_id=real_dxf_index(leaf, kExportPartLeaf),
              back_color=_back_color(tdo))


def _draw_stipule(leaf):
    turtle = leaf.plant.turtle
    if turtle is None:
        return
    pLeaf = leaf.plant.pLeaf
    tdoParams = leaf.plant.params.stipuleTdoParams
    turtle.push()
    turtle.rotateX(_angle_with_sway(leaf, tdoParams.xRotationBeforeDraw))
    turtle.rotateY(_angle_with_sway(leaf, tdoParams.yRotationBeforeDraw))
    turtle.rotateZ(_angle_with_sway(leaf, tdoParams.zRotationBeforeDraw))
    propFullSize = _prop_full_size(leaf)
    scale = propFullSize * (tdoParams.scaleAtFullSize / 100.0)
    if tdoParams.object3D is not None:
        color = require_color(tdoParams.faceColor,
                              f"species '{leaf.plant.name}' stipuleTdoParams.faceColor")
        r_tdo = resolve_tdo(leaf.plant, tdoParams.object3D,
                            owner=f"species '{leaf.plant.name}' stipuleTdoParams.object3D")
        count = max(1, int(getattr(tdoParams, "repetitions", 1) or 1))
        for _ in range(count):
            if count > 1:
                turtle.rotateY(256 / count)
            _draw_tdo(leaf, r_tdo, scale, color,
                      part_id=kExportPartLeafStipule,
                      back_color=_back_color(tdoParams))
    turtle.pop()


def _prop_full_size(leaf):
    # the stored field — set at creation (uncapped), re-capped during grow
    return leaf.propFullSize


def _angle_with_sway(part, angle):
    """Add the part's stored random sway to a draw angle (upart.angleWithSway:
    angle + (randomSwayIndex - 0.5) * randomSway; consumes no RNG)."""
    sway = getattr(part.plant.pGeneral, "randomSway", 0.0)
    if sway == 0:
        return angle
    return angle + ((getattr(part, "randomSwayIndex", 0.0) - 0.5) * sway)


def _compound_leaf_angle_with_sway(leaf, angle, count):
    """uleaf.compoundLeafAngleWithSway: per-leaflet-count stored sway."""
    result = angle
    if leaf.plant is None:
        return result
    count = max(0, count) % 49
    indexes = getattr(leaf, "compoundLeafRandomSwayIndexes", [])
    if count >= len(indexes):
        return result
    result = angle + ((indexes[count] - 0.5) *
                      getattr(leaf.plant.pGeneral, "randomSway", 0.0))
    return result


def _leaf_scale(leaf):
    """scale = propFullSize * leafTdoParams.scaleAtFullSize / 100 (original)."""
    from .tdo_parser import AssetError
    pfs = _prop_full_size(leaf)
    tdo = leaf.plant.params.leafTdoParams
    if tdo is None:
        raise AssetError(
            f"leaf TDO params missing for species '{leaf.plant.name}' "
            f"(pLeaf.leafTdoParams is None)")
    scale_at_full = tdo.scaleAtFullSize
    if scale_at_full is None:
        raise AssetError(
            f"leaf TDO scale missing for species '{leaf.plant.name}' "
            f"(pLeaf.leafTdoParams.scaleAtFullSize is {scale_at_full!r})")
    return pfs * scale_at_full / 100.0


def _draw_leaflet(leaf, scale):
    """DrawLeafOrLeaflet port: TDO at scale with rotations + rotateZ(-64)."""
    from .tdo_parser import AssetError
    if scale == 0:
        return  # leafless species, e.g. baby's breath
    turtle = leaf.plant.turtle
    pLeaf = leaf.plant.pLeaf
    tdo = leaf.plant.params.leafTdoParams
    if tdo is None:
        raise AssetError(
            f"leaf TDO params missing for leaf on species "
            f"'{leaf.plant.name}' (pLeaf.leafTdoParams is None)")
    if tdo.object3D is None:
        raise AssetError(
            f"leaf 3D object reference is None for species "
            f"'{leaf.plant.name}' (pLeaf.leafTdoParams.object3D not set)")
    r_tdo = resolve_tdo(leaf.plant, tdo.object3D,
                        owner=f"species '{leaf.plant.name}' leafTdoParams.object3D")
    turtle.rotateX(_angle_with_sway(leaf, tdo.xRotationBeforeDraw))
    turtle.rotateY(_angle_with_sway(leaf, tdo.yRotationBeforeDraw))
    turtle.rotateZ(_angle_with_sway(leaf, tdo.zRotationBeforeDraw))
    turtle.rotateZ(-64)  # pull leaf up to plane of petiole
    faceColor = require_color(tdo.faceColor,
                              f"species '{leaf.plant.name}' leafTdoParams.faceColor")
    _draw_tdo(leaf, r_tdo, scale, faceColor,
              part_id=real_dxf_index(leaf, kExportPartLeaf),
              back_color=_back_color(tdo))


def _draw_compound_leaf(leaf, length, width, angle, petioleColor):
    """Faithful port of drawCompoundLeafPinnate/Palmate (original uleaf.py)."""
    turtle = leaf.plant.turtle
    if turtle is None:
        return
    pLeaf = leaf.plant.pLeaf
    numLeaflets = int(pLeaf.compoundNumLeaflets)
    if numLeaflets <= 1:
        return
    scale = _leaf_scale(leaf)
    pfs = _prop_full_size(leaf)
    rachis_ratio = getattr(pLeaf, "compoundRachisToPetioleRatio", 30.0)
    pinnate = int(getattr(pLeaf, "compoundPinnateOrPalmate", 0))
    rachis_len = pLeaf.petioleLengthAtOptimalBiomass_mm * pfs * rachis_ratio / 100.0
    rachis_wid = pLeaf.petioleWidthAtOptimalBiomass_mm * pfs

    def _bend_angle(count):
        """bendAngleForCompoundLeaf: curve the leaf as leaflets accumulate."""
        start = getattr(pLeaf, "compoundCurveAngleAtStart", 0.0) or 0.0
        full = getattr(pLeaf, "compoundCurveAngleAtFullSize", 4.0)
        difference = abs(full - start)
        leaflet_effect = 0.75 + 0.25 * umath.safedivExcept(count, numLeaflets - 1, 0)
        pfs_this = max(0.0, min(1.0, (0.25 + 0.75 * pfs) * leaflet_effect))
        if full > start:
            return start + difference * pfs_this
        return start - difference * pfs_this

    if pinnate == 0:  # pinnate: leaflets along the rachis
        opposite = int(getattr(pLeaf, "compoundPinnateLeafletArrangement", 0)) \
            == kArrangementOpposite
        for i in range(numLeaflets, 0, -1):
            # opposite leaflets share a rachis segment, two by two
            if i != 1 and (i % 2 == 1 or not opposite):
                # draw the rachis segment to this leaflet
                bend = _bend_angle(i)
                _draw_stem_segment(
                    leaf, rachis_len, rachis_wid,
                    _compound_leaf_angle_with_sway(leaf, bend, i),
                    _compound_leaf_angle_with_sway(leaf, 0, i),
                    petioleColor, kDontTaper, kExportPartPetiole)
            turtle.push()
            # petiole off the rachis: ±32°, alternating; terminal leaflet straight
            if i == 1:
                lf_angle = 0
            elif i % 2 == 1:
                lf_angle = 32
            else:
                lf_angle = -32
            _draw_stem_segment(
                leaf, scale * pLeaf.petioleLengthAtOptimalBiomass_mm * pfs,
                scale * pLeaf.petioleWidthAtOptimalBiomass_mm * pfs,
                0, _compound_leaf_angle_with_sway(leaf, lf_angle, i),
                petioleColor, pLeaf.petioleTaperIndex, kExportPartPetiole)
            _draw_leaflet(leaf, scale)
            turtle.pop()
    else:  # palmate: leaflets radiate from a point
        angle_one = umath.safedivExcept(64, numLeaflets, 0)
        for i in range(numLeaflets, 0, -1):
            turtle.push()
            if i == 1:
                leaflet_angle = 0
            elif i % 2 == 1:
                leaflet_angle = angle_one * i * -1
            else:
                leaflet_angle = angle_one * i
            _draw_stem_segment(leaf, rachis_len, rachis_wid, 0, leaflet_angle,
                               petioleColor, pLeaf.petioleTaperIndex,
                               kExportPartPetiole)
            _draw_leaflet(leaf, scale)
            turtle.pop()


# ── meristem / inflorescence TDO drawing ──

def draw_meristem(meristem):
    plant = meristem.plant
    turtle = plant.turtle
    if turtle is None or meristem.isApical or _look(meristem).hide:
        return
    bud = plant.pAxillaryBud
    if bud is None or bud.scaleAtFullSize == 0 or bud.object3D is None:
        return
    daysToFullSize = 5
    scale = (bud.scaleAtFullSize / 100.0) * min(1.0, meristem.age / daysToFullSize)
    if scale <= 0:
        return
    _turn(meristem)
    numParts = 5
    color = require_color(bud.faceColor,
                          f"species '{plant.name}' pAxillaryBud.faceColor")
    for i in range(numParts):
        turtle.rotateX(256 / numParts)
        turtle.push()
        turtle.rotateZ(-64)
        turtle.rotateX(_angle_with_sway(meristem, bud.xRotationBeforeDraw))
        turtle.rotateY(_angle_with_sway(meristem, bud.yRotationBeforeDraw))
        turtle.rotateZ(_angle_with_sway(meristem, bud.zRotationBeforeDraw))
        r_tdo = resolve_tdo(plant, bud.object3D)
        if r_tdo is not None:
            _draw_tdo(meristem, r_tdo, scale, color,
                      part_id=kExportPartMeristem,
                      back_color=_back_color(bud))
        turtle.pop()


# ── inflorescence / flower drawing ──

# flower row order (matches the original kFirstPetals..kSepals layer loop)
_FLOWER_ROW_ORDER = ["kFirstPetals", "kSecondPetals", "kThirdPetals",
                     "kFourthPetals", "kFifthPetals", "kSepals"]

kDrawNoBud = 0
kDrawSingleTdoBud = 1
kDrawOpeningFlower = 2


def _flower_row(p, key):
    """Get a flower TDO row (TdoParamsCompat) from inflorescence params."""
    if not isinstance(p, dict):
        return None
    return p.get("tdoParams", {}).get(key)


def _prop_full_size_inflor(inflor, p):
    return umath.safedivExcept(inflor.liveBiomass_pctMPB,
                               _gp(p, "optimalBiomass_pctMPB", 1.0), 0)


def _all_flowers_drawn(inflor):
    return all(getattr(f, "hasBeenDrawn", False) for f in inflor.flowers)


def _length_or_width_at_age(inflor, p, starting, fraction):
    daysAll = _gp(p, "daysToAllFlowersCreated", 10)
    ageBounded = min(daysAll, inflor.daysSinceStartedMakingFlowers)
    if daysAll != 0:
        return umath.safedivExcept(starting * ageBounded, daysAll, 0) * fraction
    return starting * ageBounded * fraction


def _row_color(row, plant, key):
    color = getattr(row, "faceColor", None)
    if color is None:
        from .tdo_parser import AssetError
        raise AssetError(
            f"flower row '{key}' for species '{plant.name}' has no faceColor "
            f"(pFlower tdoParams['{key}'].faceColor is None)")
    return color


def _draw_circle_of_tdos(part, tdo, color, pullBackAngle, scale, numParts,
                         partsArranged, open_, isFruit=False, part_id=None,
                         back_color=None):
    """Faithful port of PdFlowerFruit.drawCircleOfTdos (ufruit.py).

    open_: petals are pulled up to the plane of the stalk (rotateY(32));
    isFruit: closed fruit sections align with rotateZ(-64) instead of the
    pull-back angle.
    """
    if scale <= 0.0 or numParts <= 0:
        # the original loops range(repetitions): 0 repetitions draws nothing
        return
    turtle = part.plant.turtle
    if turtle is None:
        return
    turtle.push()
    if partsArranged and numParts > 0:
        turnPortion = 256 / numParts
        leftOverDegrees = 256 - turnPortion * numParts
        addition = umath.safedivExcept(leftOverDegrees, numParts, 0) \
            if leftOverDegrees > 0 else 0
        carryOver = 0
        for i in range(1, numParts + 1):
            addThisTime = int(addition + carryOver)
            carryOver = carryOver + addition - addThisTime
            if carryOver < 0:
                carryOver = 0
            turtle.rotateX(turnPortion + addThisTime)
            turtle.push()
            # aligns the object as stored in the file to how it draws on the plant
            turtle.rotateZ(-64)
            if open_:
                # pulls the petal up to the plane of the stalk (perpendicular)
                turtle.rotateY(32)
            turtle.rotateX(pullBackAngle)
            _draw_tdo(part, tdo, scale, color, part_id=part_id,
                      lifecycle_stage=getattr(part, "stage", None),
                      back_color=back_color)
            turtle.pop()
    else:
        turtle.push()
        if isFruit:
            turtle.rotateZ(-64)
        else:
            turtle.rotateZ(-pullBackAngle)
        _draw_tdo(part, tdo, scale, color, part_id=part_id,
                  lifecycle_stage=getattr(part, "stage", None),
                  back_color=back_color)
        turtle.pop()
    turtle.pop()


def draw_inflorescence(inflor):
    """Port of PdInflorescence.draw + drawApex/drawHead/drawBracts/
    drawPeduncle/drawFlower (uinflor.py)."""
    plant = inflor.plant
    turtle = plant.turtle
    if turtle is None:
        return
    p = plant.pInflor[inflor.gender]
    if not p or not inflor.flowers or _look(inflor).hide:
        return
    for flower in inflor.flowers:
        flower.hasBeenDrawn = False
    turtle.push()
    _draw_inflor_bracts(inflor, p)
    _draw_peduncle(inflor, p)
    if _gp(p, "isHead", False):
        _draw_head(inflor, p)
    else:
        _draw_apex(inflor, p, int(_gp(p, "numFlowersOnMainBranch", 1)),
                   0, True)
    turtle.pop()


def _draw_inflor_bracts(inflor, p):
    """Port of drawBracts: radial circle of bract TDOs around the stalk."""
    turtle = inflor.plant.turtle
    bract = p.get("bractTdoParams") if isinstance(p, dict) else None
    if bract is None or _gp(bract, "scaleAtFullSize", 0.0) <= 0:
        return
    tdo = getattr(bract, "object3D", None)
    if tdo is None:
        return
    r_tdo = resolve_tdo(inflor.plant, tdo,
                        owner=f"species '{inflor.plant.name}' bractTdoParams.object3D")
    scale = (_gp(bract, "scaleAtFullSize", 0.0) / 100.0) * _prop_full_size_inflor(inflor, p)
    color = _row_color(bract, inflor.plant, "bractTdoParams")
    # repetitions == 0 draws nothing (drawCircleOfTdos loops range(reps));
    # a falsy `or` must not coerce it to 1
    reps = int(_gp(bract, "repetitions", 1))
    radial = _gp(bract, "radiallyArranged", True)
    pull = _gp(bract, "pullBackAngle", 0.0)
    bract_part = real_dxf_index(inflor, kExportPartInflorescenceBractFemale)
    turtle.push()
    turtle.rotateX(_angle_with_sway(inflor, _gp(bract, "xRotationBeforeDraw", 0.0)))
    turtle.rotateY(_angle_with_sway(inflor, _gp(bract, "yRotationBeforeDraw", 0.0)))
    turtle.rotateZ(_angle_with_sway(inflor, _gp(bract, "zRotationBeforeDraw", 0.0)))
    if reps <= 0:
        turtle.pop()
        return
    if radial:
        turn = 256 / reps
        for _ in range(reps):
            turtle.push()
            # aligns the object as stored in the file
            turtle.rotateY(-64)
            turtle.rotateX(64)
            turtle.rotateX(pull)
            _draw_tdo(inflor, r_tdo, scale, color, part_id=bract_part,
                      back_color=_back_color(bract))
            turtle.pop()
            turtle.rotateX(turn)
    else:
        turtle.push()
        turtle.rotateY(-64)
        turtle.rotateX(64)
        turtle.rotateX(pull)
        _draw_tdo(inflor, r_tdo, scale, color, part_id=bract_part,
                  back_color=_back_color(bract))
        turtle.pop()
    turtle.pop()


def _draw_peduncle(inflor, p):
    """Port of drawPeduncle: the inflorescence's main stalk segment."""
    turtle = inflor.plant.turtle
    zAngle = 0.0
    if inflor.phytomerAttachedTo is not None:
        if inflor.phytomerAttachedTo.leftBranchPlantPart is inflor:
            zAngle = _gp(p, "peduncleAngleFromVegetativeStem", 0.0)
        elif inflor.phytomerAttachedTo.rightBranchPlantPart is inflor:
            zAngle = _gp(p, "peduncleAngleFromVegetativeStem", 0.0)
            turtle.rotateX(128)
        elif inflor.isApical:
            zAngle = _gp(p, "apicalStalkAngleFromVegetativeStem", 0.0)
    propFullSize = _prop_full_size_inflor(inflor, p)
    if inflor.isApical:
        length = _length_or_width_at_age(inflor, p,
                                         _gp(p, "terminalStalkLength_mm", 0.0),
                                         propFullSize)
    else:
        length = _length_or_width_at_age(inflor, p,
                                         _gp(p, "peduncleLength_mm", 0.0),
                                         propFullSize)
    width = _length_or_width_at_age(inflor, p, _gp(p, "internodeWidth_mm", 0.0),
                                    propFullSize)
    color = _gp(p, "stalkColor", None)
    if color is None:
        from .tdo_parser import AssetError
        raise AssetError(
            f"inflorescence stalk color missing for species "
            f"'{inflor.plant.name}' (pInflor stalkColor is None)")
    _draw_stem_segment(inflor, length, width, zAngle, 0, color, kDontTaper,
                       real_dxf_index(inflor, kExportPartInflorescenceStalkFemale),
                       turned=True)


def _draw_inflor_internode(inflor, p):
    """Port of drawInternode: stalk segment between successive flowers."""
    if _all_flowers_drawn(inflor):
        return
    if _gp(p, "internodeLength_mm", 0.0) == 0.0:
        return
    propFullSize = _prop_full_size_inflor(inflor, p)
    length = _length_or_width_at_age(inflor, p, _gp(p, "internodeLength_mm", 0.0),
                                     propFullSize)
    width = _length_or_width_at_age(inflor, p, _gp(p, "internodeWidth_mm", 0.0),
                                    propFullSize)
    # The v2.7 EXE does NOT apply random sway to inflorescence-internode
    # angles (the transpiled v2.6.2 source uinflor.py:515-516 wraps both
    # angles in angleWithSway). Evidence: Garden plants reference OBJ corn
    # tassel — 42 male + 2 female internode blocks, all pipes straight
    # (ringDelta == centerDelta) despite base angle 0 and per-inflorescence
    # sway indices that span 0..1. Our port drew ±3.6-unit sway twists there
    # (corn inflorescence internode female 3.12 mm2 vs ref 0.29).
    zAngle = _gp(p, "angleBetweenInternodes", 0.0)
    yAngle = 0.0
    color = _gp(p, "stalkColor", None)
    if color is None:
        from .tdo_parser import AssetError
        raise AssetError(
            f"inflorescence stalk color missing for species "
            f"'{inflor.plant.name}' (pInflor stalkColor is None)")
    _draw_stem_segment(inflor, length, width, zAngle, yAngle, color, kDontTaper,
                       real_dxf_index(inflor, kExportPartInflorescenceInternodeFemale))


def _draw_apex(inflor, p, internodeCount, flowerIndexOffset, mainBranch):
    """Port of drawApex: raceme/panicle — flowers on the main stem plus
    optional side branches."""
    turtle = inflor.plant.turtle
    if turtle is None:
        return
    numBranches = int(_gp(p, "numBranches", 0))
    flowersPerBranch = int(_gp(p, "numFlowersPerBranch", 1))
    flowersOnMain = int(_gp(p, "numFlowersOnMainBranch", 1))
    branchesDrawn = 0
    if internodeCount > 0:
        if mainBranch:
            turtle.push()
        if mainBranch:
            while branchesDrawn < numBranches:
                _draw_inflor_internode(inflor, p)
                branchesDrawn += 1
        i = internodeCount
        while i >= 1:
            if _gp(p, "flowersSpiralOnStem", False):
                turtle.rotateX(98)
            _draw_inflor_internode(inflor, p)
            turtle.push()
            _draw_inflor_flower(inflor, p, flowerIndexOffset + i)
            turtle.pop()
            i -= 1
        if mainBranch:
            turtle.pop()
    branchesDrawn = 0
    if mainBranch:
        while branchesDrawn < numBranches:
            if _gp(p, "flowersSpiralOnStem", False):
                turtle.rotateX(98)
            _draw_inflor_internode(inflor, p)
            _draw_axillary_bud(inflor, p, flowersPerBranch,
                               flowersOnMain + branchesDrawn * flowersPerBranch)
            branchesDrawn += 1
            if (not _gp(p, "branchesAreAlternate", False)) and branchesDrawn < numBranches:
                turtle.push()
                turtle.rotateX(128)
                _draw_axillary_bud(inflor, p, flowersPerBranch,
                                   flowersOnMain + branchesDrawn * flowersPerBranch)
                branchesDrawn += 1
                turtle.pop()


def _draw_axillary_bud(inflor, p, internodeCount, flowerIndexOffset):
    """Port of drawAxillaryBud: a side branch of the inflorescence."""
    if _all_flowers_drawn(inflor):
        return
    turtle = inflor.plant.turtle
    angle = _angle_with_sway(inflor, _gp(p, "branchAngle", 0.0))
    turtle.push()
    turtle.rotateZ(angle)
    _draw_apex(inflor, p, internodeCount, flowerIndexOffset, False)
    turtle.pop()


def _draw_inflor_flower(inflor, p, internodeCount):
    """Port of drawFlower: pedicel + the flower/fruit object itself."""
    if _all_flowers_drawn(inflor):
        return
    propFullSize = _prop_full_size_inflor(inflor, p)
    length = _length_or_width_at_age(inflor, p, _gp(p, "pedicelLength_mm", 0.0),
                                     propFullSize)
    width = _length_or_width_at_age(inflor, p, _gp(p, "internodeWidth_mm", 0.0),
                                    propFullSize)
    angle = _angle_with_sway(inflor, _gp(p, "pedicelAngle", 0.0))
    if _gp(p, "flowersDrawTopToBottom", False):
        flowerIndex = internodeCount
    else:
        flowerIndex = len(inflor.flowers) - internodeCount + 1
    color = _gp(p, "pedicelColor", None)
    if color is None:
        from .tdo_parser import AssetError
        raise AssetError(
            f"pedicel color missing for species '{inflor.plant.name}' "
            f"(pInflor pedicelColor is None)")
    _draw_stem_segment(inflor, length, width, angle, 0, color,
                       _gp(p, "pedicelTaperIndex", 100),
                       real_dxf_index(inflor, kExportPartPedicelFemale))
    if 0 <= flowerIndex - 1 < len(inflor.flowers):
        _draw_flower_fruit(inflor.flowers[flowerIndex - 1])


def _draw_head(inflor, p):
    """Port of drawHead: radial head (e.g. sunflower)."""
    turtle = inflor.plant.turtle
    turtle.rotateY(64)
    turtle.rotateZ(64)
    # give a little angle down to make it look more natural
    turtle.rotateY(32)
    if len(inflor.flowers) > 0:
        turnPortion = 256 / len(inflor.flowers)
        leftOverDegrees = 256 - turnPortion * len(inflor.flowers)
        addition = umath.safedivExcept(leftOverDegrees, len(inflor.flowers), 0) \
            if leftOverDegrees > 0 else 0
        carryOver = 0
        for i in range(len(inflor.flowers) - 1, -1, -1):
            addThisTime = int(addition + carryOver)
            carryOver = carryOver + addition - addThisTime
            if carryOver < 0:
                carryOver = 0
            turtle.rotateZ(turnPortion + addThisTime)
            turtle.push()
            _draw_inflor_flower(inflor, p, i + 1)
            turtle.pop()


def _draw_flower_fruit(flower):
    """Port of PdFlowerFruit.draw (ufruit.py): bud stage, open flower,
    or fruit when the flower has set fruit. Fallen flowers draw nothing
    (ufruit.py draw line 284)."""
    plant = flower.plant
    turtle = plant.turtle
    if turtle is None:
        return
    if getattr(flower, "hasFallenOff", False):
        return
    if _look(flower).hide:
        flower.hasBeenDrawn = True  # the stalk ends after its last flower
        return
    p = plant.pFlower[flower.gender]
    if not p:
        return
    # The flower's propFullSize is relative to the FLOWER's own optimal
    # biomass (pFlower.optimalBiomass_pctMPB), clamped to [0,1] like the
    # original — NOT the inflorescence's optimalBiomass.
    if getattr(flower, "stage", "bud") in ("unripe_fruit", "ripe_fruit"):
        fruit_params = getattr(plant.params, "pFruit", None)
        propFullSize = min(1.0, umath.safedivExcept(
            flower.liveBiomass_pctMPB + flower.deadBiomass_pctMPB,
            _gp(fruit_params, "optimalBiomass_pctMPB", 1.0), 0))
    else:
        # original computes propFullSize during growth as
        # min(1, (live + dead) / pFlower.optimalBiomass) — total biomass,
        # not just live (ufruit.pas kActivityGrowReproductive)
        propFullSize = min(1.0, umath.safedivExcept(
            flower.liveBiomass_pctMPB + flower.deadBiomass_pctMPB,
            _gp(p, "optimalBiomass_pctMPB", 1.0), 0))
    turtle.push()
    _turn(flower)
    stage = getattr(flower, "stage", None)
    if stage is None:
        stage = "open" if flower.isOpen and not flower.hasSetFruit else "bud"
    if stage == "bud":
        # kDrawNoBud == 0 is a legitimate option — never coerce it to the
        # default with a truthiness `or`
        budOption = int(_gp(p, "budDrawingOption", kDrawSingleTdoBud))
        if budOption == kDrawNoBud:
            pass
        elif budOption == kDrawSingleTdoBud:
            bud = _flower_row(p, "kBud")
            if bud is not None and _gp(bud, "scaleAtFullSize", 0.0) > 0:
                _draw_bud_row(flower, bud, propFullSize, "kBud")
        else:  # kDrawOpeningFlower
            _draw_open_flower(flower, p, propFullSize, True)
    elif stage in ("unripe_fruit", "ripe_fruit") or flower.hasSetFruit:
        draw_fruit(flower, plant)
    else:
        _draw_open_flower(flower, p, propFullSize, False)
    flower.hasBeenDrawn = True
    turtle.pop()


def _draw_bud_row(flower, row, propFullSize, key):
    """Draw a single TDO row as a closed circle (bud petals)."""
    turtle = flower.plant.turtle
    scale = (_gp(row, "scaleAtFullSize", 0.0) / 100.0) * propFullSize
    if scale <= 0:
        return
    tdo = getattr(row, "object3D", None)
    if tdo is None:
        return
    r_tdo = resolve_tdo(flower.plant, tdo,
                        owner=f"species '{flower.plant.name}' flower row '{key}' object3D")
    turtle.rotateX(_angle_with_sway(flower, _gp(row, "xRotationBeforeDraw", 0.0)))
    turtle.rotateY(_angle_with_sway(flower, _gp(row, "yRotationBeforeDraw", 0.0)))
    turtle.rotateZ(_angle_with_sway(flower, _gp(row, "zRotationBeforeDraw", 0.0)))
    _draw_circle_of_tdos(flower, r_tdo, _row_color(row, flower.plant, key),
                         _gp(row, "pullBackAngle", 0.0), scale,
                         int(_gp(row, "repetitions", 1)),
                         _gp(row, "radiallyArranged", True), False,
                         part_id=real_dxf_index(flower, ROW_KEY_TO_BASE_PART[key]),
                         back_color=_back_color(row))


def _draw_open_flower(flower, p, propFullSize, drawAsOpening):
    """Port of drawFlower: pistils, stamens, then petal/other rows."""
    turtle = flower.plant.turtle
    _draw_floral_axis(flower, p, propFullSize, drawAsOpening, isStamen=False)
    _draw_floral_axis(flower, p, propFullSize, drawAsOpening, isStamen=True)
    for key in _FLOWER_ROW_ORDER:
        row = _flower_row(p, key)
        if row is None:
            continue
        scale = (_gp(row, "scaleAtFullSize", 0.0) / 100.0) * propFullSize
        if scale <= 0:
            continue
        tdo = getattr(row, "object3D", None)
        if tdo is None:
            continue
        r_tdo = resolve_tdo(flower.plant, tdo,
                            owner=f"species '{flower.plant.name}' flower row '{key}' object3D")
        angle = _angle_with_sway(flower, _gp(row, "pullBackAngle", 0.0))
        if drawAsOpening:
            angle = angle * propFullSize * 2
            if angle > _gp(row, "pullBackAngle", 0.0):
                angle = _gp(row, "pullBackAngle", 0.0)
        turtle.push()
        turtle.rotateX(_angle_with_sway(flower, _gp(row, "xRotationBeforeDraw", 0.0)))
        turtle.rotateY(_angle_with_sway(flower, _gp(row, "yRotationBeforeDraw", 0.0)))
        turtle.rotateZ(_angle_with_sway(flower, _gp(row, "zRotationBeforeDraw", 0.0)))
        _draw_circle_of_tdos(flower, r_tdo, _row_color(row, flower.plant, key),
                             angle, scale,
                             int(_gp(row, "repetitions", 1)),
                             _gp(row, "radiallyArranged", True), True,
                             part_id=real_dxf_index(
                                 flower, ROW_KEY_TO_BASE_PART[key]),
                             back_color=_back_color(row))
        turtle.pop()


def _draw_floral_axis(flower, p, propFullSize, drawAsOpening, isStamen):
    """Port of drawPistilsAndStamens: styles/filaments + stigma/anther TDOs."""
    turtle = flower.plant.turtle
    row_key = "kStamens" if isStamen else "kPistils"
    row = _flower_row(p, row_key)
    num = int(_gp(p, "numStamens", 0)) if isStamen else \
        int(_gp(p, "numPistils", 0))
    if num <= 0:
        return
    line_len = _gp(p, "filamentLength_mm", 0.0) if isStamen else \
        _gp(p, "styleLength_mm", 0.0)
    line_wid = _gp(p, "filamentWidth_mm", 0.0) if isStamen else \
        _gp(p, "styleWidth_mm", 0.0)
    line_color = _gp(p, "filamentColor", None) if isStamen else \
        _gp(p, "styleColor", None)
    taper = _gp(p, "filamentTaperIndex", 100) if isStamen else \
        _gp(p, "styleTaperIndex", 100)
    line_part = real_dxf_index(
        flower, kExportPartFilamentFemale if isStamen else kExportPartStyleFemale)
    tdo_part = real_dxf_index(
        flower, kExportPartAntherFemale if isStamen else kExportPartStigmaFemale)
    turtle.push()
    if row is not None:
        turnPortion = 256 / num
        leftOverDegrees = 256 - turnPortion * num
        addition = umath.safedivExcept(leftOverDegrees, num, 0) \
            if leftOverDegrees > 0 else 0
        carryOver = 0
        for _ in range(num):
            turtle.push()
            if line_len > 0 and line_wid > 0:
                length = max(0.0, propFullSize * line_len)
                width = max(0.0, propFullSize * line_wid)
                angle = _angle_with_sway(flower, _gp(row, "pullBackAngle", 0.0))
                if drawAsOpening:
                    angle = angle * propFullSize
                if line_color is not None:
                    _draw_stem_segment(flower, length, width, angle, 0,
                                       line_color, taper, line_part)
            scale = (_gp(row, "scaleAtFullSize", 0.0) / 100.0) * propFullSize
            tdo = getattr(row, "object3D", None)
            if tdo is not None:
                r_tdo = resolve_tdo(flower.plant, tdo,
                                    owner=f"species '{flower.plant.name}' "
                                          f"flower row '{row_key}' object3D")
                turtle.rotateX(_angle_with_sway(flower, _gp(row, "xRotationBeforeDraw", 0.0)))
                turtle.rotateY(_angle_with_sway(flower, _gp(row, "yRotationBeforeDraw", 0.0)))
                turtle.rotateZ(_angle_with_sway(flower, _gp(row, "zRotationBeforeDraw", 0.0)))
                _draw_circle_of_tdos(flower, r_tdo,
                                     _row_color(row, flower.plant, row_key),
                                     0.0, scale,
                                     int(_gp(row, "repetitions", 1)),
                                     _gp(row, "radiallyArranged", True), True,
                                     part_id=tdo_part,
                                     back_color=_back_color(row))
            turtle.pop()
            addThisTime = int(addition + carryOver)
            carryOver = carryOver + addition - addThisTime
            if carryOver < 0:
                carryOver = 0
            turtle.rotateX(turnPortion + addThisTime)
    turtle.pop()


def draw_fruit(flower, plant):
    """Draw the fruit TDO for a flower that has set fruit.

    Faithful port: scale = (scaleAtFullSize/100) * flower propFullSize,
    circle-of-TDOs radial arrangement. Color follows stage: unripe fruit
    (isRipe False) uses alternateFaceColor, ripe fruit uses faceColor
    (matching ufruit.py draw: unripe = alternate color, ripe = regular).
    """
    turtle = plant.turtle
    if turtle is None:
        return
    from .tdo_parser import AssetError
    fruit_params = getattr(plant.params, "pFruit", None)
    if fruit_params is None:
        raise AssetError(
            f"cannot draw fruit for species '{plant.name}': pFruit params missing")
    tdo_container = getattr(fruit_params, "tdoParams", None)
    if tdo_container is None:
        raise AssetError(
            f"cannot draw fruit for species '{plant.name}': "
            f"pFruit.tdoParams missing (fruit 3D object reference not set)")
    if tdo_container.object3D is None:
        raise AssetError(
            f"cannot draw fruit for species '{plant.name}': "
            f"pFruit.tdoParams.object3D is None")
    r_tdo = resolve_tdo(plant, tdo_container.object3D,
                        owner=f"species '{plant.name}' pFruit.tdoParams.object3D")
    # Fruit propFullSize is relative to the FRUIT's own optimal biomass
    # (pFruit.optimalBiomass_pctMPB), clamped to [0,1] like the original
    # (ufruit.py draw: min(1.0, totalBiomass / pFruit.optimalBiomass)).
    fruit_optimal = _gp(fruit_params, "optimalBiomass_pctMPB", 1.0)
    prop_full_size = min(
        1.0,
        (flower.liveBiomass_pctMPB + flower.deadBiomass_pctMPB)
        / max(0.001, fruit_optimal),
    )
    scale_at_full = getattr(tdo_container, "scaleAtFullSize", 0.0)
    if not scale_at_full:
        raise AssetError(
            f"cannot draw fruit for species '{plant.name}': "
            f"pFruit.tdoParams.scaleAtFullSize is {scale_at_full!r}")
    scale = (scale_at_full / 100.0) * prop_full_size
    # stage color: ripe uses faceColor, unripe uses alternateFaceColor
    # (fall back to faceColor if the alternate color is unset)
    back = _back_color(tdo_container)
    if getattr(flower, "isRipe", False):
        color = tdo_container.faceColor
    else:
        color = getattr(tdo_container, "alternateFaceColor", None)
        back = getattr(tdo_container, "alternateBackfaceColor", None) or back
        if color is None:
            color = tdo_container.faceColor
    if color is None:
        raise AssetError(
            f"cannot draw fruit for species '{plant.name}': "
            f"pFruit.tdoParams.faceColor is None "
            f"(ripe section front face color not set in .pla)")
    reps = max(1, int(getattr(tdo_container, "repetitions", 1) or 1))
    radial = getattr(tdo_container, "radiallyArranged", True)
    pull_back = getattr(tdo_container, "pullBackAngle", 0.0) or 0.0
    fruit_part = kExportPartRipeFruit if getattr(flower, "isRipe", False) \
        else kExportPartUnripeFruit
    turtle.push()
    turtle.rotateX(_angle_with_sway(
        flower, getattr(tdo_container, "xRotationBeforeDraw", 0.0) or 0.0))
    turtle.rotateY(_angle_with_sway(
        flower, getattr(tdo_container, "yRotationBeforeDraw", 0.0) or 0.0))
    turtle.rotateZ(_angle_with_sway(
        flower, getattr(tdo_container, "zRotationBeforeDraw", 0.0) or 0.0))
    _draw_circle_of_tdos(flower, r_tdo, color, pull_back, scale, reps, radial,
                         False, isFruit=True, part_id=fruit_part,
                         back_color=back)
    turtle.pop()
