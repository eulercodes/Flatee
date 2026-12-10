# Algorithm

| Stage | Module | What happens |
|---|---|---|
| Load | `prep.load_mesh` | any supported format to one triangle mesh in mm |
| Surface only | `prep.surface_only` | dedupe/degenerate removal, tiny shells dropped, shells enclosed by another shell dropped (winding-number test) |
| Heatmap | `curvature.curvature` | `score = clip(R·(√|K| + 0.25·H), 0, 1)`, R = `ref_radius_mm`, lightly smoothed. Developable shapes (cylinders) score low |
| Small parts | `prep.flatten_small_features` | clusters of score > 0.7 smaller than `min_feature_mm` get Laplacian-smoothed |
| Decimate | `prep.decimate` | quadric edge collapse; flat regions have almost zero error so they lose vertices first |
| Grow | `panels.grow` | breadth-first regions from the flattest faces, each absorbing at most `curv_budget` radians of |angle defect|. Zero-curvature zones become one panel |
| Smooth | `panels.smooth_labels` | diffusion of panel indicators so borders are clean curves |
| Refine | `panels.refine` | fills holes, then splits any panel that is not a disc, has more than 4 corners or has p95 stretch > `max_stretch` (cheapest of several 2D/3D planar cuts) |
| Merge | `panels.merge_small` | panels narrower than `min_size_mm` join the neighbour with the longest shared border |
| Borders | `panels.smooth_borders` | Taubin smoothing of shared cut lines (seams stay exact) |
| Flatten | `panels.lscm` | least-squares conformal map, rescaled to the 3D area |
| Corners | `panels.find_corners` | resample and smooth outline, turning angle ≥ `corner_deg` is a corner; smooth outlines get synthetic corners to make 4 |
| Export | `pipeline.build_pattern` | rotate to principal axes, shelf-pack, record seams |

Stretch of a triangle is `max(σ1, 1/σ2)` of its 3D→2D Jacobian; 1.0 means no distortion.

Assumptions: "30 mm" is read as minimum panel width; "3 and 4 sides" means corner count, sides may be curved.
