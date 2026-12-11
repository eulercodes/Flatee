from dataclasses import dataclass, asdict, fields


@dataclass
class Params:
    """All tunables. Lengths are millimetres."""
    up: str = "z"                  # model up axis (z or y); only used by the viewer
    unit_scale: float = 1.0        # multiply input coordinates to get mm
    work_faces: int = 20000        # intermediate resolution used for smoothing
    smooth_iters: int = 20         # Taubin passes that remove bumps far smaller than a panel
    target_faces: int = 3500       # decimation target (quadric: flat areas lose vertices first)
    ref_radius_mm: float = 100.0   # a sphere of this radius scores 1.0 on the curvature heatmap
    small_part_frac: float = 0.005 # drop shells smaller than this fraction of the largest shell
    min_feature_mm: float = 30.0   # high-curvature clusters smaller than this (the minimum panel size) are smoothed flat
    curv_budget: float = 0.6       # radians of |angle defect| a panel may absorb while growing
    allowed_sides: tuple = (3, 4)  # panel side counts that are allowed
    corner_deg: float = 65.0       # turning angle that counts as a corner (softer bends are curved sides)
    min_size_mm: float = 30.0      # a panel narrower than this must join a neighbour
    max_stretch: float = 1.25      # p95 per-triangle stretch allowed after flattening
    max_iter: int = 12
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
