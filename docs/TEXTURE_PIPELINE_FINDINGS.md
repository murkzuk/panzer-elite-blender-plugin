# Texture pipeline: everything established (2026-08-12/13)

Consolidated so none of it has to be re-derived. Split into **settled** (measured or
taken from real engine source) and **open**. Where a fact came from source, the function
and file are named; where it came from measurement, the sample size is given.

---

## SETTLED — texture id encoding

`textureOfset` (per face, 32-bit). From `rrReNumTLB()` and `rrUsedSelection()`
(`rrobjpex.c` / `Rrdwire.c`), and ObjEdit's `ImageLibUnit.pas`:

| Bits | Meaning |
|---|---|
| 0-11 | part id within the library |
| 12-15 | library slot |
| 16-19 | one crop-origin nibble (16px units) |
| 20-23 | the other crop-origin nibble |
| 31 | "is textured" flag |

**32-library extension**: a part id above 2047 means the real slot is `slot+16` and the
real id is `id-2048`. ObjEdit writes the runtime id as `part_id + slot*MAX_PARTS`
(`MAX_PARTS=4096`, `MAX_LIB_PARTS=2048`, `MAX_LIBS=31`).

Verified by round-tripping **115,613 real textured faces with zero mismatches**. Real
content uses slots up to 23, with **28,772 faces in slots >= 16**.

**Impact**: decoding this took TigerE_1 from 35% to 100% resolved and TigerL from 71% to
100%. Shipped.

## SETTLED — which library a face uses

A face names its own slot; resolution must use it. Scanning all loaded libraries and
taking the first with a matching id gives *wrong-but-plausible* textures, because many
libraries share ids. Shipped: own-slot first, fallback to searching.

Auto-detect must also assign libraries to the slots faces actually name (not number
score-ranked matches 0,1,2...). Slots with very few distinct ids cannot identify a
library at all - on the Italy Tiger 89% of faces sit in one slot referencing **two**
entries, so every library ties. Confident slots are settled first; sparse slots break
ties toward the family already chosen.

An `.RRI` can be structurally unable to name a slot: the 8- and 16-slot variants cannot
express slots 16-31. A real Tiger1 has 289 faces in slot 16 against a 16-slot RRI.

## SETTLED — atlas geometry

- Atlas bitmap is always **256 x 4096**.
- An entry occupies `(posX*16, posY*16)` with size `(sizeX, sizeY)`, **top-down**.
  From `ImageLibUnit.pas`: `startX := posX*16; startY := posY*16;` then reading
  `Picture.Bitmap.canvas.pixels[startX+x, startY+y]`.
- Each entry is uploaded to the renderer as its **own texture** (`rrSendTexturePart` ->
  `halSendTextureBMP`), decomposed into 16x16 blocks. So per-face UVs are relative to the
  entry, not the whole atlas.
- `.TLB` files come in three sizes: **461,064** (table only), **1,510,718** (+ an embedded
  256x4096 8-bit BMP), **3,606,846** (+ an embedded 24-bit BMP). The entry table is
  identical in all three, so reading the first 461,064 bytes is correct. 64 of 580+ real
  libraries embed a bitmap.
- An embedded bitmap can differ from its sibling `_8.BMP` in 100% of bytes and still be
  **the same artwork with a different palette** - do not treat byte-difference as
  evidence of different content.
- `.TLB` palette: 256 entries of `[R,G,B,0]` in the first 1024 bytes of the 2048-byte
  block, rest zero. **Reverse of BMP's `[B,G,R,0]`.** From `rrSendTexturePal()`.

## OPEN — how a face's texture coordinates are derived

**This is the unsolved problem and the cause of "jumbled textures".**

Measured on `Italy_Obj/Tiger1.RRF` (4,785 textured faces):

- **Every face has all-zero corner bytes.** No explicit per-face UVs.
- **`attribVList` is 96.6% zero** - not carrying UVs either.
- 4,256 faces reference **two** entries with near-identical size and origin.
- `materialInfo` bits 8-15 give a crop size (`((nibble)+1)*16`), per `rrSetTexture()`:
  `inf |= (((sx>>4)-1)<<8) | (((sy>>4)-1)<<12)`.
- `rrUsedSelection()`'s all-zero branch reads:
  `SizeX=((TexInfo2>>4)+1)*16; StartX=((TexInfo>>20)&0xf)*16; StartY=((TexInfo>>16)&0xf)*16`.

**Why the obvious reading is wrong**: entry 74 of `Italy1` is 32x128 at atlas (128,768),
yet faces claim a 64x48 crop at origin (64,0) - predicting atlas x 192-240, entirely
outside the entry. Scoring all four nibble-order combinations by `origin+size <= entry
size` gives fit rates of only **13-22%**; a correct reading would fit ~always.

Note the fit test is **biased toward libraries with large entries** and must not be used
alone to pick a library (`CustomA3`-family scored 94% partly because its entries are
64x192).

The renderer consumes per-vertex float `tu/tv` (`WVERTEX`, `WingsHAL.h`) and
`halRenderFaces()` receives only the sort list, so **the HAL computes the coordinates
itself**. `OBJHALX5.dll` has **no source in any available archive** - `rrobjpex`,
`ObjEdit`, `Select`, `VisualAI`, `mod_enabler2` and `Particle_Editor` were all checked.

### The checkerboard experiment (set up, not yet read)

`Italy_Obj/Tiger1_ChkTest.RRF` + `.RRI`, with `Texture/ChkTest.TLB` + `ChkTest_8.BMP`:
a real entry table whose atlas pixels are a labelled 32px grid (`A0`..`H127`). Loading it
in ObjEdit and reading the labels off a face gives the mapping directly, with no reliance
on the HAL source.

**Gotcha found on the first attempt**: ObjEdit does `chdir(maindir)` before resolving the
`.RRI`, so relative paths like `texture\ChkTest.TLB` resolve against **ObjEdit's own
folder**, not the model's. The test model loaded untextured (flat grey) for that reason.
Put the library where ObjEdit will look, or use an absolute path in the `.RRI` - real
files contain both styles (`texture\customa1.tlb` and
`D:\Games\Panzer Elite\Texture\CustomA14.TLB`).

## Process notes worth keeping

- **Run the unmodified baseline first** when a real tool rejects a generated file. Hours
  went into a PantherG crash hunt whose crashes were environmental - that model would not
  load in that ObjEdit setup even as a byte-identical copy of an untouched file.
- **A missing `.RRI` makes ObjEdit load a model with no textures at all** ("No RRI file
  found, No auto load of textures!"), and the renderer then dereferences texture pointers
  that were never populated.
- Test artifacts written into `Texture/` pollute auto-detect for **every** model. Clean up.


---

## UPDATE 2026-08-13: explicit corners are origin+size, not four positions

Two corrections to what is written above.

### 1. Explicit corners are the MAJORITY case, not a rarity

An earlier note in this project claimed "0/1490 faces have non-zero corners" from a
five-vehicle sample. Scanning the whole install instead: **5,198,380 of 7,437,702
textured faces (69.9%) carry explicit corners, across 928 models.** The all-zero fallback
is the minority path. The Italy Tiger, which drove the earlier investigation, happens to
be one of the all-zero models - which is why it looked like the normal case.

### 2. The four corner fields are a mix of ORIGIN and SIZE

`rrUsedSelection()` reads them as:

```c
StartX = uvFace->v3 & 0xFF;            SizeX = uvFace->v1 & 0xFF;
StartY = (uvFace->v1 & 0xFF00) >> 8;   SizeY = (uvFace->v3 & 0xFF00) >> 8;
// each incremented when non-zero
```

matching how `rrSetTexture()` writes them (`xStart = X-1`, `xSize = sx-1`). So `v1.x` is a
**size**, not a right-edge coordinate. This importer treated all four fields as literal
corner positions, which puts the crop in the wrong place on every face carrying real
corner data - i.e. on the 69.9% majority.

Fixed in v0.42.0. On a real Sherman (`M4a376HV.RRF`, 94% explicit-corner faces) the
turret went from largely magenta to properly camouflaged and the running gear gained real
detail.

### Still imperfect

Some hull faces on that Sherman still land on magenta. Magenta is the atlas's own filler
between packed entries (20.9% of `CustomA13`'s atlas), so those faces are still being
mapped outside their intended rectangle. The `+1`-when-non-zero convention is implemented;
what remains is likely a further detail of the same rect maths, or the interaction with
entries whose `posX/posY` place them elsewhere in the atlas.

The all-zero fallback (the Italy Tiger) is unchanged and still unexplained - see the
open section above.

---

## UPDATE 2026-08-13 (later): the crop origin was being read from the wrong bits

Settled by calling the real engine headlessly (`tools/headless_oracle`) rather than by
inference. This supersedes the "OPEN - how a face's texture coordinates are derived"
section above for the all-zero-corner case.

### The stored layout

A face's `textureOfset` is written by `rrSetTextureSelection()` as

```c
texture = rrTextLibPartIDHALStarts[i] | (orgY<<28) | (orgX<<24);
```

and read back by `rrGetSelection()` as

```c
xOfset = (textureOfset>>24)&0xf;
yOfset = (textureOfset>>28)&0xf;
```

so **in memory** the crop origin is at bits 24-27 (X) and 28-31 (Y), in 16px units.

> **Corrected 2026-12-28 (v0.62.0): the FILE is different.** On disk `textureOfset` bits 16-30 hold one number: the 16px tile it starts at, counted along the rows of the entry (`y * tiles_per_row + x`).
> The engine turns that into the form above when it loads the model (`rrSetTextOfsetToPointer`, Rrdwire.c). So the table below
> only shows that bits 24-30 are always 0 on disk, which is why that reading "fits". The caveat under it was right to be wary.

**Bit 31 is the "is textured" flag**, so only bits 28-30 actually carry Y. The engine's
own `>>28 & 0xf` swallows that flag and reports a bogus `yOfset` of 8 for every textured
face. Harmless inside ObjEdit; must not be copied.

### Where the old reading came from

`rrUsedSelection()`'s all-zero branch really does read `((TexInfo>>20)&0xf)*16`. But
`TexInfo` there is the **selection query word built by ObjEdit's UI**, not the face's
stored `textureOfset`. Two different packings; this project conflated them. The same
conflation made the v0.42.0 explicit-corner comment cite the wrong variant (the code was
right, because `_corner_xy()` already applies the `>>16`/`>>24` shift).

### Measured

On models with a real `.RRI` (so libraries resolve to the correct slot, not a merged
all-libraries dict), across 10,614 all-zero-corner faces:

| reading | crop lands inside its own entry | invents a non-zero origin |
|---|---|---|
| bits 24-27 X / 28-30 Y (correct) | **99.9%** | 0.0% |
| bits 16-23 (what the importer did) | 74.7% | **51.3%** |
| bits 24-31 raw, flag not masked | 28.1% | 100.0% |

Fixed in v0.43.0.

**Caveat, stated honestly:** on this sample the correct reading yields origin (0,0) for
every face, so it ties exactly with a hardcoded (0,0) and does **not** independently
prove the X nibble's position. What it does prove is that the old reading was fabricating
offsets on half of all faces. A model that genuinely uses a non-zero crop origin is still
wanted as a confirming case.

### Also corrected

The texture id decode was re-tested against the same ground truth. A 24-bit
`id = textureOfset & 0xFFFFFF` reading resolves only 13.6% of faces; the existing
bits 0-11 + slot bits 12-15 decode resolves 52.0%. **The existing decode stays.** Note
that its earlier "verified by round-tripping 115,613 faces with zero mismatches" evidence
showed only that decode/encode are inverses - reversibility, not correctness.

### Visually confirmed on the Italy Tiger

Rendered `Italy_Obj/Tiger1.RRF` from the same camera under both readings. **8.56% of
pixels differ, max channel delta 159** - and the difference is the whole point: the old
reading produced the smeared, vertically-streaked hull this project has been chasing,
while the new one resolves hatches, vision ports, weld seams, road-wheel detail and
proper camouflage mottling.

The mechanism is visible in the numbers. On this model the old reading invented a
non-zero origin on 1,263 of 4,785 faces (26%), with Y values of 32/64/160px. The
importer then clamps `start_y` to `sizeY - 1` and takes `crop_y = min(crop_h, sizeY -
start_y)`, so an origin past the entry's height collapses the crop to a **1-pixel-tall
strip** stretched over the whole face - exactly the streaking.

### Testing trap that produced a false negative first

Blender caches an addon as `scripts/addons/__pycache__/io_import_rrf.cpython-*.pyc`.
A/B-ing two variants by overwriting the `.py` between runs silently ran the **same stale
bytecode twice** and reported a perfect 0-pixel difference. Delete the `.pyc` between
runs, and treat "the change had literally zero effect" as a signal to check the cache
before believing it.

---

## UPDATE 2026-08-13: the colour key was failing on near-white art (v0.44.0)

Found by rendering `CustomA/Sdkfz184.RRF` side-on and comparing against ObjEdit's own
3D View of the same model. Every road wheel and drive sprocket sat on an opaque white
box that ObjEdit does not show.

**Cause: a colour-space mismatch, not a UV bug.** The key colour is compared against the
Image Texture node's `Color` output, which Blender delivers in **linear** space, but the
threshold was chosen for 0-255 sRGB artwork. PE key pixels are commonly *near*-white
rather than pure white - CustomA1's road-wheel entry 391 keys on `(250,250,250)`. In
sRGB that is 0.034 from white, comfortably inside the old 0.05 threshold; converted to
linear it is 0.9559, a distance of **0.0764 - outside it**. So the key silently did
nothing on exactly the art that needed it.

Threshold raised to **0.12**, which covers keys down to about sRGB 245 while staying far
from real paint (the lightest sand camo on this model is ~`(210,190,150)`, a linear
distance of ~0.93).

### What this model also settled

- **Sdkfz184 has 0 explicit-corner faces** - all 396 take the all-zero path, like the
  Italy Tiger. Explicit corners are common install-wide but absent from whole models.
- **All 396 faces sit in slot 0**, so only one library matters here.
- The **casemate roof really does tile**: 22 faces share texture id 9, every one a 16x16
  crop at origin (0,0) inside a 64x64 entry. They are *meant* to be identical, and
  ObjEdit's own render shows the same repeating grid. Not a bug - do not "fix" it.
- The only crop overflows (24 faces, 6.1%) are Track faces, whose 48x192 crop against a
  64x64 entry is deliberate tiling.
- Auto-detect flagged itself as **not confident** on `CustomA1.TLB` (CustomC1 scores 98%
  too). Worth remembering when judging any remaining colour difference on this model.

---

## SOLVED 2026-08-13: per-face texture ORIENTATION (v0.45.0)

User observation on `CustomA/Sdkfz184.RRF`, comparing Blender against ObjEdit's own
render: the casemate and the gun barrel are rotated 90 degrees. Rotating the all-zero
corner order by one step (v1 = top-left instead of top-right) makes **the casemate
perfect but breaks everything else** - the hull Balkenkreuz degrades into an unreadable
striped bar. So orientation is **per face**, not a global convention, and one piece is
still missing.

### What orientation is stored in

`rrRotateTexture()` (Rrdwire.c) rotates a face's texture purely by **permuting the vertex
indices** `v1 -> v2 -> v3 -> v4`, touching no UV value and no flag. So the face's vertex
order *is* the orientation.

### Ruled out

- **A global corner-order rotation.** All four were rendered; each fixes some faces and
  breaks others.
- **A materialInfo rotation flag.** `Object.h` defines only `MAT_SHADING_MASK` (bits
  0-1), `MAT_TEXTRUE_MASK` (bits 2-3, values NO=0 / NORMAL=8), `MAT_QUAD` (16),
  `MAT_TWOSIDE` (32). Bits 6-7 are **0 on all 396 faces**. `textureHalf` upper 16 is 0 on
  all 396.
- **(WRONG, see the correction of 2026-12-28 above: this is the right reading. Bit 31 had been left in the number.)**
  **textureOfset bits 16-31 as a linear tile index**, per rrSetTextureSelection()'s own
  commented-out original (`ofset/(sizeX>>4)`, `ofset%(sizeX>>4)`). Tried in both axis
  orders: **far worse** than origin (0,0) - road wheels and hull markings vanish. The
  engine comments it out as "error with chris tracks", so the shipped renderer does not
  use it either. The value is still parsed and carried in `face_crop_size[4]`, unused.

### The cause

`_recalculate_normals()` reverses the winding of any face whose normal disagreed with its
neighbours - **27 of 380 faces on Sdkfz184**, measured as reversals (0 were pure
rotations), concentrated in `Main_Gun`. The UV assignment then zipped the corner list onto
`poly.loop_indices` *positionally*, so a reversed loop received mirrored UVs. On striped
camo a mirror reads as a 90 degree rotation - precisely what was reported.

### The fix (v0.45.0)

Bind each corner to the **file's vertex index**, not to the loop's position:

```python
file_face = part.faces[poly.index]
corner_of_vertex = {vidx: xy for vidx, xy in zip(file_face, corners)}
for loop_index in poly.loop_indices:
    lx, ly = corner_of_vertex[mesh.loops[loop_index].vertex_index]
```

This is correct by construction rather than by luck: PE stores orientation *in* the vertex
order, so corner i belongs to file vertex i permanently, whatever Blender later does to
the winding. Faces that repeat a vertex index fall back to positional order.

Changed 6.05% of pixels on Sdkfz184: the gun barrel gained its camo banding instead of a
smooth lengthwise gradient, and the casemate stripes took on the organic wavy shape
ObjEdit shows. On the Italy Tiger the turret's red tactical number renders as a readable
**212** where it was previously a garbled smear - the signature of an un-mirrored texture.
No change in resolution rates (Tiger 4785/0 unresolved, Sherman 885/0).

### Follow-on: the all-zero corner order is MIRRORED (v0.46.0)

v0.45.0 fixed the per-face winding, but everything was still mirrored *globally* - the
earlier probe rendered four rotations and never a reflection, so a mirror could not have
been spotted by it.

Caught by the user off a detail no aggregate test would have surfaced: the **baked-in
shadow on the road wheels**. ObjEdit puts it at 4 o'clock; the importer put it at 8.
A 4 o'clock shadow reflected left-right lands at 8 - a rotation cannot do that.

Confirmed independently on the Italy Tiger's turret number, which reads a clean **414**
mirrored and reversed un-mirrored. Both flipped together, so it is one global convention,
not a per-face flag.

The all-zero order is therefore `v1 = top-LEFT, v2 = top-right, v3 = bottom-right,
v4 = bottom-left` - the horizontal mirror of the explicit-corner order, where
`rrSetTexture()` pins `v1 = top-RIGHT`. That is not an inconsistency to "fix": the
all-zero path stores no corners, so its default lives in `OBJHALX5.dll` (no source) and
had to be measured.

**Not yet verified for the explicit-corner path.** Both models used here are 100%
all-zero faces, so neither exercises it. The Sherman (`M4a376HV.RRF`, 94% explicit) is
the model to check next.

### Still open: the EXPLICIT-corner path, and a warning about the test corpus

`Normandy_Obj/M4a376HV_working.RRF` (8,602 faces, 100% explicit) renders with large
magenta areas - magenta being the atlas's own filler between packed entries, so those
faces sample outside their intended rectangle. Measured: **68.4% of explicit crops
overflow their entry** (TigerE_1: 79%).

Tried and rejected: reading the explicit X as an **atlas-absolute** coordinate instead of
an offset within the entry. The numbers looked compelling - 100.0% of explicit rects fit
a 256-wide atlas on both models, against only 21-32% fitting entry-relative, and the field
is a byte so it cannot be absolute in Y (the atlas is 4096 tall). Rendering it improved
the turret slightly and left the hull just as magenta. Reverted; verified 0 pixels differ
from the v0.46.0 baseline.

**Caveat on the corpus, from the user (2026-08-13): many `Panzer Elite Ostpak3` models are
broken in ObjEdit itself.** `CustomA/M4a376HV.RRF` loads there as flat untextured olive
drab - its library genuinely is not resolvable, which matches this project's own finding
that no library covers its slot 19 above 74%. So a bad render from that tree is NOT
evidence of an importer bug. Before chasing any future texture defect, confirm the model
actually renders correctly in ObjEdit first. Models sitting in the working ObjEdit folder
(`OE_2`: ShermanIII, Firefly, M4A2L, the `Tiger1 PE` folder) are the trustworthy corpus;
`CustomA/Sdkfz184.RRF` is confirmed-good in ObjEdit and is the reference model for the
all-zero path.

---

## MAJOR 2026-08-13: real PE content contains NO explicit-corner faces at all

The user's idea - test against michaelY's **Torch** mod, since he did only artwork and
left the 3D models untouched - settled the corpus question outright.

Scanned the whole `K:\Panzer Elite` install (Torch applied, plus the MvR and FMMY mods):

| | |
|---|---|
| .RRF files | **1,971** |
| textured faces | **277,230** |
| explicit-corner | **0.0%** |
| all-zero | **100.0%** |

Not one explicit-corner face in an entire real, shipped, playable install. Every model in
the working `OE_2` ObjEdit folder is likewise 100% all-zero, as are the two models
confirmed good in ObjEdit (`Sdkfz184`, Italy `Tiger1`).

**This retires the "69.9% of faces are explicit" figure.** That number came solely from
the `Panzer Elite Ostpak3` tree, which the user confirms is full of models broken in
ObjEdit itself. Explicit corners are the *newer* scheme - `rrSetTexture()` notes "now
sending full pixel location, not 16 chunk blocks" - written by later PEx ObjEdit builds,
and in practice they appear only on half-finished Ostpak3 models.

### Consequences

- **The all-zero path is THE path.** It is what every verifiable model uses, and it is the
  one fixed in v0.43.0 / v0.45.0 / v0.46.0.
- **The explicit path drops from "the big remaining gap" to a low-priority edge case.** It
  still matters for anything freshly edited in PEx ObjEdit 1.05, but there is currently no
  known-good explicit model anywhere to validate against - every one found is broken in
  ObjEdit too. Do not spend effort there without one.
- **`K:\Panzer Elite` is now the trustworthy corpus**, not `Panzer Elite Ostpak3`.

### Still to check on the good corpus

Library auto-detect remains the weak link, not the rect maths: `K:\Panzer Elite\
Normandy_Obj\M4a3.RRF` renders wrong, and auto-detect openly reports it is guessing
(picked `Italy5.TLB`; `Desert4.TLB` scores 98%). Wrong library, right geometry. Resolving
libraries reliably - ideally from the game's own data rather than by id-overlap scoring -
is the next real target.

---

## UV TEST PATTERN (2026-08-13) - built, and what it proved

`K:\uvtest\` holds `Psw222.RRF` + `.RRI` pointing at `UvTest.tlb`, whose atlas is a
labelled **8 x 128 grid of 32px cells**, each printed with its own `column,row`. The
entry table is a straight copy of Normandy1, so every face samples exactly where it always
did - the artwork just makes that readable. `UvTest.tlb` + `UvTest_8.bmp` are also in
`OE_2\Texture\` so ObjEdit can load them (it only ever reads its own folder).

This is a permanent diagnostic: point any model's `.RRI` at that library and every face
announces which atlas cell it uses, in Blender and ObjEdit alike.

### PROVED: per-face mirroring is authored, not a bug

Measured on Psw222: **29 faces wind positive, 112 negative** - genuinely mixed, so some
faces are mirrored relative to others. (An earlier claim that reversed labels were merely
"the far flank of a symmetric model" was wrong, and the user caught it: a `7,49` cell
reads backwards on the same flank where others read correctly.)

**The user confirmed those same cells read backwards in ObjEdit too.** So the importer
reproduces the engine exactly; the artist mapped those faces with reversed winding.
Nothing to fix - and it is independent confirmation of the v0.45 winding fix and the
v0.46 mirrored corner order, this time against the real tool rather than inference.

Note `Turret` is all-negative and `Turret_MG` all-positive, which looks like authoring
convention rather than damage.

### OPEN: cell SCALE differs between Blender and ObjEdit

User observation, not yet investigated: the grid cells do not come out the same size in
the two tools. Orientation and position agree; the **scale** does not. That points at the
crop SIZE - `materialInfo` bits 8-15, `((nibble)+1)*16` - or at how the crop is fitted to
the face, rather than at anything to do with winding or origin.

**Next session starts here.** The test pattern makes it directly measurable: pick one face,
read which cells it spans in each tool, and the ratio gives the answer. Do not theorise
first - five consecutive hypotheses were wrong today before measuring settled things.

### Test-pattern gotcha: never use near-white in it

The first build drew its cell labels in `(250,250,250)`. That is exactly what the importer's
colour key treats as transparent, so the labels were **keyed out** and rendered as holes
rather than text - a self-inflicted flaw in the very tool meant to reveal flaws. Caught by
the user ("white is transparent so choose black").

The palette now has no near-white entry at all: labels are `(15,15,15)`, borders
`(70,70,70)`, and the filler greys are capped at 200 so they cannot drift into the key.
Verified: the closest grey sits 0.743 from white in linear space, far outside the 0.12
threshold.

Builder script: `tools/uvtest/make_uvtest.py`.

### FIXED v0.51.0: the UV rect was one pixel short

Chasing the cell-scale mismatch by elimination rather than theory:

- **crop size formula** - identical to the engine's
  (`(((materialInfo & 0x0F00) >> 8) + 1) * 16` vs `FSizeX` in `rrUsedSelection`);
- **clamping to the entry** - the importer clamps and the engine does not, but on Psw222
  **0 of 137 faces** actually exceed their entry, so it never fires.

That left how the rect becomes UVs:

```
engine:    FStartX .. FStartX + FSizeX          spans FSizeX pixels
importer:  x0 = start_x, x1 = start_x + crop_x - 1   spans crop_x - 1
```

**One pixel short on every face.** The resulting scale error is `(crop-1)/crop` - 3% on a
32px crop but **6.25% on a 16px one**, and 66 of Psw222's 137 faces use 16x16. An error
that varies with crop size is exactly what "the cells are not the same scale" looks like
against a fixed 32px test grid.

Fixed by spanning the full crop (`x1 = start_x + crop_x`). Changed 2.90% of pixels on the
test render; 137 faces, 0 unresolved, no regression.

Found only because the labelled UV pattern made the discrepancy visible - eyeballing
camouflage would never have surfaced a 6% scale error.

#### Residual scale error after v0.51.0 - NEXT STEP

User verdict on v0.51.0: "better, not perfect". So the one-pixel span was a real error but
not the whole of it.

**Do not guess at the remainder.** Candidates, none yet tested:

1. **Half-texel offset.** UVs are computed as `u = atlas_x / ATLAS_WIDTH` with the texture
   node on `Closest`. If the engine samples texel CENTRES, every rect needs a +0.5 px
   shift; if edges, it does not. A half-texel on a 16px crop is ~3%.
2. **Entry origin granularity.** `posX`/`posY` are in 16px tiles and multiplied up. If the
   engine adds a sub-tile offset the entry table also carries (`cutX`/`cutY` are read but
   currently unused by the importer), origins would be slightly off.
3. **ObjEdit's own viewport scaling** - the comparison baseline may not be pixel-exact.

**The measurement that settles it**, using the labelled grid: pick ONE face in ObjEdit,
note the exact cell labels at its left/right and top/bottom edges (e.g. "spans 1,44 to
2,45"), then read the same face's UV bounds out of Blender. The two rectangles in atlas
pixels give the residual offset and scale directly - no theorising required.

**Candidate 2 already RULED OUT.** `cutX`/`cutY` are non-zero on 228 of the test
library's 235 entries, but their values (48, 96, 128, 256, 464 ...) exceed the 256px atlas
width and bear no relation to the entry's `posX`/`posY`. Example: id 1 sits at atlas tile
(0,0) yet carries `cut=(48,0)`. They record where the entry was cut from in the ARTIST'S
ORIGINAL SOURCE IMAGE - provenance, not an atlas offset. Correctly ignored by the
importer; not the residual error.

That leaves the **half-texel convention** as the leading candidate, and ObjEdit's own
viewport scaling as the thing to rule out before trusting the comparison at all.

### SOLVED v0.52.0: flat-colour faces were riding on the atlas material

User spotted the whole texture appearing on a single gun-barrel face. Dumping the actual
UVs for `Psw222` / `Main_Gun` in atlas pixels:

```
face 0-3   x 240..256   y 1632..1648    16x16   <- exactly the file's crop
face 4-6   x 128..160   y 1632..1648    32x16   <- exactly the file's crop
face 7     x   0..256   y    0..4096            <- THE ENTIRE ATLAS
```

**Faces 0-6 are pixel-perfect**, which is a strong independent check on the crop maths
after v0.51.0. Face 7 is the outlier: its texture id **1144 is absent from the named
library**, so it resolves through the v0.50.0 fallback - and that path produces a rect
spanning the whole atlas instead of the fallback entry's own rectangle.

Look at `build_blender_objects`:

```python
if crop:
    crop_w, crop_h, start_x, start_y = crop[:4]
else:
    crop_w, crop_h, start_x, start_y = sizeX, sizeY, 0, 0   # <- defaults
```

When the entry comes from a fallback library, `posX/posY/sizeX/sizeY` are not being taken
from THAT library's entry for the id, so the rect degenerates to the full atlas.

**Why this matters beyond one face:** every model reported "0 unresolved" partly because
the fallback always finds *something*. Those faces are counted as resolved while being
mapped to the entire atlas - convincingly wrong rather than visibly unresolved, which is
the failure mode this project keeps having to relearn.

**The "fallback loses the entry" explanation above is NOT confirmed - and one probe
contradicts it.** Read this before touching the code:

```
resolve_texture_id(1144, {0: UvTest})  ->  (None, None)      # i.e. UNRESOLVED
```

If id 1144 is unresolved, `build_blender_objects` should take the else-branch, count it in
`unresolved_count` and assign the magenta PE_UNRESOLVED_TEXTURE material. But the import
reports **0 unresolved** and the face renders the whole atlas through the normal atlas
material. Both cannot be true, so at least one of these is wrong:

- `slot_to_parts` at import time holds more libraries than the .RRI names (the "inferred
  slot" or v0.50 id-fallback path may be adding some silently, without saying so in the
  report); or
- the face is skipped early (`tex_id is None` -> `continue`) and simply KEEPS Blender's
  default UVs, which span 0..1 = the whole atlas, while still carrying the atlas material.

The second would mean the bug is not in the fallback at all, but in **not neutralising
skipped faces** - they need zeroed UVs or a non-atlas material rather than being left at
defaults.

**Do this first, before any edit:** instrument `build_blender_objects` to print, for
Main_Gun face 7 specifically: `tex_id`, whether `corners` is None, the keys of
`slot_to_parts`, and what `resolve_texture_id` returns. That distinguishes the two cases
in one run. Do not fix by inference - v0.51.0 currently produces pixel-perfect UVs for
faces 0-6 and is worth not breaking.

Also worth auditing afterwards: how many faces install-wide currently take that path.

#### Resolution of the whole-atlas-UV bug (v0.52.0)

Neither candidate was right. The instrumented run settled it in one go:

```
face 7   mat=Psw222_UvTest_8_mat   unresolved=False   u 0.0000..1.0000  v 0.0000..1.0000
```

Not unresolved, not a fallback - **a FLAT-COLOUR face**. `textureOfset` bit 31 is clear
(`0x00005478` against face 6's `0x800000CA`), so the field holds a colour, not a texture
id. `build_blender_objects` skipped it with `continue`, which left it carrying material
slot 0 - the shared atlas - and Blender's default 0-1 UVs, sampling the ENTIRE 256x4096
atlas across one polygon.

**1,158 faces across the install (1.38%) were doing this**, none of them flagged: they were
not counted as unresolved, so every "0 unresolved" report was quietly optimistic.

Fixed by giving flat-colour faces their own `PE_FLAT_COLOR` material and collapsing their
UVs to (0,0), so they cannot sample the atlas at all. Decoding the actual PE colour out of
the low bits remains a separate job.

**Self-inflicted bug caught in the same run:** the first version appended the flat material
to the shared `mesh_materials` list inside the per-part loop, so a 5-part model accumulated
four duplicate `PE_FLAT_COLOR` slots. Building a per-mesh copy fixes it. Verified: the
material list is now `['<atlas>', 'PE_UNRESOLVED_TEXTURE', 'PE_FLAT_COLOR']` exactly.

Regression: M4a3 and PantherG both still 321 faces / 0 unresolved.

---

## v0.61.0: v1 is the crop's TOP-LEFT, not top-right

Settled by the per-face **F orientation test** (`tools/uvtest/orient_test.py`), which the
user suggested after checkerboards proved too noisy to judge. Each face gets an
asymmetric F, a red block at the crop origin and a green bar on the top edge - so a mirror
or rotation is unmistakable rather than inferred.

ObjEdit drew the F **upright and readable**; this add-on drew the same face's F
**backwards**. ObjEdit reads the real file, so the file was right and the add-on's reading
was mirrored.

The corner roles had come from `rrSetTexture()`'s write order, which pins v1 to the
top-RIGHT. That is how the *editor* packs the fields; `OBJHALX5.dll`, which actually draws
them, has no source and assigns v1 to the top-LEFT. Both places this add-on assigns corners
now match the engine:

```
v1 = top-left    v2 = top-right    v3 = bottom-right    textureHalf = bottom-left
```

**Why this took so long to see.** Every earlier check compared the add-on against itself -
bounding boxes (which a mirror passes identically), then per-vertex corners (which agreed
because reader and writer shared the same wrong convention). A mirror is invisible to any
self-consistent test. It took an asymmetric glyph rendered by the real tool.

**The general lesson, third time this session:** a self-consistent check proves nothing.
Orientation in particular needs an asymmetric marker and an external renderer.
