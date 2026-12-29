"""Panel segmentation, LSCM flattening, 3/4-side enforcement and minimum-size merging."""
import heapq

import numpy as np
from scipy import sparse
from scipy.sparse.csgraph import connected_components
from scipy.sparse.csgraph import dijkstra
from scipy.sparse.linalg import lsqr, splu, spsolve


# ---------- mesh helpers ----------
def face_adjacency(F):
    he = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    fid = np.tile(np.arange(len(F)), 3)
    key = np.sort(he, axis=1)
    o = np.lexsort((key[:, 1], key[:, 0]))
    key, fs = key[o], fid[o]
    same = (key[1:] == key[:-1]).all(1)
    return np.stack([fs[:-1][same], fs[1:][same]], 1), key[:-1][same]


def relabel(labels, pairs):
    nf = len(labels)
    ok = labels[pairs[:, 0]] == labels[pairs[:, 1]]
    g = sparse.coo_matrix((np.ones(ok.sum()), (pairs[ok, 0], pairs[ok, 1])), shape=(nf, nf))
    _, lab = connected_components(g, directed=False)
    return lab


def _smooth_defect(F, defect, n, rings=3):
    """Average the angle defect over a few rings so discretisation noise (zero mean) cancels,
    while real Gaussian curvature (same sign over a region) survives."""
    e = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    A = sparse.coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n))
    A = ((A + A.T) > 0).astype(float).tocsr() + sparse.eye(n)
    P = sparse.diags(1 / np.asarray(A.sum(1)).ravel()) @ A
    d = defect.astype(float)
    for _ in range(rings):
        d = P @ d
    return d


def crease_mask(V, F, pairs, crease_deg):
    """True for face pairs whose dihedral angle exceeds crease_deg (hard edges such as rims and plate borders)."""
    if not crease_deg or crease_deg <= 0:
        return np.zeros(len(pairs), bool)
    P = V[F]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
    cosang = (n[pairs[:, 0]] * n[pairs[:, 1]]).sum(1)
    return cosang < np.cos(np.radians(crease_deg))


def grow(F, defect, nverts, budget, V=None, crease_deg=0.0):
    """Seed at the flattest faces and grow breadth-first (compact blobs) while the absorbed
    |angle defect| stays under budget. Flat zones therefore become one big panel."""
    pairs, edges = face_adjacency(F)
    hard = crease_mask(V, F, pairs, crease_deg) if V is not None else np.zeros(len(pairs), bool)
    defect = np.abs(_smooth_defect(F, defect, nverts))
    if hard.any():                           # curvature that sits on a crease is paid for by cutting there
        defect[np.unique(edges[hard])] = 0.0
    deg = np.maximum(np.bincount(F.ravel(), minlength=nverts), 1)
    cost = (defect[F] / deg[F]).sum(1)
    nb = [[] for _ in range(len(F))]
    for (a, b), h in zip(pairs, hard):
        if not h:                            # growth never crosses a crease
            nb[a].append(b); nb[b].append(a)
    lab = -np.ones(len(F), int)
    L = 0
    for s in np.argsort(cost, kind="stable"):
        if lab[s] >= 0:
            continue
        lab[s] = L
        acc = cost[s]
        heap = [(1, cost[n], n) for n in nb[s] if lab[n] < 0]
        heapq.heapify(heap)
        while heap:
            hop, c, f = heapq.heappop(heap)
            if lab[f] >= 0:
                continue
            if acc + c > budget:
                break
            lab[f] = L
            acc += c
            for n in nb[f]:
                if lab[n] < 0:
                    heapq.heappush(heap, (hop + 1, cost[n], n))
        L += 1
    return smooth_labels(F, relabel(lab, pairs), pairs, V, hard=hard)


def smooth_labels(F, labels, pairs, V=None, iters=40, alpha=0.7, hard=None):
    """Curve-shortening on panel borders: diffuse each panel's indicator over the dual graph
    (weighted by shared edge length) and re-assign every face to the strongest panel."""
    lab = relabel(labels, pairs)
    nl = lab.max() + 1
    if nl < 2 or nl > 400:
        return lab
    nf = len(F)
    if V is not None:
        _, e = face_adjacency(F)
        w = np.linalg.norm(V[e[:, 0]] - V[e[:, 1]], axis=1)
    else:
        w = np.ones(len(pairs))
    if hard is not None and hard.any():      # borders stay on creases
        w = np.where(hard, 1e-6, w)
    A = sparse.coo_matrix((np.r_[w, w], (np.r_[pairs[:, 0], pairs[:, 1]], np.r_[pairs[:, 1], pairs[:, 0]])), shape=(nf, nf)).tocsr()
    D = sparse.diags(1 / np.maximum(np.asarray(A.sum(1)).ravel(), 1e-12))
    Y = np.zeros((nf, nl))
    Y[np.arange(nf), lab] = 1
    for _ in range(iters):
        Y = (1 - alpha) * Y + alpha * (D @ A @ Y)
    return relabel(np.argmax(Y, axis=1), pairs)


def submesh(V, F, fids):
    used, inv = np.unique(F[fids], return_inverse=True)
    return used, inv.reshape(-1, 3), V[used]


def boundary_loops(lf):
    he = np.vstack([lf[:, [0, 1]], lf[:, [1, 2]], lf[:, [2, 0]]])
    key = np.sort(he, axis=1)
    u, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    inv = inv.ravel()
    bh = he[cnt[inv] == 1]
    nxt, ok = {}, not (cnt > 2).any()
    for a, b in bh:
        if a in nxt:
            ok = False
        nxt[int(a)] = int(b)
    loops, seen = [], set()
    for a in list(nxt):
        if a in seen:
            continue
        loop, cur = [a], nxt.get(a)
        seen.add(a)
        while cur is not None and cur != a and cur not in seen:
            loop.append(cur); seen.add(cur); cur = nxt.get(cur)
        loops.append(loop)
    return loops, ok, len(u)


def _graph(lv, lf):
    n = len(lv)
    he = np.vstack([lf[:, [0, 1]], lf[:, [1, 2]], lf[:, [2, 0]]])
    key = np.unique(np.sort(he, axis=1), axis=0)
    w = np.linalg.norm(lv[key[:, 0]] - lv[key[:, 1]], axis=1)
    return sparse.coo_matrix((np.r_[w, w], (np.r_[key[:, 0], key[:, 1]], np.r_[key[:, 1], key[:, 0]])), shape=(n, n)).tocsr()


def cut_path(lv, lf, path, tip=False):
    """Slit the patch along `path` (vertex indices). Every path vertex gets a copy for the faces on the right of the
    path, except the last one when `tip` is set (a slit that ends inside the patch, i.e. a dart).
    Returns (lv2, lf2, pairs) with pairs = [(vertex, copy)] in path order (copy == vertex for the tip), or None."""
    n = len(lv)
    dirf = {}
    for f, (a_, b_, c_) in enumerate(lf):
        dirf[(int(a_), int(b_))] = f
        dirf[(int(b_), int(c_))] = f
        dirf[(int(c_), int(a_))] = f
    pedges = {frozenset(e) for e in zip(path[:-1], path[1:])}
    faces_of = {}
    for f, tri in enumerate(lf):
        for v in tri:
            faces_of.setdefault(int(v), []).append(f)
    lf2 = lf.copy()
    dup = {}
    for k, v in enumerate(path):
        if tip and k == len(path) - 1:
            break
        starts = []
        if k > 0 and (v, path[k - 1]) in dirf:
            starts.append(dirf[(v, path[k - 1])])
        if k < len(path) - 1 and (path[k + 1], v) in dirf:
            starts.append(dirf[(path[k + 1], v)])
        if not starts:
            return None
        seen, stack = set(starts), list(starts)
        while stack:
            f = stack.pop()
            for g in faces_of[v]:
                if g in seen:
                    continue
                shared = (set(lf[f].tolist()) & set(lf[g].tolist())) - {v}
                if shared and frozenset((v, next(iter(shared)))) not in pedges:
                    seen.add(g)
                    stack.append(g)
        if len(seen) == len(faces_of[v]):
            return None
        dup[v] = n + len(dup)
        for f in seen:
            lf2[f][lf2[f] == v] = dup[v]
    lv2 = np.vstack([lv, lv[list(dup)]])
    pairs = [(v, dup.get(v, v)) for v in path]
    return lv2, lf2, pairs


def annulus_cut(lv, lf, loops):
    """Cut a tube-like patch (two boundary loops) open along the shortest path between the loops.
    Returns (lv2, lf2, new_loop, pairs) or None if the cut does not give a disc."""
    G = _graph(lv, lf)
    A, B = np.array(loops[0]), np.array(loops[1])
    dist, pred, _src = dijkstra(G, directed=False, indices=A, min_only=True, return_predecessors=True)
    b = int(B[np.argmin(dist[B])])
    if not np.isfinite(dist[b]):
        return None
    path = [b]
    while pred[path[-1]] >= 0:
        path.append(int(pred[path[-1]]))
    path = path[::-1]
    if len(path) < 2:
        return None
    res = cut_path(lv, lf, path)
    if res is None:
        return None
    lv2, lf2, pairs = res
    loops2, ok, ne = boundary_loops(lf2)
    chi = len(np.unique(lf2)) - ne + len(lf2)
    if not ok or len(loops2) != 1 or chi != 1:
        return None
    return lv2, lf2, loops2[0], pairs


def vertex_defect(lv, lf):
    """Angle defect (2 pi minus the angle sum) per vertex; boundary vertices get 0."""
    n = len(lv)
    P = lv[lf]
    tot = np.zeros(n)
    for k in range(3):
        a, b = P[:, (k + 1) % 3] - P[:, k], P[:, (k + 2) % 3] - P[:, k]
        ang = np.arctan2(np.linalg.norm(np.cross(a, b), axis=1), (a * b).sum(1))
        np.add.at(tot, lf[:, k], ang)
    d = 2 * np.pi - tot
    he = np.sort(np.vstack([lf[:, [0, 1]], lf[:, [1, 2]], lf[:, [2, 0]]]), axis=1)
    u, cnt = np.unique(he, axis=0, return_counts=True)
    d[np.unique(u[cnt == 1])] = 0.0
    return d


def add_darts(lv, lf, uv, loop, orig_boundary, blocked, p, area):
    """Greedy darts: slit from the nearest original edge to the vertex that holds the most positive curvature,
    re-flatten, keep while the stretch improves. Returns (lv, lf, uv, loop, pairs_list) for the darts added."""
    cur = (lv, lf, uv, loop)
    st = wpercentile(stretch(lv, lf, uv), tri_areas(lv, lf), 95)
    slits, used_apex = [], []
    blocked = set(blocked)
    radius = 0.15 * np.sqrt(area)
    for _ in range(p.darts):
        if st <= p.max_stretch:
            break
        lv, lf, uv, loop = cur
        d = vertex_defect(lv, lf)
        d = _smooth_defect(lf, d, len(lv), 2)
        d[list(blocked)] = 0.0
        for a in used_apex:
            d[np.linalg.norm(lv - lv[a], axis=1) < radius] = 0.0
        d[np.array(loop)] = 0.0
        order = []
        top = int(np.argmax(d))
        if d[top] > 0:                             # first candidate: centre of the curved cluster (robust to mesh pattern)
            near = (d >= 0.5 * d[top]) & (np.linalg.norm(lv - lv[top], axis=1) < 2 * radius)
            cen = (lv[near] * d[near][:, None]).sum(0) / d[near].sum()
            pick = np.where(d > 0)[0]
            order.append(int(pick[np.argmin(np.linalg.norm(lv[pick] - cen, axis=1))]))
        for v in np.argsort(-d)[:200]:
            if d[v] <= 0 or len(order) >= 6:
                break
            if all(np.linalg.norm(lv[v] - lv[o]) > 0.4 * radius for o in order):
                order.append(int(v))
        order = order[:6]
        if not order:
            break
        G = _graph(lv, lf).tolil()
        for v in blocked:
            G[v, :] = 0
            G[:, v] = 0
        G = G.tocsr()
        best = None
        for apex in order:                         # try the most curved candidates, keep the best valid dart
            dist, pred = dijkstra(G, directed=False, indices=apex, return_predecessors=True)
            targets = np.array([v for v in orig_boundary if v not in blocked and np.isfinite(dist[v])])
            if not len(targets):
                continue
            path = [int(targets[np.argmin(dist[targets])])]
            while pred[path[-1]] >= 0 and path[-1] != apex:
                path.append(int(pred[path[-1]]))
            if path[-1] != apex or len(path) < 2:
                continue
            if np.linalg.norm(np.diff(lv[path], axis=0), axis=1).sum() < 15.0:      # a few-millimetre slit is not a dart
                continue
            res = cut_path(lv, lf, path, tip=True)
            if res is None:
                continue
            lv2, lf2, pairs = res
            loops2, ok, ne = boundary_loops(lf2)
            if not ok or len(loops2) != 1 or len(np.unique(lf2)) - ne + len(lf2) != 1:
                continue
            uv2 = flatten_patch(lv2, lf2, loops2[0], p)
            st2 = wpercentile(stretch(lv2, lf2, uv2), tri_areas(lv2, lf2), 95)
            if best is None or st2 < best[0]:
                best = (st2, lv2, lf2, uv2, loops2[0], pairs, apex)
        if best is None or best[0] > st * 0.98:
            break
        st2, lv2, lf2, uv2, loop2, pairs, apex = best
        cur, st = (lv2, lf2, uv2, loop2), st2
        slits.append(pairs)
        used_apex.append(apex)
        blocked |= {v for v, _ in pairs} | {dd for _, dd in pairs}
    return cur, slits


# ---------- flattening ----------
def local_frames(lv, lf):
    P = lv[lf]
    e1 = P[:, 1] - P[:, 0]
    l1 = np.linalg.norm(e1, axis=1)
    e1n = e1 / np.maximum(l1, 1e-12)[:, None]
    nrm = np.cross(e1, P[:, 2] - P[:, 0])
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1), 1e-12)[:, None]
    e2 = np.cross(nrm, e1n)
    d = P[:, 2] - P[:, 0]
    X = np.stack([np.zeros(len(lf)), l1, (d * e1n).sum(1)], 1)
    Y = np.stack([np.zeros(len(lf)), np.zeros(len(lf)), (d * e2).sum(1)], 1)
    return X, Y


def lscm(lv, lf, loop):
    """Least-squares conformal map of a disc patch, rescaled to the patch's 3D area."""
    n, m = len(lv), len(lf)
    X, Y = local_frames(lv, lf)
    dT = np.maximum(X[:, 1] * Y[:, 2], 1e-6 * max(np.median(X[:, 1] * np.abs(Y[:, 2])), 1e-9))
    sq = np.sqrt(dT)
    r = np.arange(m)
    ri, ci, vi = [], [], []
    for j in range(3):
        a = (X[:, (j + 2) % 3] - X[:, (j + 1) % 3]) / sq
        b = (Y[:, (j + 2) % 3] - Y[:, (j + 1) % 3]) / sq
        v = lf[:, j]
        ri += [r, r, r + m, r + m]; ci += [v, v + n, v, v + n]; vi += [a, -b, b, a]
    M = sparse.coo_matrix((np.concatenate(vi), (np.concatenate(ri), np.concatenate(ci))), shape=(2 * m, 2 * n)).tocsr()
    lp = np.array(loop)
    i = lp[0]
    j = lp[np.argmax(np.linalg.norm(lv[lp] - lv[i], axis=1))]
    i = lp[np.argmax(np.linalg.norm(lv[lp] - lv[j], axis=1))]
    dist = np.linalg.norm(lv[i] - lv[j])
    pin = np.array([i, j, n + i, n + j])
    pv = np.array([0.0, dist, 0.0, 0.0])
    free = np.setdiff1d(np.arange(2 * n), pin)
    Mf = M[:, free]
    rhs = -M[:, pin] @ pv
    try:
        x = spsolve((Mf.T @ Mf + 1e-12 * sparse.eye(len(free))).tocsc(), Mf.T @ rhs)
        if not np.isfinite(x).all():
            raise ValueError
    except Exception:
        x = lsqr(Mf, rhs, atol=1e-10, btol=1e-10, iter_lim=5000)[0]
    z = np.zeros(2 * n)
    z[pin] = pv
    z[free] = x
    uv = np.stack([z[:n], z[n:]], 1)
    U = uv[lf]
    a2 = 0.5 * ((U[:, 1, 0] - U[:, 0, 0]) * (U[:, 2, 1] - U[:, 0, 1]) - (U[:, 2, 0] - U[:, 0, 0]) * (U[:, 1, 1] - U[:, 0, 1]))
    a3 = 0.5 * X[:, 1] * np.abs(Y[:, 2])
    if abs(a2.sum()) > 1e-12:
        uv = uv * np.sqrt(a3.sum() / abs(a2.sum()))
    return uv


def _folded(uv, lf):
    U = uv[lf]
    a = 0.5 * ((U[:, 1, 0] - U[:, 0, 0]) * (U[:, 2, 1] - U[:, 0, 1]) - (U[:, 2, 0] - U[:, 0, 0]) * (U[:, 1, 1] - U[:, 0, 1]))
    pos, neg = a[a > 0].sum(), -a[a < 0].sum()
    return float(min(pos, neg) / max(pos + neg, 1e-18))


def arap_refine(lv, lf, uv0, iters=8):
    """As-rigid-as-possible refinement (Liu et al. 2008) of a flattening: alternately fit the closest rotation to every
    triangle and solve for positions. Keeps lengths close to 3D (lower stretch than conformal LSCM). Falls back to uv0
    if the result folds over more than the start did."""
    n, m = len(lv), len(lf)
    X, Y = local_frames(lv, lf)
    P = np.stack([X, Y], 2)                                        # (m, 3, 2) local rest coordinates
    w = np.empty((m, 3))
    for k in range(3):
        a, b = P[:, (k + 1) % 3] - P[:, k], P[:, (k + 2) % 3] - P[:, k]
        w[:, k] = 0.5 * (a * b).sum(1) / np.maximum(np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]), 1e-12)
    w = np.maximum(w, 1e-4 * max(float(np.median(w)), 1e-9))       # obtuse triangles would make the solve indefinite
    rows, cols, vals = [], [], []
    for k in range(3):
        i, j = lf[:, (k + 1) % 3], lf[:, (k + 2) % 3]
        rows += [i, j, i, j]; cols += [i, j, j, i]; vals += [w[:, k], w[:, k], -w[:, k], -w[:, k]]
    L = sparse.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n)).tolil()
    pin = int(lf[0, 0])
    L[pin, :] = 0
    L[pin, pin] = 1.0
    lu = splu(L.tocsc())
    E = [P[:, (k + 1) % 3] - P[:, (k + 2) % 3] for k in range(3)]          # rest edge i - j of the edge opposite corner k
    I = [lf[:, (k + 1) % 3] for k in range(3)]
    J = [lf[:, (k + 2) % 3] for k in range(3)]
    uv = uv0.copy()
    f0 = _folded(uv0, lf)
    for _ in range(iters):
        S = np.zeros((m, 2, 2))
        for k in range(3):
            S += w[:, k, None, None] * np.einsum("mi,mj->mij", E[k], uv[I[k]] - uv[J[k]])
        U, _s, Vt = np.linalg.svd(S)
        R = np.einsum("mji,mkj->mik", Vt, U)                            # V U^T
        det = np.linalg.det(R)
        Vt2 = Vt.copy()
        Vt2[:, 1, :] *= np.where(det < 0, -1.0, 1.0)[:, None]
        R = np.einsum("mji,mkj->mik", Vt2, U)
        b = np.zeros((n, 2))
        for k in range(3):
            re = w[:, k, None] * np.einsum("mij,mj->mi", R, E[k])
            np.add.at(b, I[k], re)
            np.add.at(b, J[k], -re)
        b[pin] = uv0[pin]
        uv = np.stack([lu.solve(b[:, 0]), lu.solve(b[:, 1])], 1)
    return uv if _folded(uv, lf) <= f0 + 0.005 and np.isfinite(uv).all() else uv0


def flatten_patch(lv, lf, loop, p):
    """LSCM first; if that leaves the piece over the stretch limit, refine with ARAP and keep whichever is better."""
    uv = lscm(lv, lf, loop)
    if getattr(p, "flatten", "arap") != "arap":
        return uv
    w = tri_areas(lv, lf)
    st = wpercentile(stretch(lv, lf, uv), w)
    if st <= p.max_stretch or st > p.max_stretch * 1.25:       # fine already, or too far gone for ARAP to rescue (it gains ~5-15%)
        return uv
    uv2 = arap_refine(lv, lf, uv)
    return uv2 if wpercentile(stretch(lv, lf, uv2), w) < st else uv


def stretch(lv, lf, uv):
    """Per-triangle stretch: max(sigma1, 1/sigma2) of the 3D->2D Jacobian (1.0 = isometric)."""
    X, Y = local_frames(lv, lf)
    U = uv[lf]
    Ds = np.stack([U[:, 1] - U[:, 0], U[:, 2] - U[:, 0]], 2)
    Dx = np.stack([np.stack([X[:, 1] - X[:, 0], Y[:, 1] - Y[:, 0]], 1),
                   np.stack([X[:, 2] - X[:, 0], Y[:, 2] - Y[:, 0]], 1)], 2)
    Dx = Dx + 1e-12 * np.eye(2)
    s = np.linalg.svd(Ds @ np.linalg.inv(Dx), compute_uv=False)
    return np.maximum(s[:, 0], 1 / np.maximum(s[:, 1], 1e-9))


def tri_areas(lv, lf):
    P = lv[lf]
    return 0.5 * np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)


def wpercentile(vals, w, q=95):
    """Area-weighted percentile: sliver triangles from decimation do not dominate the distortion score."""
    o = np.argsort(vals)
    c = np.cumsum(w[o])
    return float(vals[o][np.searchsorted(c, q / 100 * c[-1])])


def find_corners(uv, loop, corner_deg, samples=96, max_corners=None):
    """Return (corner indices into loop, synthetic flag). Smooth outlines get synthetic corners.

    The outline is resampled and lightly smoothed first so mesh jaggedness is not mistaken for corners.
    """
    P = uv[loop]
    seg = np.linalg.norm(np.roll(P, -1, 0) - P, axis=1)
    per = max(seg.sum(), 1e-9)
    s = np.concatenate([[0], np.cumsum(seg)[:-1]])
    sc = np.append(s, per)
    Pc = np.vstack([P, P[:1]])
    t = np.linspace(0, per, samples, endpoint=False)

    def at(tt, pts=None):
        tt = tt % per
        return np.stack([np.interp(tt, sc, Pc[:, 0]), np.interp(tt, sc, Pc[:, 1])], 1)
    R = at(t)
    ker = np.array([1, 2, 3, 2, 1], float)
    ker /= ker.sum()
    R = sum(k * np.roll(R, i - 2, 0) for i, k in enumerate(ker))
    step = per / samples
    h = max(2, int(round(0.07 * samples)))
    v1 = R - np.roll(R, h, 0)
    v2 = np.roll(R, -h, 0) - R
    ang = np.degrees(np.abs(np.arctan2(v1[:, 0] * v2[:, 1] - v1[:, 1] * v2[:, 0], (v1 * v2).sum(1))))
    chosen = []
    for i in np.argsort(-ang):
        if ang[i] < corner_deg:
            break
        if all(min(abs(i - j), samples - abs(i - j)) * step > 0.1 * per for j in chosen):
            chosen.append(int(i))
    capped = bool(max_corners and len(chosen) > max_corners)
    if capped:                               # keep only the strongest corners (chosen is in strength order)
        chosen = chosen[:max_corners]
    idx = []
    for i in chosen:
        d = np.abs(s - t[i])
        d = np.minimum(d, per - d)
        idx.append(int(np.argmin(d)))
    chosen = sorted(set(idx))
    synth = len(chosen) < 3
    if synth:
        if not chosen:
            chosen = [int(np.argmax(np.linalg.norm(P - P[0], axis=1)))]
        while len(chosen) < 4:
            d = np.min(np.linalg.norm(P[:, None] - P[chosen][None], axis=2), axis=1)
            chosen.append(int(np.argmax(d)))
        chosen.sort()
    return chosen, synth, capped


def analyze_panel(V, F, fids, p, want_uv=True, cap=False):
    used, lf, lv = submesh(V, F, fids)
    loops, manifold, ne = boundary_loops(lf)
    chi = len(used) - ne + len(lf)
    disc = manifold and len(loops) == 1 and chi == 1
    slits, used_ext = [], used                  # slits: tube seams and darts, each {"pairs": [(vertex, copy)], "kind": ...}
    orig_boundary = [v for lp in loops for v in lp]
    if not disc and manifold and len(loops) == 2 and chi == 0:
        cut = annulus_cut(lv, lf, loops)
        if cut:
            lv, lf, loop_new, pairs = cut
            loops, disc = [loop_new], True
            slits.append(dict(pairs=pairs, kind="tube"))
            used_ext = np.r_[used, used[[v for v, d in pairs if d != v]]]
    area = float(0.5 * np.linalg.norm(np.cross(lv[lf[:, 1]] - lv[lf[:, 0]], lv[lf[:, 2]] - lv[lf[:, 0]]), axis=1).sum())
    info = dict(fids=fids, used=used, used_ext=used_ext, slits=slits, lf=lf, lv=lv, disc=bool(disc), area=area, uv=None, loop=None,
                corners=[], synthetic=False, capped=False, k=0, st_p95=0.0, st_max=0.0, width=0.0, darts=0)
    if not disc:
        c = lv - lv.mean(0)
        sv = np.linalg.svd(c, compute_uv=True)
        ext = np.ptp(c @ sv[2].T, axis=0)
        info["width"] = float(np.sort(ext)[-2]) if len(ext) > 1 else 0.0
        return info
    loop = loops[0]
    uv = flatten_patch(lv, lf, loop, p)
    st = stretch(lv, lf, uv)
    if getattr(p, "darts", 0) > 0 and wpercentile(st, tri_areas(lv, lf)) > p.max_stretch:
        blocked = {v for s_ in slits for v, d in s_["pairs"]} | {d for s_ in slits for v, d in s_["pairs"]}
        (lv2, lf2, uv2, loop2), new = add_darts(lv, lf, uv, loop, orig_boundary, blocked, p, area)
        if new:
            for pairs in new:
                slits.append(dict(pairs=pairs, kind="dart"))
                used_ext = np.r_[used_ext, used_ext[[v for v, d in pairs if d != v]]]
            lv, lf, uv, loop = lv2, lf2, uv2, loop2
            st = stretch(lv, lf, uv)
            info.update(lv=lv, lf=lf, used_ext=used_ext, darts=len(new))
    c = uv - uv.mean(0)
    ax = np.linalg.svd(c, full_matrices=False)[2]
    ext = np.ptp(c @ ax.T, axis=0)
    # corners are judged on the outline without dart slits, so a dart is not mistaken for corners
    skip = set()
    for s_ in slits:
        if s_["kind"] == "dart":
            ps = s_["pairs"]
            skip |= {v for v, d in ps[1:]} | {d for v, d in ps[1:]}
    reduced = [v for v in loop if v not in skip]
    cs, synth, capped = find_corners(uv, reduced, p.corner_deg, max_corners=max(p.allowed_sides) if cap else None)
    pos = {v: i for i, v in enumerate(loop)}
    corners = sorted(pos[reduced[i]] for i in cs)
    info.update(face_st=st, uv=uv, loop=loop, corners=corners, synthetic=synth, capped=capped, k=len(corners),
                st_p95=wpercentile(st, tri_areas(lv, lf)), st_max=float(st.max()), width=float(ext.min()))
    return info


def bad(info, p):
    return (not info["disc"]) or info["st_p95"] > p.max_stretch or info["k"] > max(p.allowed_sides)


def cost(info, p):
    if not info["disc"]:
        return 10.0
    return max(0, info["k"] - max(p.allowed_sides)) + max(0.0, info["st_p95"] - p.max_stretch)


# ---------- splitting ----------
def split_field(fids, field, at):
    lo, hi = field.min(), field.max()
    if hi - lo < 1e-9:
        return None
    t = lo + at * (hi - lo)
    a, b = fids[field <= t], fids[field > t]
    return (a, b) if len(a) and len(b) else None


def face_centroids(V, F, fids):
    return V[F[fids]].mean(1)


def pca_axes(pts):
    return np.linalg.svd(pts - pts.mean(0), full_matrices=True)[2]


def split_candidates_ex(V, F, info, p):
    """Candidate splits as (faces_a, faces_b, spec). spec is ("uv", unit_normal, threshold) for flattened pieces
    (a straight line in the flat layout) or ("3d", unit_axis, fraction) for pieces that are not discs yet."""
    fids = info["fids"]
    cands = []
    if info["disc"]:
        uvf = info["uv"][info["lf"]].mean(1)
        ax = pca_axes(uvf)
        for deg in range(0, 180, 30):                       # six cut directions, five positions each
            t = np.radians(deg)
            a = np.cos(t) * ax[0] + np.sin(t) * ax[1]
            fld = uvf @ a
            for at in (0.3, 0.4, 0.5, 0.6, 0.7):
                r = split_field(fids, fld, at)
                if r:
                    cands.append((r[0], r[1], ("uv", a, float(fld.min() + at * (fld.max() - fld.min())))))
    else:
        cen = face_centroids(V, F, fids)
        ax = pca_axes(cen)
        for a in (ax[1], ax[2], ax[0]):
            r = split_field(fids, cen @ a, 0.5)
            if r:
                cands.append((r[0], r[1], ("3d", a, 0.5)))
    return cands


def split_candidates(V, F, info, p):
    return [(a, b) for a, b, _ in split_candidates_ex(V, F, info, p)]


def _diag(V, F, fids):
    pts = V[F[fids]].reshape(-1, 3)
    return float(np.linalg.norm(np.ptp(pts, axis=0)))


def split_panel(V, F, info, p, pairs):
    """Pick the cheapest split; each part must stay at least ~half the minimum size."""
    best, best_c = None, None
    for a, b in split_candidates(V, F, info, p):
        if min(_diag(V, F, a), _diag(V, F, b)) < 0.5 * p.min_size_mm and info["disc"]:
            continue
        c = cost(analyze_panel(V, F, a, p), p) + cost(analyze_panel(V, F, b, p), p)
        if best_c is None or c < best_c:
            best, best_c = (a, b), c
    return best


def refine(V, F, labels, p):
    pairs, edges = face_adjacency(F)
    labels = merge_small(V, F, fill_holes(V, F, relabel(labels, pairs)), p)
    for _ in range(p.max_iter):
        changed, nxt = False, labels.max() + 1
        for lab in np.unique(labels):
            fids = np.where(labels == lab)[0]
            info = analyze_panel(V, F, fids, p)
            if not bad(info, p):
                continue
            r = split_panel(V, F, info, p, pairs)
            if r:
                labels[r[1]] = nxt
                nxt += 1
                changed = True
        labels = relabel(labels, pairs)
        if not changed:
            break
    labels = merge_small(V, F, labels, p)
    labels = repair_bad(V, F, labels, p)
    return merge_small(V, F, labels, p)


def neighbours(V, F, labels, pairs, edges):
    d = labels[pairs[:, 0]] != labels[pairs[:, 1]]
    out = {}
    for (a, b), e in zip(pairs[d], edges[d]):
        la, lb = int(labels[a]), int(labels[b])
        ln = float(np.linalg.norm(V[e[0]] - V[e[1]]))
        out.setdefault(la, {}).setdefault(lb, 0.0)
        out[la][lb] += ln
        out.setdefault(lb, {}).setdefault(la, 0.0)
        out[lb][la] += ln
    return out


def fill_holes(V, F, labels):
    """A panel fully enclosed by one other (and smaller than it) is a hole: absorb it."""
    pairs, edges = face_adjacency(F)
    for _ in range(8):
        labels = relabel(labels, pairs)
        nb = neighbours(V, F, labels, pairs, edges)
        cnt = np.bincount(labels)
        moved = False
        for l, n in nb.items():
            if len(n) == 1:
                o = next(iter(n))
                if cnt[l] < cnt[o] and (labels == l).any():
                    labels[labels == l] = o
                    moved = True
        if not moved:
            break
    return relabel(labels, pairs)


def merge_small(V, F, labels, p):
    """Panels narrower than min_size_mm join the neighbour they share the longest border with."""
    pairs, edges = face_adjacency(F)
    for _ in range(p.max_iter * 3):
        labels = relabel(labels, pairs)
        nb = neighbours(V, F, labels, pairs, edges)
        infos = {int(l): analyze_panel(V, F, np.where(labels == l)[0], p) for l in np.unique(labels)}
        small = sorted([l for l, i in infos.items() if i["width"] < p.min_size_mm], key=lambda l: infos[l]["area"])
        touched, done = set(), False
        for l in small:
            if l in touched:
                continue
            hit = False
            for tier in (0, 1):
                for o, _ln in sorted(nb.get(l, {}).items(), key=lambda kv: -kv[1]):
                    if o in touched:
                        continue
                    i = analyze_panel(V, F, np.where((labels == l) | (labels == o))[0], p)
                    lim = p.max_stretch * (1.0 if tier == 0 else 1.6)
                    if i["disc"] and i["st_p95"] <= lim and (tier == 1 or i["k"] <= max(p.allowed_sides)):
                        labels[labels == l] = o
                        touched |= {l, o}
                        hit = done = True
                        break
                if hit:
                    break
        if not done:
            break
    return relabel(labels, pairs)


def split_by_line3d(V, F, fids, line3d, p):
    """Split a panel by the straight line through two surface points, measured on the flattened piece."""
    info = analyze_panel(V, F, fids, p)
    if not info["disc"] or info["uv"] is None:
        return None
    lv, lf, uv = info["lv"], info["lf"], info["uv"]
    T = lv[lf]

    def to_uv(pt):
        pt = np.asarray(pt, float)
        v0, v1, v2 = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0], pt - T[:, 0]
        d00, d01, d11 = (v0 * v0).sum(1), (v0 * v1).sum(1), (v1 * v1).sum(1)
        d20, d21 = (v2 * v0).sum(1), (v2 * v1).sum(1)
        den = np.maximum(d00 * d11 - d01 * d01, 1e-18)
        v = (d11 * d20 - d01 * d21) / den
        w = (d00 * d21 - d01 * d20) / den
        u = 1 - v - w
        plane_d = np.linalg.norm(v2 - (v[:, None] * v0 + w[:, None] * v1), axis=1)
        score = np.minimum(np.minimum(u, v), w) - 0.01 * plane_d
        k = int(np.argmax(score))
        return u[k] * uv[lf[k, 0]] + v[k] * uv[lf[k, 1]] + w[k] * uv[lf[k, 2]]
    a, b = to_uv(line3d[0]), to_uv(line3d[1])
    d = b - a
    if np.linalg.norm(d) < 1e-9:
        return None
    cen = uv[lf].mean(1) - a
    side = d[0] * cen[:, 1] - d[1] * cen[:, 0] > 0
    return (fids[side], fids[~side]) if side.any() and (~side).any() else None


def apply_ops(V, F, labels, ops, p):
    """Apply agent-decided edits (merge / split) to a face-label array."""
    pairs, _ = face_adjacency(F)
    labels = labels.copy()
    log = []
    for op in ops:
        kind = op.get("op")
        if kind == "merge":
            ids = [int(x) for x in op["panels"]]
            for x in ids[1:]:
                labels[labels == x] = ids[0]
            log.append(f"merged {ids}")
        elif kind == "split":
            lab = int(op["panel"])
            fids = np.where(labels == lab)[0]
            if not len(fids):
                log.append(f"skip split: panel {lab} not found"); continue
            at = float(op.get("at", 0.5))
            ax = op.get("axis", "major")
            cen = face_centroids(V, F, fids)
            if "line3d" in op:
                vec = np.array([1.0, 0, 0])
            elif isinstance(ax, str) and ax in ("major", "minor", "mid"):
                A = pca_axes(cen)
                vec = {"major": A[0], "mid": A[1], "minor": A[2]}[ax]
            elif isinstance(ax, str):
                vec = np.eye(3)["xyz".index(ax)]
            else:
                vec = np.asarray(ax, float)
                vec = vec / max(np.linalg.norm(vec), 1e-12)
            if "line3d" in op:                                  # straight line drawn on the flat piece in the viewer
                r = split_by_line3d(V, F, fids, op["line3d"], p)
            else:
                r = split_field(fids, cen @ vec, at)
            if not r:
                log.append(f"skip split: panel {lab} cannot be split there"); continue
            labels[r[1]] = labels.max() + 1
            log.append(f"split {lab} by drawn line" if "line3d" in op else f"split {lab} along {ax} at {at}")
        else:
            log.append(f"skip unknown op {kind!r}")
        labels = relabel(labels, pairs)
    return relabel(labels, pairs), log


def new_border_edges(F, old, new):
    """Mesh edges that are a panel border now but were inside one panel before (the cuts a plan added)."""
    pairs, edges = face_adjacency(F)
    mask = (old[pairs[:, 0]] == old[pairs[:, 1]]) & (new[pairs[:, 0]] != new[pairs[:, 1]])
    return edges[mask]


def smooth_borders(V, F, labels, iters=8, lam=0.5, mu=-0.53, only_edges=None):
    """Taubin-smooth the cut lines (shared by both panels, so seams stay exact). Junctions stay fixed.
    With `only_edges` (vertex pairs) only the vertices of those new cut lines move, so existing panels stay exactly as they were."""
    pairs, edges = face_adjacency(F)
    d = labels[pairs[:, 0]] != labels[pairs[:, 1]]
    nbrs = {}
    for a, b in edges[d]:
        nbrs.setdefault(int(a), set()).add(int(b))
        nbrs.setdefault(int(b), set()).add(int(a))
    if not nbrs:
        return V
    he = np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    u, cnt = np.unique(he, axis=0, return_counts=True)
    onmesh = set(u[cnt == 1].ravel().tolist())
    mov = [v for v, n in nbrs.items() if len(n) == 2 and v not in onmesh]
    if only_edges is not None:
        near = set(np.unique(np.asarray(only_edges, int)).tolist()) if len(only_edges) else set()
        mov = [v for v in mov if v in near]
    if not mov:
        return V
    V = V.copy()
    for _ in range(iters):
        for f in (lam, mu):
            new = V.copy()
            for v in mov:
                a, b = tuple(nbrs[v])
                new[v] = V[v] + f * (0.5 * (V[a] + V[b]) - V[v])
            V = new
    return V


def repair_bad(V, F, labels, p):
    """Panels that still break the rules and cannot be split are merged into the neighbour that fixes them."""
    pairs, edges = face_adjacency(F)
    for _ in range(p.max_iter):
        labels = relabel(labels, pairs)
        nb = neighbours(V, F, labels, pairs, edges)
        infos = {int(l): analyze_panel(V, F, np.where(labels == l)[0], p) for l in np.unique(labels)}
        bad_ids = sorted([l for l, i in infos.items() if bad(i, p)], key=lambda l: -cost(infos[l], p))
        touched, done = set(), False
        for l in bad_ids:
            if l in touched:
                continue
            for o, _ln in sorted(nb.get(l, {}).items(), key=lambda kv: -kv[1]):
                if o in touched:
                    continue
                i = analyze_panel(V, F, np.where((labels == l) | (labels == o))[0], p)
                if i["disc"] and cost(i, p) < cost(infos[l], p) + cost(infos[o], p) * 0.5 and i["width"] >= 0.0:
                    if not bad(i, p) or cost(i, p) < cost(infos[l], p):
                        labels[labels == l] = o
                        touched |= {l, o}
                        done = True
                        break
        if not done:
            break
    return relabel(labels, pairs)


def dissolve_slivers(V, F, labels, p, max_width=3.0):
    """Last resort for near-collapsed panels that no whole-panel merge can absorb: hand their faces,
    one by one, to the neighbouring panel they share the longest edge with (kept only if that panel stays a disc)."""
    pairs, edges = face_adjacency(F)
    labels = relabel(labels, pairs)
    P = V[F]
    area = 0.5 * np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
    for l in np.unique(labels):
        fids = np.where(labels == l)[0]
        info = analyze_panel(V, F, fids, p)
        if info["width"] >= max_width and info["area"] > 0.0005 * area.sum():
            continue
        for _ in range(len(fids)):
            cur = np.where(labels == l)[0]
            if not len(cur):
                break
            moved = False
            for f in cur:
                share = {}
                for (a, b), e in zip(pairs, edges):
                    if a == f or b == f:
                        o = b if a == f else a
                        if labels[o] != l:
                            share[int(labels[o])] = share.get(int(labels[o]), 0.0) + float(np.linalg.norm(V[e[0]] - V[e[1]]))
                if not share:
                    continue
                tgt = max(share, key=share.get)
                trial = labels.copy()
                trial[f] = tgt
                i = analyze_panel(V, F, np.where(trial == tgt)[0], p)
                rest = np.where(trial == l)[0]
                ok_rest = (not len(rest)) or analyze_panel(V, F, rest, p)["disc"]
                if i["disc"] and ok_rest:
                    labels = trial
                    moved = True
                    break
            if not moved:
                break
    return relabel(labels, pairs)


def minimize_panels(V, F, labels, p, margin=0.95, max_sweeps=40):
    """Merge neighbouring panels whenever the merged panel still obeys every rule (disc or tube with one seam,
    at most 4 corners, stretch within margin x limit). Cheapest merges first, several per sweep."""
    pairs, edges = face_adjacency(F)
    failed = set()
    for _ in range(max_sweeps):
        labels = relabel(labels, pairs)
        nb = neighbours(V, F, labels, pairs, edges)
        cnt = np.bincount(labels)
        cands = []
        for a, ns in nb.items():
            for b in ns:
                if a < b and (a, b, int(cnt[a]), int(cnt[b])) not in failed:
                    cands.append((a, b))
        scored = []
        for a, b in cands:
            i = analyze_panel(V, F, np.where((labels == a) | (labels == b))[0], p)
            if i["disc"] and i["k"] <= max(p.allowed_sides) and i["st_p95"] <= p.max_stretch * margin and i["width"] >= p.min_size_mm:
                scored.append((i["st_p95"], a, b))
            else:
                failed.add((a, b, int(cnt[a]), int(cnt[b])))
        if not scored:
            break
        touched = set()
        for _s, a, b in sorted(scored):
            if a in touched or b in touched:
                continue
            labels[labels == b] = a
            touched |= {a, b}
    return relabel(labels, pairs)
