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


# ---------- outer skin of thick shells ----------
def _cone_dirs(n, k, half_deg=40.0):
    ref = np.where(np.abs(n[:, [2]]) < 0.9, np.array([[0.0, 0.0, 1.0]]), np.array([[1.0, 0.0, 0.0]]))
    u = np.cross(n, ref)
    u /= np.maximum(np.linalg.norm(u, axis=1), 1e-12)[:, None]
    v = np.cross(n, u)
    out = []
    for i in range(k):
        a = 2 * np.pi * i / k
        r = np.tan(np.radians(half_deg)) * (0.45 + 0.55 * ((i % 3) / 2))
        d = n + r * (np.cos(a) * u + np.sin(a) * v)
        out.append(d / np.linalg.norm(d, axis=1)[:, None])
    return np.stack(out, 1)


def _chunks(n, size):
    for s in range(0, n, size):
        yield slice(s, min(n, s + size))


def outer_skin(mesh, mode="auto", rays=16, log=print):
    """Keep only the outer skin of a thick shell (e.g. armour with an inner lining).

    A face belongs to the outer skin when more of the rays in a cone around its outward normal escape to
    infinity than for the face on the opposite side of the wall. Single-skin meshes are returned untouched.
    """
    if mode == "all":
        return mesh, {"skin": "all"}
    from .panels import face_adjacency, relabel
    F = np.asarray(mesh.faces)
    N = np.asarray(mesh.face_normals)
    C = np.asarray(mesh.triangles_center)
    diag = float(np.linalg.norm(mesh.extents))
    eps = 1e-4 * diag
    ray = mesh.ray
    rng = np.random.default_rng(0)
    s = rng.choice(len(F), min(len(F), 800), replace=False)
    loc, ri, ti = ray.intersects_location(C[s] - N[s] * eps, -N[s], multiple_hits=False)
    d = np.linalg.norm(loc - C[s][ri], axis=1)
    thick = (d < 0.12 * diag) & ((N[s][ri] * N[ti]).sum(1) < -0.3)
    frac = thick.sum() / len(s)
    if mode == "auto" and frac < 0.35:
        return mesh, {"skin": "single", "double_skin_fraction": round(float(frac), 2)}
    wall = float(np.median(d[thick])) if thick.any() else 0.0
    log(f"thick shell detected ({frac:.0%} of faces have an opposite wall, wall about {wall:.2f} units): keeping the outer skin")
    partner = -np.ones(len(F), int)
    dist = np.full(len(F), np.inf)
    esc = np.zeros(len(F))
    for sl in _chunks(len(F), 20000):
        loc, ri, ti = ray.intersects_location(C[sl] - N[sl] * eps, -N[sl], multiple_hits=False)
        ids = np.arange(len(F))[sl]
        partner[ids[ri]] = ti
        dist[ids[ri]] = np.linalg.norm(loc - C[sl][ri], axis=1)
    for sl in _chunks(len(F), 12000):
        D = _cone_dirs(N[sl], rays)
        O = np.repeat(C[sl] + N[sl] * eps, rays, 0)
        hit = ray.intersects_any(O, D.reshape(-1, 3))
        esc[sl] = 1 - hit.reshape(-1, rays).mean(1)
    has = partner >= 0
    pn = np.where(has[:, None], N[np.maximum(partner, 0)], 0)
    anti = (N * pn).sum(1) < -0.3
    near = dist < 0.15 * diag
    paired = has & near & anti
    rim = has & near & ~anti
    pe = np.where(has, esc[np.maximum(partner, 0)], 0)
    pairs, edges = face_adjacency(F)
    nbr = [[] for _ in range(len(F))]
    for a_, b_ in pairs:
        nbr[a_].append(b_); nbr[b_].append(a_)
    area = mesh.area_faces
    # Per-face evidence (+1 outer, -1 inner), then diffuse it over the surface with the rim cut away.
    # Skins only connect through the rim, so narrow slits from noisy faces are outvoted by their neighbours.
    y0 = np.where(paired, np.clip((esc - pe) * 3.0, -1, 1), np.clip(2 * esc - 1, -1, 1))
    y0 = np.where(rim, 0.0, y0)
    ok = ~rim[pairs[:, 0]] & ~rim[pairs[:, 1]]
    p2 = pairs[ok]
    Aj = sparse.coo_matrix((np.ones(len(p2) * 2), (np.r_[p2[:, 0], p2[:, 1]], np.r_[p2[:, 1], p2[:, 0]])),
                           shape=(len(F), len(F))).tocsr()
    Dj = sparse.diags(1 / np.maximum(np.asarray(Aj.sum(1)).ravel(), 1))
    y = y0.copy()
    for _ in range(60):
        y = 0.4 * y0 + 0.6 * (Dj @ Aj @ y)
    keep = (y > 0) & ~rim
    comp = relabel(np.where(keep, 1, 0), pairs)
    ca = np.bincount(comp, weights=area * keep, minlength=comp.max() + 1)
    keep &= ca[comp] >= 0.02 * ca.max()
    for _ in range(2):                       # rim faces wrongly detected inside the outer skin
        add = [f for f in np.where(rim & ~keep & (esc > 0.5))[0] if sum(keep[n_] for n_ in nbr[f]) >= 2]
        keep[add] = True
    out = trimesh.Trimesh(np.asarray(mesh.vertices), F[keep], process=False)
    out.remove_unreferenced_vertices()
    out, nfill = fill_small_holes(out, 0.3 * diag)
    info = {"skin": "outer", "small_holes_filled": nfill, "double_skin_fraction": round(float(frac), 2), "wall_thickness": round(wall, 3),
            "faces_kept": int(keep.sum()), "faces_removed": int((~keep).sum())}
    log(f"outer skin: kept {keep.sum()} faces, removed {(~keep).sum()} (inner lining and rim)")
    return out, info


def fill_small_holes(mesh, max_perimeter):
    """Close pinholes left by classification noise. Real openings (neck, hem, arm holes) stay open."""
    from .panels import boundary_loops
    V = np.asarray(mesh.vertices)
    F = np.asarray(mesh.faces)
    loops, _ok, _ne = boundary_loops(F)
    newV, newF = [], []
    base = len(V)
    for lp in loops:
        if len(lp) < 3:
            continue
        pts = V[lp]
        per = np.linalg.norm(np.roll(pts, -1, 0) - pts, axis=1).sum()
        if per > max_perimeter:
            continue
        c = pts.mean(0)
        ci = base + len(newV)
        newV.append(c)
        for i in range(len(lp)):
            newF.append([ci, lp[(i + 1) % len(lp)], lp[i]])
    if not newF:
        return mesh, 0
    out = trimesh.Trimesh(np.vstack([V, newV]), np.vstack([F, newF]), process=False)
    return out, len(newV)


def clean_manifold(V, F, min_area_frac=1e-3):
    """Drop faces on non-manifold edges (keep the two largest) and near-zero-area faces; keep the biggest piece."""
    from .panels import face_adjacency, relabel
    for _ in range(3):
        P = V[F]
        area = 0.5 * np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
        F = F[area > min_area_frac * np.median(area)]
        P = V[F]
        area = 0.5 * np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
        he = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
        key = np.sort(he, axis=1)
        fid = np.tile(np.arange(len(F)), 3)
        u, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
        inv = inv.ravel()
        drop = set()
        for e in np.where(cnt > 2)[0]:
            fs = np.unique(fid[inv == e])
            drop.update(fs[np.argsort(-area[fs])][2:].tolist())
        if not drop:
            break
        F = F[np.setdiff1d(np.arange(len(F)), list(drop))]
    pairs, _ = face_adjacency(F)
    lab = relabel(np.zeros(len(F), int), pairs)
    area = np.bincount(lab, weights=0.5 * np.linalg.norm(np.cross(V[F][:, 1] - V[F][:, 0], V[F][:, 2] - V[F][:, 0]), axis=1))
    F = F[area[lab] >= 0.05 * area.max()]
    used, inv = np.unique(F, return_inverse=True)
    return V[used], inv.reshape(-1, 3)


def apply_size(V, p, log=print):
    """Scale the model by a factor and/or to target height, width, length (mm). Returns (V, size info)."""
    ext0 = np.ptp(V, axis=0)
    up = 1 if p.up == "y" else 2
    depth = 2 if up == 1 else 1
    s = np.full(3, float(p.scale))
    targets = {up: p.height_mm, 0: p.width_mm, depth: p.length_mm}
    given = {a: t for a, t in targets.items() if t and t > 0}
    if len(given) == 1:
        a, t = next(iter(given.items()))
        s[:] = t / ext0[a]
    else:
        for a, t in given.items():
            s[a] = t / ext0[a]
    V = V * s
    info = dict(source_mm=np.round(ext0, 1).tolist(), scale=np.round(s, 4).tolist(),
                final_mm=np.round(np.ptp(V, axis=0), 1).tolist(), up=p.up,
                axes=dict(width="x", height="y" if up == 1 else "z", length="z" if up == 1 else "y"))
    if not np.allclose(s, 1.0):
        log(f"size: {info['source_mm']} mm x scale {info['scale']} -> {info['final_mm']} mm")
    return V, info
