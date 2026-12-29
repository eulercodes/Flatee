# Changelog

## 0.12.0
- viewer: pieces now assemble in two stages. First every piece moves as a rigid flat piece (rotation by slerp, scale from sheet to real size) to the pose that fits its 3D patch, then it bends into shape; before, every vertex slid in a straight line. The motion code is a separate module (`flatee/viewer/motion.js`) checked with node: start and end are exact and stage one is rigid to 1e-14

## 0.11.1
- fix: `flatee apply` re-smoothed every cut line and re-ran the repair pass on each call, so applying an empty plan changed the pattern (on one CI platform it pushed a piece from 1.2483 to 1.2521 stretch, over the 1.25 limit). Now `apply` does exactly what the plan says: an empty plan or a merge leaves all geometry untouched, a split smooths only the cut it adds, and rule repair happens only with `--autofix`
- tests: an empty plan reproduces the pattern bit for bit (with and without mirror), and a merge leaves every other panel untouched

## 0.11.0
- `flatee view pattern.json`: serves the viewer that now ships inside the package on 127.0.0.1 and opens the browser; nothing is uploaded and nothing outside the viewer folder is served (the viewer moved from `viewer/` to `flatee/viewer/`)
- the wheel and sdist were checked with twine and installed into a clean environment, where the whole workflow runs (mirror, fabric presets, SVG, PDF, DXF, nesting, viewer server)
- CI gains a `package` job doing exactly that; the release workflow builds the distributions once and can publish them to PyPI with trusted publishing (off until `PUBLISH_TO_PYPI` is set, see docs/GITHUB_SETUP.md)

## 0.10.1
- mirror plane offset is now the area-weighted centre of the surface instead of the bounding-box centre, which could wobble by hundredths of a millimetre with a single extreme vertex (visible on CI as a slightly different plane)
- test fix: the twin check compared two sorted point lists row by row, so rounding to 3 decimals could reorder tied rows on some platforms; it now matches points by nearest neighbour

## 0.10.0
- mirror symmetry (`--mirror off|auto|x|y|z`, off by default): a symmetric model is cut on one half and rebuilt by reflection, so pieces come in exact left/right pairs with a centre seam; SVG and PDF print one piece of each pair marked "cut 2: one flipped over", DXF and nesting keep both; twins are shown with an apostrophe (`#3'`) and mirrored seams share their S number
- symmetry is measured against the surface rather than the vertices, so it does not depend on how the mesh was triangulated
- the sheet SVG, the parts folder and the PDF only contain the printed pieces; old `part_*.svg` files from an earlier run are removed
- tests no longer assume how many panels a platform produces (the macOS CI run exposed a test that did)

## 0.9.1
- every text file Flatee reads or writes now uses UTF-8 explicitly (Windows defaults to a different encoding)
- tests for paths with spaces and non-ASCII characters; the suite also passes on an older stack (numpy 1.26, scipy 1.11, shapely 2.0, trimesh 4.2)
- CI runs on Ubuntu, Windows and macOS with Python 3.10 and 3.12, 20 minute limit per job

## 0.9.0
- as-rigid-as-possible refinement of the flattening (`--flatten arap`, default): a piece that is slightly over the stretch limit is re-flattened to keep lengths close to 3D, which lowers stretch by about 5 to 15% so fewer cuts are needed. `--flatten lscm` keeps the conformal result only

## 0.8.0
- `flatee suggest`: tested fixes for problem panels. Every candidate split (six directions, five positions) and neighbour merge is applied for real and the pieces it creates are measured, so the agent picks from outcomes; candidates come as ready-to-use plan ops with a `resolves` flag and a score
- `flatee preview`: an image of the current cut (pieces coloured by stretch, rule breakers outlined, ids and sizes) as SVG, plus PNG when cairosvg is installed
- the agent skill uses both before writing a plan

## 0.7.2
- test fix: the viewer-editor round-trip test compared faces through a vertex lookup that only knew one copy of the duplicated seam vertices on tube-like pieces, so it measured 98.9% instead of 100% on CI. It now compares the pattern's own faces and judges each resulting piece by its majority side. No change to the program itself

## 0.7.1
- fix: the smoothed angle defect was rescaled by a ratio of two near-zero sums on open meshes, which could flip its sign or blow it up. Darts then picked the wrong tip (or none) depending on the mesh, which failed a test on CI. The rescale is gone and the dart search also tries several candidate tips, starting with the centre of the curved area
- dart tests now check the dart step directly on fixed meshes of several sizes instead of relying on what the full pipeline happens to choose

## 0.7.0
- darts (`--darts N`, on in the woven, leather and paper presets): a slit to the most curved vertex, sewn shut, to meet the stretch limit; recorded as a seam of the piece with itself (`kind: dart`) with notches and a `dart S#` label
- viewer editor: select pieces, draw split lines, merge, and download a `plan.json` that `flatee apply` understands (new split op `line3d`: a straight line on the flattened piece, so it also works on tube pieces and darts)
- viewer: colour pieces by distortion; `pattern.json` carries `face_stretch` per piece

## 0.6.0
- fabric presets `--fabric woven|knit|stretch|leather|paper`: stretch limit, seam allowance and mode in one option; explicit options still win
- DXF export (`--dxf`, optional extra `flatee[dxf]`) with layers CUT, STITCH, GRAIN, NOTCH, TEXT, TAB
- nesting on a fabric roll (`--nest-width MM`): `nest.svg`, optional `nested.dxf`, length in metres and yards, recorded in `meta.nesting`
- `flatee export --fabric ...` applies a preset's allowance and mode to an existing pattern

## 0.5.0
- tube-like pieces (sleeves, trunks, any piece with two open ends) are cut open along one seam and become a single panel that joins itself, instead of two half-tubes; the closing seam gets notches and labels like any other
- panel minimising pass: neighbouring panels are merged whenever the merged piece still obeys every rule (3 or 4 sides, stretch, minimum size). Switch off with `--no-minimize`
- angle defect is averaged over a few rings before the curvature budget is spent, so mesh noise no longer chops flat or developable areas into strips
- results on the built-in shapes: sphere 23 to 3 panels, capped tube 19 to 3, open tube 1, torso 30 to 3, lumpy sphere 16 to 3, all with 0 rule violations
- PDF tiling: a part wider than the planned sheet now widens the sheet (before, tiles for its far end could be missing); page planning picks the fewest pages first and only then the most compact layout
- validation reports a `foldover` violation when a flattened piece overlaps itself
- refine runs twice after the cut lines are smoothed so the last violations are repaired
- CI: one quick job (lint and tests), 10 minute limit


## 0.4.0
- crease-aware cutting (`--crease-deg 50`, `0` turns it off): growth never crosses a hard edge and curvature sitting on a crease no longer eats the panel budget, so caps, rims and plate borders become natural panel borders (a plain cylinder went from 16 panels with 8 rule violations to 6 with none)
- wider split search: six cut directions at five positions
- after the cut lines are smoothed, the full split-and-merge pass runs again on the smoothed geometry, so the rules hold on the final geometry
- `--regularize-iters N` (experimental, default 0): Delaunay edge flips plus tangential smoothing of the cutting mesh. It raised triangle quality but did not reduce panels or stretch, so it stays off

## 0.2.1
- guarantee at most 4 sides on every platform: a panel that still has more than 4 corners after splitting keeps its 4 strongest corners (`corners_capped` in pattern.json, counted in `meta.stats.capped_panels`). Fixes a CI failure caused by decimation differences between library versions.

## 0.2.0
- outer-skin extraction for thick or lined shells (`--skin auto|outer|all`)
- seam allowance, grain lines, matching notches and seam labels; glue tab mode
- size control: `--scale`, `--height`, `--width`, `--length`, `flatee size`, `flatee export` rescaling
- SVG export (whole sheet or one file per part) and PDF export with smart tiling, overview map, parts list and assembly guide
- area-weighted stretch, hole filling, repair-by-merge and post-smoothing rule check
- viewer draws cut lines, grain and notches

## 0.1.1
Rough-scan handling (intermediate smoothing stage: --work-faces, --smooth-iters), --up flag stored in pattern.json and read by the viewer, fix crash when splitting very small panels.

## 0.1.0
First release: surface extraction, curvature heatmap, decimation, 3/4-sided panel cutting, LSCM flattening,
pattern.json + SVG + heatmap export, rule validator, agent plan loop, web viewer.
