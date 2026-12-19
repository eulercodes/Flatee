# Algorithm

| Stage | Module | What happens |
|---|---|---|
| Load | `prep.load_mesh` | any supported format to one triangle mesh in mm |
| Mirror | `mirror` | the 95th percentile distance from surface points reflected through a plane to the surface (not to vertices, so triangulation does not matter) must be under 1.2% of the diagonal; the mesh is clipped exactly on the plane, one half is cut, and the full mesh is rebuilt by reflection with shared plane vertices, so centre seams are found like any other seam |
| Surface only | `prep.surface_only`, `prep.outer_skin` | dedupe/degenerate removal, tiny and enclosed shells dropped (winding number). Thick shells: each face gets an escape score (share of rays in a cone around its normal that reach infinity) compared with the face on the other side of the wall; the evidence is diffused over the surface with the rim cut away, so each skin is decided as a whole |
| Heatmap | `curvature.curvature` | `score = clip(R·(√|K| + 0.25·H), 0, 1)`, R = `ref_radius_mm`, lightly smoothed. Developable shapes (cylinders) score low |
| Small parts | `prep.flatten_small_features` | clusters of score > 0.7 smaller than `min_feature_mm` get Laplacian-smoothed |
| Decimate | `prep.decimate` | quadric edge collapse; flat regions have almost zero error so they lose vertices first |
| Grow | `panels.grow` | breadth-first regions from the flattest faces, each absorbing at most `curv_budget` radians of |angle defect|. Zero-curvature zones become one panel |
| Smooth | `panels.smooth_labels` | diffusion of panel indicators so borders are clean curves |
| Tubes | `panels.annulus_cut` | a piece with two boundary loops is cut along the shortest path between the loops (vertices duplicated for flattening only); the cut becomes a seam of the panel with itself |
| Darts | `panels.add_darts` | greedy: slit from the nearest original edge to the vertex with the most positive smoothed angle defect, re-flatten, keep while stretch improves by 2%; corners are judged on the outline without the slit |
| Suggest | `suggest` | for a problem panel: six directions x five positions of splits plus every neighbour merge, each applied for real with `apply_ops` and measured; uv-lines become `line3d` ops |
| Minimise | `panels.minimize_panels` | greedy merging of neighbours, cheapest first, while the merged piece is a disc (or tube), has at most 4 corners and stretch within 95% of the limit |
| Refine | `panels.refine` | fills holes, then splits any panel that is not a disc, has more than 4 corners or has p95 stretch > `max_stretch` (cheapest of several 2D/3D planar cuts) |
| Merge | `panels.merge_small` | panels narrower than `min_size_mm` join the neighbour with the longest shared border |
| Borders | `panels.smooth_borders` | Taubin smoothing of shared cut lines (seams stay exact) |
| Flatten | `panels.flatten_patch` | least-squares conformal map (LSCM) rescaled to the 3D area; a piece that is over the stretch limit but within 25% of it is refined with ARAP (`panels.arap_refine`: closest rotation per triangle, then a global solve, a few rounds) and the better result is kept. `--flatten lscm` turns the refinement off |
| Corners | `panels.find_corners` | resample and smooth outline, turning angle ≥ `corner_deg` is a corner; smooth outlines get synthetic corners to make 4 |
| Export | `pipeline.build_pattern` | rotate to principal axes, shelf-pack, record seams |

Stretch of a triangle is `max(σ1, 1/σ2)` of its 3D→2D Jacobian; 1.0 means no distortion.

Assumptions: "30 mm" is read as minimum panel width; "3 and 4 sides" means corner count, sides may be curved.

## Finishing and export (0.2.0)

| Stage | Module | What happens |
|---|---|---|
| Size | `prep.apply_size` | scale factor or target height/width/length (mm), per-axis if several targets |
| Grain | `finish.grain_dir_2d` | the model's up vector is pushed through each triangle's 3D to 2D Jacobian, area-weighted; pieces are rotated so it points along the sheet axis |
| Allowance | `finish.finish_pattern` | mitre offset of the stitch polygon (sew) or tabs on the lower-numbered side of each seam (glue) |
| Notches | `finish.finish_pattern` | seam chains are parametrised by 3D arc length from a canonical end, so both sides get ticks at identical positions; 1, 2 or 3 ticks identify the seam |
| Layout | `finish.finish_pattern` | shelf packing of cut outlines |
| Fabric | `params.FABRICS` | presets fill stretch limit, allowance and mode before explicit options are applied |
| DXF | `dxf` | closed polylines per layer, y flipped to CAD orientation |
| Nesting | `nest` | shelf layout on a roll of given width, grain along the length, reports length and utilisation |
| SVG | `sheet` | sheet at 1:1 or one file per part |
| PDF | `pdfout` | candidate layouts (kept, or re-packed to 1 to 8 page widths, portrait and landscape) are scored by non-empty tile count with a mild penalty for extreme aspect ratios; a tile is printed only if geometry lies in the cell it owns |
