<p align="center"><img src="assets/banner.png" alt="Flatee" width="100%"></p>

<p align="center">
<a href="https://github.com/eulercodes/Flatee/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/eulercodes/Flatee/actions/workflows/ci.yml/badge.svg"></a>
<a href="https://eulercodes.github.io/Flatee/"><img alt="Viewer" src="https://img.shields.io/badge/viewer-live-1f5f8b"></a>
<a href="LICENSE"><img alt="MIT" src="https://img.shields.io/badge/license-MIT-d0482f"></a>
</p>

**Flatee** turns a 3D surface into flat garment pattern pieces. Every piece has **3 or 4 sides**, flat areas stay as
large as possible, curved areas are cut into several pieces, and nothing is narrower than **30 mm**.
It writes a `pattern.json` that the web viewer loads: see the flat pieces, then drag a slider to sew them into the 3D shape.

**Viewer:** https://eulercodes.github.io/Flatee/ (open your own `pattern.json`, or use the built-in demo)

## Install

```bash
pip install flatee            # from PyPI once published; or: pip install -e . from a clone
pip install "flatee[step]"    # optional: STEP/STP files
```

Formats: STL, OBJ, PLY, OFF, GLB/GLTF, 3MF, STEP/STP. Coordinates are read as millimetres; use `--unit-scale 1000` for metres.

## Use

```bash
flatee size model.stl --unit-scale 25.4 --up y        # read the model size, preview a scale
flatee run model.stl -o out/ --svg both --pdf          # algorithm, then SVG (sheet + parts) and tiled PDF
flatee validate out/pattern.json                       # check the rules
```

`out/` has `pattern.json` (viewer input), `pattern.svg` (whole sheet, 1:1), `parts/part_000.svg …` (one file per part),
`pattern.pdf`, `heatmap.ply`, `analysis.json`, `violations.json` and `state.npz`.

### Size
Sizes are read from the model (after `--unit-scale`) and printed. Change them with one of:

| option | meaning |
|---|---|
| `--scale 1.2` | uniform scale factor |
| `--height 600` | target size along the up axis, everything else follows |
| `--width 400` / `--length 250` | same for x / depth. Giving two or more targets scales each axis separately |

`--up y` tells Flatee the model is Y-up (default Z-up). Resize an existing pattern without re-running the algorithm:
`flatee export out/pattern.json --height 700 --pdf`.

### Seam allowance, grain, notches, tabs
- **Seam allowance** `--seam-allowance-mm 6` (default 6): solid black = cut line, dashed red = stitch line.
- **Grain** lines follow the model's up axis (`--grain-from up|x|y|z`) and run vertically on the sheet (`--grain-axis x` for horizontal).
- **Notches** match across every seam: 1, 2 or 3 ticks identify the seam, and each part carries `S12->#7` labels (seam 12, joins part 7).
- **Glue mode** `--mode glue --tab-width-mm 10`: tabs on one side of each seam instead of an allowance, labelled `glue S12`.

### Fabric presets, DXF and nesting
- `--fabric woven|knit|stretch|leather|paper` sets the stretch limit and the allowance for you (woven 1.08 and 10 mm, knit 1.25 and 6 mm, stretch 1.40, leather 1.06, paper 1.03 with glue tabs). Anything you pass explicitly wins, e.g. `--fabric woven --max-stretch 1.15`. A stricter material needs more panels.
- `--dxf` writes `pattern.dxf` (millimetres, y up) with layers `CUT`, `STITCH`, `GRAIN`, `NOTCH`, `TEXT`, `TAB`. Needs `pip install "flatee[dxf]"`.
- `--nest-width 1400` lays the parts on a roll of that width (grain along the length) and writes `nest.svg` (and `nested.dxf` with `--dxf`) plus the length needed in metres and yards, one of each part. It is a simple shelf layout, so treat the length as an upper bound: a hand-made marker usually packs tighter.

### Mirror symmetry
`--mirror auto` looks for a mirror plane (left/right, front/back or top/bottom); `--mirror x|y|z` insists on one. If the model is symmetric,
Flatee cuts **one half** and mirrors it, so every piece has an exact twin, the cut is cleaner, and only half the pieces are printed.
`pattern.json` keeps both (`mirror_of` marks a twin, `has_mirror` marks the printed one) so the viewer can assemble the whole garment.
SVG and PDF print one piece of each pair, marked **cut 2: one flipped over (mirror)**; the DXF and the fabric nesting include both,
because a cutter or a marker needs both. Twins are written with an apostrophe (`#3'`). Panels touching the mirror plane meet their twin in a
centre seam.

### Darts
`--darts N` lets each panel use up to N darts (a slit from the nearest edge to the most curved point, sewn shut) to meet the stretch limit instead of being split. Darts help where the curvature is concentrated (a bust, a shoulder point); evenly curved surfaces such as a sphere still need more panels. The woven, leather and paper presets turn darts on. A dart is a seam of the piece with itself, labelled `dart S12`, with notches on both sides.

### Viewer editor
Run `flatee view out/pattern.json` (it serves the viewer from the package on your own machine and opens the browser; nothing is uploaded),
or use the hosted viewer, then tick **Edit pieces**:
click a piece to select it (shift-click adds), drag across a selected piece to draw a split line, or press **Merge selected**.
**Download plan.json** and apply it to the `state.npz` written next to that `pattern.json`:

```bash
flatee apply out/state.npz plan.json --autofix -o out/
```
The viewer can also colour the pieces by curvature or by **distortion** (stretch per triangle).

### SVG and PDF
- `--svg sheet|parts|both|none`: the whole sheet at 1:1 (with a 100 mm check bar and a 50 x 30 mm box) or one SVG per part.
- `--pdf --paper A4|A3|A2|letter|WxH --orientation auto --overlap-mm 10 --margin-mm 10`: page 1 is the **overview map**
  (tile grid, page numbers, part ids, scale bar, model and garment sizes), then the **parts list** and the **assembly guide**
  (sewing/glue order, seam lengths, notch counts), then the tiled pages at 100 %. Smart tiling re-packs the parts for
  the fewest pages, skips empty tiles, prints registration marks, shaded overlap strips, neighbour page numbers and the part id on every page it appears on.

## How it works

1. **Surface only.** Duplicate and degenerate faces, tiny shells and enclosed shells are removed. For thick shells (armour, any piece with a lining) only the **outer skin** is kept: rays decide which side of the wall faces the outside, then the decision is smoothed over the surface. `--skin all` turns this off.
2. **Heatmap.** Per-vertex curvature score 0 to 1 from the Gaussian (angle defect) and mean (cotangent) curvature.
3. **Small parts.** Compact high-curvature clusters smaller than 30 mm are smoothed flat.
4. **Decimate.** Quadric decimation removes vertices in flat areas first.
5. **Cut.** Flat areas grow into big panels (crease-aware, with the angle defect averaged over a few rings); panels stop growing when they absorb too much curvature. Each panel is flattened (LSCM, refined with as-rigid-as-possible when it is over the stretch limit), and split until it is a disc, has 3 or 4 corners and low stretch. Tube-like pieces are cut open along one seam instead of being split in two. Panels under 30 mm join a neighbour, then a minimising pass merges neighbours whenever every rule still holds (`--no-minimize` to skip).
6. **Finish.** Grain alignment, seam allowance or glue tabs, matching notches and labels, shelf-packed sheet.
7. **Export.** JSON, SVG, PDF. See [docs/ALGORITHM.md](docs/ALGORITHM.md) and [docs/PATTERN_FORMAT.md](docs/PATTERN_FORMAT.md).

## AI agent skill

[`skills/flatee/SKILL.md`](skills/flatee/SKILL.md) lets an agent make the cutting decisions under the same rules:

```bash
flatee analyze model.stl -o work/          # cut it automatically, save state.npz and analysis.json
flatee preview work/state.npz              # picture of the current cut (SVG, plus PNG with cairosvg) for the agent to look at
flatee suggest work/state.npz              # tested fixes: every candidate split or merge is applied and measured
# the agent picks candidates, writes plan.json (merge / split ops)
flatee apply work/state.npz plan.json --autofix -o work/
```
`apply` does exactly what the plan says (a split also smooths its own new cut); `--autofix` additionally repairs rule violations afterwards.
`suggest` writes `suggestions.json`: for each problem panel the best few candidates with the pieces they would create
(sides, width, stretch, remaining issues), whether they fully resolve the problem, and a score (lower is better).
The op in each candidate can be copied into the plan unchanged.

## Parameters

`--target-faces 3500 --ref-radius-mm 100 --min-size-mm 30 --max-stretch 1.25 --curv-budget 0.6 --corner-deg 65 --crease-deg 50 --min-feature-mm 30`
(`flatee run --help` lists all.)

Rough or scanned surfaces: raise `--smooth-iters` (e.g. 150) and lower `--ref-radius-mm` (e.g. 60). Set `--up y` for Y-up models so the viewer opens them upright.

## Limits

Fabric is treated as isotropic and non-stretching. Outer-skin detection uses ray casting (install `flatee[fast]` for embree speed on big meshes).
STEP is tessellated by the optional `cascadio` package. See [CHANGELOG](CHANGELOG.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). MIT © Ehsan Asgharzadeh.
