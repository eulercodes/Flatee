"""Load any mesh format, keep only the outer surface, flatten tiny features, decimate."""
import tempfile
from pathlib import Path

import numpy as np
import trimesh
from scipy import sparse
from scipy.sparse.csgraph import connected_components

FORMATS = {".stl", ".obj", ".ply", ".off", ".glb", ".gltf", ".3mf", ".step", ".stp"}


def load_mesh(path, unit_scale=1.0):
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in FORMATS:
        raise ValueError(f"Unsupported format {ext!r}. Supported: {sorted(FORMATS)}")
    if ext in (".step", ".stp"):
        try:
            import cascadio
        except ImportError as e:
            raise RuntimeError("STEP needs the optional extra: pip install 'flatee[step]'") from e
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "m.glb"
            cascadio.step_to_glb(str(p), str(out))
            obj = trimesh.load(str(out), force="scene")
    else:
        obj = trimesh.load(str(p), force="scene" if ext in (".glb", ".gltf", ".3mf") else "mesh")
    if isinstance(obj, trimesh.Scene):
        obj = trimesh.util.concatenate([g for g in obj.dump() if len(g.faces)])
    if not len(obj.faces):
        raise ValueError("The file has no triangle surface (point clouds and curves are not supported).")
    return trimesh.Trimesh(np.asarray(obj.vertices) * unit_scale, np.asarray(obj.faces), process=False)


def winding_number(V, F, p):
    a, b, c = V[F[:, 0]] - p, V[F[:, 1]] - p, V[F[:, 2]] - p
    la, lb, lc = (np.linalg.norm(x, axis=1) for x in (a, b, c))
    num = np.einsum("ij,ij->i", a, np.cross(b, c))
    den = la * lb * lc + (a * b).sum(1) * lc + (b * c).sum(1) * la + (c * a).sum(1) * lb
    return np.arctan2(num, den).sum() / (2 * np.pi)


def _inside(bounds_outer, bounds_inner):
    return (bounds_outer[0] <= bounds_inner[0]).all() and (bounds_outer[1] >= bounds_inner[1]).all()


def surface_only(mesh, small_part_frac=0.005):
    """Remove the 'guts': duplicate/degenerate faces, tiny shells and shells enclosed by another shell."""
    m = mesh.copy()
    m.merge_vertices()
    m.update_faces(m.nondegenerate_faces())
    m.update_faces(m.unique_faces())
    m.remove_unreferenced_vertices()
    comps = [c for c in m.split(only_watertight=False) if len(c.faces) >= 2]
    if not comps:
        raise ValueError("Nothing left after cleaning the mesh.")
    big = max(c.area for c in comps)
    comps = [c for c in comps if c.area >= small_part_frac * big]
    keep, dropped_inner = [], 0
    for i, c in enumerate(comps):
        probe = c.vertices[0]
        enclosed = any(
            j != i and o.is_watertight and _inside(o.bounds, c.bounds)
            and abs(winding_number(o.vertices, o.faces, probe)) > 0.5
            for j, o in enumerate(comps)
        )
        if enclosed:
            dropped_inner += 1
        else:
            keep.append(c)
    out = trimesh.util.concatenate(keep)
    try:
        trimesh.repair.fix_winding(out)
    except Exception:
        pass
    info = {"shells_in": len(comps) + 0, "enclosed_shells_removed": dropped_inner,
            "tiny_shells_removed": len(m.split(only_watertight=False)) - len(comps)}
    return out, info


def _adjacency(F, n):
    e = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    A = sparse.coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n))
    A = ((A + A.T) > 0).astype(float).tocsr()
    return A


def flatten_small_features(V, F, score, min_feature_mm, iters=15, thr=0.7):
    """Smooth out compact high-curvature clusters (bumps, spikes) smaller than min_feature_mm."""
    n = len(V)
    A = _adjacency(F, n)
    hi = score > thr
    if not hi.any():
        return V, 0
    sub = A[hi][:, hi]
    nc, lab = connected_components(sub, directed=False)
    idx = np.where(hi)[0]
    mask = np.zeros(n, bool)
    for c in range(nc):
        ids = idx[lab == c]
        if np.linalg.norm(np.ptp(V[ids], axis=0)) < min_feature_mm:
            mask[ids] = True
    if not mask.any():
        return V, 0
    for _ in range(2):
        mask |= (A @ mask.astype(float)) > 0
    deg = np.maximum(np.asarray(A.sum(1)).ravel(), 1)
    P = sparse.diags(1 / deg) @ A
    V = V.copy()
    for _ in range(iters):
        V[mask] = (P @ V)[mask]
    return V, int(mask.sum())


def decimate(V, F, target_faces):
    """Quadric decimation. Flat regions have ~zero error so their vertices are removed first."""
    if len(F) <= target_faces:
        return V, F
    import fast_simplification
    V2, F2 = fast_simplification.simplify(V.astype(np.float64), F.astype(np.int32),
                                          target_reduction=1 - target_faces / len(F))
    m = trimesh.Trimesh(np.asarray(V2, float), np.asarray(F2, int), process=False)
    m.update_faces(m.nondegenerate_faces())
    m.remove_unreferenced_vertices()
    return np.asarray(m.vertices), np.asarray(m.faces)


def taubin(V, F, iters, lam=0.5, mu=-0.53):
    """Volume-preserving smoothing: removes bumps much smaller than the panel size."""
    n = len(V)
    A = _adjacency(F, n)
    P = sparse.diags(1 / np.maximum(np.asarray(A.sum(1)).ravel(), 1)) @ A
    V = V.copy()
    for _ in range(iters):
        for f in (lam, mu):
            V = V + f * (P @ V - V)
    return V
