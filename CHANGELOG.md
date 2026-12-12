# Changelog

Format: [Keep a Changelog](https://keepachangelog.com), versions follow [docs/VERSIONING.md](docs/VERSIONING.md).

## 0.4.0
### Added
- `--regularize-iters N` (experimental, default 0): Delaunay edge flips plus tangential smoothing of the cutting mesh. It raised triangle quality (median 0.72 to 0.94, worst 10% 0.36 to 0.82) but did not reduce panels or stretch on the benchmark (panel counts rose on four of five shapes), so it stays off
### Changed
- split search tries six cut directions at five positions (was two directions at three positions)
- after the cut lines are smoothed, the full split-and-merge pass runs again on the smoothed geometry (was merge only), so rules hold on the final geometry
### Results (vs 0.3.0, benchmarks/baseline.json)
- scanned chest: rule violations 2 to 0, worst stretch 1.42 to 1.24 (56 to 67 panels)
- torso, sphere, cylinder, lumpy sphere, lined shell: unchanged

## 0.3.0
### Added
- crease-aware cutting (`--crease-deg 50`, `0` turns it off): growth never crosses a hard edge and curvature sitting on a crease no longer eats the panel budget, so caps, rims and plate borders become natural panel borders
- `tools/benchmark.py` and `benchmarks/` (fixed shape set, comparison against a baseline, non-zero exit on regressions)
- `tools/bump_version.py`, `docs/VERSIONING.md`, `docs/ROADMAP.md`
- viewer warns when a pattern file has a newer format version than it understands
### Changed
- version is defined once, in `flatee/__init__.py`
### Results (benchmarks/baseline.json vs 0.2.1)
- cylinder: 16 panels and 8 rule violations became 6 panels and 0
- scanned chest: rule violations 5 to 2, worst stretch 1.55 to 1.42 (more, smaller panels: 38 to 56)
- torso, sphere, lumpy sphere and lined shell unchanged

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
