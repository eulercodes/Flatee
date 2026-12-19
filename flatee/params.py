from dataclasses import dataclass, asdict, fields


# Presets only fill in options the user did not set explicitly. max_stretch is the largest allowed local
# length change after flattening (1.05 = 5 %), seam_allowance_mm and mode are the finishing defaults.
FABRICS = {
    "woven": dict(max_stretch=1.08, seam_allowance_mm=10.0, darts=3),
    "knit": dict(max_stretch=1.25, seam_allowance_mm=6.0),
    "stretch": dict(max_stretch=1.40, seam_allowance_mm=6.0),
    "leather": dict(max_stretch=1.06, seam_allowance_mm=6.0, darts=3),
    "paper": dict(max_stretch=1.03, mode="glue", tab_width_mm=10.0, darts=2),
}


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
    darts: int = 0                 # darts allowed per panel to meet the stretch limit (slit to the most curved vertex)
    flatten: str = "arap"          # arap: refine over-limit pieces with as-rigid-as-possible; lscm: conformal only
    mirror: str = "off"            # off | auto | x | y | z: cut one half of a mirror-symmetric model and mirror it
    minimize: bool = True          # merge neighbouring panels while every rule still holds (fewer panels)
    curv_budget: float = 0.6       # radians of |angle defect| a panel may absorb while growing
    allowed_sides: tuple = (3, 4)  # panel side counts that are allowed
    corner_deg: float = 65.0       # turning angle that counts as a corner (softer bends are curved sides)
    min_size_mm: float = 30.0      # a panel narrower than this must join a neighbour
    max_stretch: float = 1.25      # p95 per-triangle stretch allowed after flattening
    max_iter: int = 12
    fabric: str = ""               # preset: woven, knit, stretch, leather or paper (sets stretch limit, allowance, mode)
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
