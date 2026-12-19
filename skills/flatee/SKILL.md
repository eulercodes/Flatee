---
name: flatee
description: Cut a 3D model (STL, OBJ, PLY, OFF, GLB/GLTF, 3MF, STEP) into flat 3- or 4-sided garment pattern pieces and produce the pattern.json that the Flatee viewer loads. Use when the user wants to flatten a 3D surface into sewable 2D panels, decide where the cuts go, or fix panels that break the rules.
---

# Flatee: AI-judged cutting

You drive the `flatee` command line tool. The tool does the geometry (surface extraction, curvature
heatmap, decimation, flattening, measuring). You make the judgement calls about **where the cuts go**,
inside the rules below. Never edit `pattern.json` by hand.

## Rules (the same ones `flatee validate` enforces)

1. Every panel has **3 or 4 sides**. Sides may be curved; what counts is the number of corners.
2. **Flat or developable areas** (low curvature score) become the **largest panels possible**.
3. **Doubly curved areas** (high curvature score) are cut into **several panels**, never one big one.
4. No panel is narrower than **30 mm** (`min_size_mm`). A smaller piece must be merged into a neighbour.
5. Every panel is a disc and flattens with p95 stretch **at most 1.25**.
6. Neighbouring panels share an identical 3D edge (the seam). The tool guarantees this; do not break it.

## Workflow

1. Install if needed: `pip install flatee` (STEP files: `pip install "flatee[step]"`).
2. Prepare and auto-cut: `flatee analyze model.stl -o work/`
   If the model is not in millimetres add `--unit-scale 1000` (metres) or `--unit-scale 25.4` (inches). Check sizes first with
   `flatee size model.stl [--unit-scale ...] [--up y]` and set the wanted size with `--scale`, `--height`, `--width` or `--length`.
   Pick the material with `--fabric woven|knit|stretch|leather|paper` (sets the stretch limit and allowance).
   If the garment is left/right symmetric add `--mirror auto`: only half is cut and mirrored (ids with an apostrophe
   are the mirror twins; edit the primary ids only, the twins follow).
   Thick or lined shells are reduced to their outer skin automatically (`--skin all` to keep everything).
3. Read `work/analysis.json`. It lists every panel with `area_mm2`, `width_mm`, `sides`, `stretch_p95`,
   `mean_curvature`, `centroid`, `bbox_min/max`, `neighbours` (id: shared border length in mm) and `issues`.
   Also read `work/violations.json`.
4. Look at `flatee preview work/state.npz` (pieces coloured by stretch, red outline = breaks a rule) and run
   `flatee suggest work/state.npz`. For every problem panel it lists tested candidates: each one has been applied and
   measured, so `result` is what you will really get (`resolves: true` means no issue is left in the new pieces; lower
   `score` is better). Prefer a resolving candidate with the fewest panels; copy its `op` into the plan unchanged.
   Decide the rest with the judgement guide below. Write `plan.json`:

```json
{
  "params": { "min_size_mm": 30 },
  "ops": [
    { "op": "merge", "panels": [3, 7] },
    { "op": "split", "panel": 12, "axis": "major", "at": 0.5 },
    { "op": "split", "panel": 5, "axis": [1, 0, 0], "at": 0.4 }
  ]
}
```

   `merge` joins panels (they must touch). A person can also draw splits in the viewer editor; those arrive as
   `{"op":"split","panel":5,"line3d":[[x,y,z],[x,y,z]]}` (a straight line on the flat piece) and are applied the same way. `split` cuts with a plane perpendicular to `axis`
   (`major`, `mid`, `minor`, `x`, `y`, `z` or a vector) at fraction `at` of the panel's extent.
5. Apply: `flatee apply work/state.npz plan.json -o work/` (add `--autofix` to let the tool repair
   leftover rule violations after your edits).
6. Read the new `violations.json` and `analysis.json`. Repeat steps 4 to 5 until `violations.json` is
   `[]`. Stop after 6 rounds and report what is still open.
7. Export for the maker: `flatee export work/pattern.json -o work/ --svg both --pdf --paper A4` (add `--mode glue` for
   paper or card models, `--dxf` for cutters, `--nest-width MM` for a fabric-length estimate, `--seam-allowance-mm` to change the allowance, `--scale` or `--height` to resize). The PDF holds the overview
   map, parts list, assembly guide and 1:1 tiled pages.
8. Hand over `work/pattern.json` (viewer input), `pattern.svg`, `parts/`, `pattern.pdf`, `heatmap.ply`. Tell the user to
   check the 100 mm bar after printing and to open the viewer and drag the slider.

## Judgement guide

- Prefer cuts that run where garments are cut: along the centre line, the sides, the shoulders, and
  around the waist or bust, rather than random diagonals. Use `axis` along the model's long axis
  (`major`) to split tubes lengthwise, and across it (`minor`) to add a waist or hem seam.
- Put seams on **high curvature** ridges and keep **flat faces whole**. Do not split a panel with
  `mean_curvature` below about 0.15 unless it breaks a rule.
- Fewer panels is better. Merge a panel only if the result still passes: sides ≤ 4, stretch ≤ 1.25.
- For `too_many_corners` split across the narrowest part. For `stretch_too_high` split along the
  direction of strongest curvature. For `not_a_disc` split with `axis` = `minor` first.
- Panels under 30 mm wide: merge into the neighbour with the longest shared border.
- For a bump of concentrated curvature (bust, shoulder point) try `--darts 2` before adding panels.
- Do not change the rules to make a model pass. Only raise `max_stretch` if the user asks, and say so.

## Finishing rules

- Seam allowance 6 mm on every cut line (sew mode) or 10 mm glue tabs (glue mode). Grain runs along the model's up axis.
- Notches are generated automatically and match across each seam: do not move them. Splits and merges change seam numbers, so
  re-read `analysis.json` after every `apply`.
- Never print or hand over a pattern whose `violations.json` is not `[]` without saying exactly which rules are broken.

## Report back

State panel count, the sides histogram, worst stretch, any remaining violations and what you changed.
