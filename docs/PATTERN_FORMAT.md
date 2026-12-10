# pattern.json (format `flatee.pattern`, version 1)

Schema: [`schema/pattern.schema.json`](../schema/pattern.schema.json). Units are millimetres.

- `sheet`: width/height of the packed cutting sheet.
- `panels[]`: `positions3d` (xyz triples, assembled), `uv` (xy pairs on the sheet, y down, outside of fabric up),
  `faces` (index triples), `curvature` (0..1 per vertex), `boundary` (ordered outline), `corners` (indices into `boundary`),
  plus `sides`, `area_mm2`, `width_mm`, `stretch_p95`.
- `seams[]`: `{a, b, edges: [[a_v0, a_v1, b_v0, b_v1], ...]}` the same 3D edge in both panels.

The viewer interpolates each vertex from `uv` to `positions3d` with the slider.
