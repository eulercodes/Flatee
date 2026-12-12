# Roadmap

Each milestone is one minor version. Scope is a promise to measure, not to finish: every item must improve
`tools/benchmark.py` (or add a case to it) before it ships.

| Version | Theme | Scope | Done when |
|---|---|---|---|
| **0.3.0** | Cleaner cuts | benchmark harness, crease-aware cutting, versioning tools | cylinder passes with 0 violations. **Released** |
| **0.4.0** | Mesh quality and repair | wider split search, rules re-checked after smoothing, opt-in mesh regularization (measured: no gain, stays off) | chest scan passes all rules. **Released** |
| 0.5.0 | Fewer panels | open tubes with one self-seam (sleeves, trunks), seam-length-aware split search, optional symmetry (mirror one half), darts as an alternative to extra panels | fewer panels than 0.4.0 on torso, sphere and chest at the same limits |
| 0.6.0 | Viewer editor | click to split or merge, export a `plan.json`, distortion overlay, per-piece assembly motion, headless browser tests | an edit made in the viewer reproduces through `flatee apply` |
| 0.7.0 | Fabric | fabric profiles (woven, knit, leather: stretch limits and grain tolerance), ARAP flattening option, per-seam allowance types | stretch limit comes from the profile, knit patterns validate with negative ease |
| 0.8.0 | Production | DXF/PLT export, nesting on fabric width with yardage, SVG layers and ids | nested sheet fits a given fabric width, DXF opens in common CAD |
| 0.9.0 | Agent v2 | render-and-look step for the agent, `flatee suggest-split`, evaluation set with expected pass/fail | agent beats autofix on the evaluation set |
| 1.0.0 | Stable | pattern format v1 frozen, docs site on Pages, PyPI release, Windows/macOS/Linux CI with version matrix | 30 days without a breaking change |

## Known gaps (from testing)
- scanned chest passes the rules but with 67 panels: too many (goal of 0.5.0)
- better triangles alone did not give better cuts: the cost model (curvature budget) decides panel count
- panels are cut on a quadric-decimated mesh: skinny triangles cause jagged borders
- outer-skin detection relies on ray casting and has no manual override
- tubes are cut into two half-tubes instead of one panel with a seam
- viewer is only syntax-checked in CI
