"""Mirror symmetry: detect a mirror plane, cut one half, and rebuild the full mesh by reflection."""
import numpy as np
import trimesh


def _plane_offset(mesh, ax):
    """Where the plane perpendicular to ax goes: the area-weighted centre of the surface. For a symmetric surface this is
    exactly the mirror plane, and unlike the bounding-box centre it does not wobble with a single extreme vertex."""
    area = mesh.area_faces
    return float((mesh.triangles_center[:, ax] * area).sum() / area.sum())


def _asymmetry(mesh, ax, off, diag, samples=1500):
    """95th percentile distance from surface points reflected through the plane to the surface, relative to the diagonal.
    Measured to the surface (not to vertices), so it does not depend on how the mesh is triangulated."""
    rng = np.random.default_rng(0)                                    # fixed seed: detection must give the same answer every run
    area = mesh.area_faces
    f = rng.choice(len(area), samples, p=area / area.sum())
    u, v = rng.random(samples), rng.random(samples)
    flip = u + v > 1
    u, v = np.where(flip, 1 - u, u), np.where(flip, 1 - v, v)
    T = mesh.triangles[f]
    pts = T[:, 0] + u[:, None] * (T[:, 1] - T[:, 0]) + v[:, None] * (T[:, 2] - T[:, 0])
    R = np.asarray(pts, float).copy()
    R[:, ax] = 2 * off - R[:, ax]
    d = trimesh.proximity.closest_point(mesh, R)[1]
    return float(np.percentile(d, 95) / diag)


def detect_mirror(V, F, tol=0.012):
    """Return (axis, offset, error) of the best mirror plane perpendicular to a coordinate axis, or None."""
    mesh = trimesh.Trimesh(V, F, process=False)
    diag = float(np.linalg.norm(np.ptp(V, axis=0)))
    best = None
    for ax in (0, 1, 2):
        off = _plane_offset(mesh, ax)
        err = _asymmetry(mesh, ax, off, diag)
        if best is None or err < best[2]:
            best = (ax, off, err)
    return best if best[2] <= tol else None


def clip_half(V, F, axis, offset):
    """The part of the mesh on the positive side of the plane, cut exactly on the plane (vertices snapped onto it)."""
    n = np.zeros(3)
    n[axis] = 1.0
    o = np.zeros(3)
    o[axis] = offset
    half = trimesh.Trimesh(V, F, process=False).slice_plane(o, n, cap=False)
    half.merge_vertices(merge_tex=False, merge_norm=False)
    half.update_faces(half.nondegenerate_faces())
    Vh, Fh = np.asarray(half.vertices, float), np.asarray(half.faces, int)
    diag = float(np.linalg.norm(np.ptp(V, axis=0)))
    Vh[np.abs(Vh[:, axis] - offset) < 1e-6 * diag, axis] = offset
    used, inv = np.unique(Fh, return_inverse=True)
    return Vh[used], inv.reshape(-1, 3)


def expand(V, F, labels, axis, offset):
    """Full mesh = half + its mirror image. Plane vertices are shared, so the two halves are connected and every
    panel gets a twin (labels n..2n-1 are the mirrored copies of 0..n-1). Winding is flipped to keep normals outward."""
    diag = float(np.linalg.norm(np.ptp(V, axis=0)))
    on = np.abs(V[:, axis] - offset) < 1e-6 * diag
    R = V.copy()
    R[:, axis] = 2 * offset - R[:, axis]
    new_index = np.where(on, np.arange(len(V)), len(V) + np.cumsum(~on) - 1)
    V2 = np.vstack([V, R[~on]])
    F2 = np.vstack([F, new_index[F][:, [0, 2, 1]]])
    n = int(labels.max()) + 1
    src = np.r_[np.arange(len(V)), np.where(~on)[0]]               # source vertex of every vertex of the full mesh
    return V2, F2, np.r_[labels, labels + n], n, src


def choose_plane(V, F, spec):
    """spec: auto | x | y | z. Returns (axis, offset, error) or None (auto) / raises ValueError (explicit axis, not symmetric)."""
    if spec == "auto":
        return detect_mirror(V, F)
    ax = "xyz".index(spec)
    mesh = trimesh.Trimesh(V, F, process=False)
    off = _plane_offset(mesh, ax)
    err = _asymmetry(mesh, ax, off, float(np.linalg.norm(np.ptp(V, axis=0))))
    if err > 0.02:
        raise ValueError(f"the model is not mirror symmetric about {spec} ({err:.1%} deviation); use --mirror auto or off")
    return ax, off, err
