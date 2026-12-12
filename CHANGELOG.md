# Changelog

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
