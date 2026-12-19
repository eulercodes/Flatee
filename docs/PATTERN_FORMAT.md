# pattern.json (format `flatee.pattern`, version 1)

Schema: [`schema/pattern.schema.json`](../schema/pattern.schema.json). Units are millimetres.

- `sheet`: width/height of the packed cutting sheet.
- `panels[]`: `positions3d` (xyz triples, assembled), `uv` (xy pairs on the sheet, y down, outside of fabric up),
  `faces` (index triples), `curvature` (0..1 per vertex), `boundary` (ordered outline), `corners` (indices into `boundary`),
  plus `sides`, `area_mm2`, `width_mm`, `stretch_p95`.
- `seams[]`: `{a, b, edges: [[a_v0, a_v1, b_v0, b_v1], ...]}` the same 3D edge in both panels.

The viewer interpolates each vertex from `uv` to `positions3d` with the slider.

## Added in 0.2.0 (finishing)
Per panel, in sheet coordinates (mm): `outline` (stitch line polygon), `cut` (outline plus allowance, or plus tabs), `tabs`
(`{seam, other, poly}` in glue mode), `notches` (`{seam, a, b}` segments), `labels` (`{text, at, size}`), `grain` (two points),
`label_at`, `size_mm` (`finished` and `cut` bounding boxes), `boundary_len_mm`. Per seam: `id` (S number) and `notch_count`.
`meta.size` holds `source_mm`, `scale`, `final_mm` and the axis names, `meta.finish` the finishing options.

## Added in 0.10.0 (mirror symmetry)
`meta.mirror` is `null` or `{axis, offset, error, half_panels}`. Panels `0..half_panels-1` are cut; panel `k + half_panels` is the exact
mirror image of panel `k` and carries `mirror_of: k`; the printed panel carries `has_mirror: true`. A mirrored seam has the same `id` (S number)
as the seam it mirrors. `sheet.print_width` and `sheet.print_height` bound the printed pieces (twins are laid out below).
