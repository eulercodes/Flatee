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
pip install flatee            # or: pip install -e . from a clone
pip install "flatee[step]"    # optional: STEP/STP files
```

Formats: STL, OBJ, PLY, OFF, GLB/GLTF, 3MF, STEP/STP. Coordinates are read as millimetres; use `--unit-scale 1000` for metres.

## Use

```bash
flatee run model.stl -o out/        # full automatic run
flatee validate out/pattern.json    # check the rules
```

`out/` contains `pattern.json` (viewer input), `pattern.svg` (flat sheet), `heatmap.ply` (curvature colours),
`analysis.json`, `violations.json` and `state.npz`.

## How it works

1. **Surface only.** Duplicate and degenerate faces, tiny shells and shells enclosed by another shell (the "guts") are removed.
2. **Heatmap.** Per-vertex curvature score 0 to 1 from the Gaussian (angle defect) and mean (cotangent) curvature.
3. **Small parts.** Compact high-curvature clusters smaller than 30 mm are smoothed flat.
4. **Decimate.** Quadric decimation removes vertices in flat areas first.
5. **Cut.** Flat areas grow into big panels; panels stop growing when they absorb too much curvature. Each panel is flattened (LSCM), and split until it is a disc, has 3 or 4 corners and low stretch. Panels under 30 mm join a neighbour.
6. **Export.** Panels are packed onto a sheet and written with seams. See [docs/ALGORITHM.md](docs/ALGORITHM.md) and [docs/PATTERN_FORMAT.md](docs/PATTERN_FORMAT.md).

## AI agent skill

[`skills/flatee/SKILL.md`](skills/flatee/SKILL.md) lets an agent make the cutting decisions under the same rules:
`flatee analyze` → agent writes `plan.json` (merge/split ops) → `flatee apply` → repeat until `violations.json` is empty.

## Parameters

`--target-faces 3500 --ref-radius-mm 100 --min-size-mm 30 --max-stretch 1.25 --curv-budget 0.6 --corner-deg 65 --min-feature-mm 30`
(`flatee run --help` lists all.)

Rough or scanned surfaces: raise `--smooth-iters` (e.g. 150) and lower `--ref-radius-mm` (e.g. 60). Set `--up y` for Y-up models so the viewer opens them upright.

## Limits

Fabric is treated as isotropic and non-stretching; seam allowance, grain lines and notches are not added yet.
STEP is tessellated by the optional `cascadio` package. See [CHANGELOG](CHANGELOG.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). MIT © Ehsan Asgharzadeh.
