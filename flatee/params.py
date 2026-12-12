from dataclasses import dataclass, asdict, fields


@dataclass
class Params:
    """All tunables. Lengths are millimetres."""
    up: str = "z"                  # model up axis (z or y); only used by the viewer
    unit_scale: float = 1.0        # multiply input coordinates to get mm
    work_faces: int = 20000        # intermediate resolution used for smoothing
    smooth_iters: int = 20         # Taubin passes that remove bumps far smaller than a panel
    regularize_iters: int = 0      # experimental: rounds of edge flips + tangential smoothing of the cutting mesh (0 = off)
    target_faces: int = 3500       # decimation target (quadric: flat areas lose vertices first)
    ref_radius_mm: float = 100.0   # a sphere of this radius scores 1.0 on the curvature heatmap
    skin: str = "auto"             # auto | outer | all: keep only the outer skin of thick shells
    skin_rays: int = 16            # rays per face used to tell the outer skin from the lining
    small_part_frac: float = 0.005 # drop shells smaller than this fraction of the largest shell
    min_feature_mm: float = 30.0   # high-curvature clusters smaller than this (the minimum panel size) are smoothed flat
    crease_deg: float = 50.0       # edges sharper than this are hard borders between panels (0 = off)
    minimize: bool = True          # merge neighbouring panels while every rule still holds (fewer panels)
    curv_budget: float = 0.6       # radians of |angle defect| a panel may absorb while growing
    allowed_sides: tuple = (3, 4)  # panel side counts that are allowed
    corner_deg: float = 65.0       # turning angle that counts as a corner (softer bends are curved sides)
    min_size_mm: float = 30.0      # a panel narrower than this must join a neighbour
    max_stretch: float = 1.25      # p95 per-triangle stretch allowed after flattening
    max_iter: int = 12
    # --- finishing ---
    mode: str = "sew"              # sew (seam allowance) or glue (tabs)
    seam_allowance_mm: float = 6.0 # sew mode: allowance added around every piece
    tab_width_mm: float = 10.0     # glue mode: width of the glue tabs
    grain_axis: str = "y"          # sheet direction of the grain line: y (vertical) or x (horizontal)
    grain_from: str = "up"         # model direction the grain follows: up, x, y or z
    notch_spacing_mm: float = 100.0  # about one notch group per this much seam length
    # --- size (0 = not set) ---
    scale: float = 1.0             # uniform scale factor applied to the model
    height_mm: float = 0.0         # target size along the up axis
    width_mm: float = 0.0          # target size along x
    length_mm: float = 0.0         # target size along the remaining (depth) axis
    sheet_margin_mm: float = 10.0

    def to_dict(self):
        d = asdict(self)
        d["allowed_sides"] = list(self.allowed_sides)
        return d

    @classmethod
    def from_dict(cls, d):
        names = {f.name for f in fields(cls)}
        d = {k: v for k, v in (d or {}).items() if k in names}
        if "allowed_sides" in d:
            d["allowed_sides"] = tuple(d["allowed_sides"])
        return cls(**d)
