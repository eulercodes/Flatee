"""Discrete curvature heatmap (0 = flat/developable, 1 = strongly doubly curved)."""
import numpy as np
from scipy import sparse


def edge_counts(F):
    e = np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    return np.unique(e, axis=0, return_counts=True)


def curvature(V, F, ref_radius=100.0, smooth=2):
    """Returns (score[0..1] per vertex, angle_defect per vertex)."""
    n = len(V)
    P = V[F]
    ang = np.zeros((len(F), 3))
    cot = np.zeros((len(F), 3))
    for k in range(3):
        a, b = P[:, (k + 1) % 3] - P[:, k], P[:, (k + 2) % 3] - P[:, k]
        dot, cr = (a * b).sum(1), np.linalg.norm(np.cross(a, b), axis=1)
        ang[:, k] = np.arctan2(cr, dot)
        cot[:, k] = dot / np.maximum(cr, 1e-12)
    area = 0.5 * np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
    Av = np.maximum(np.bincount(F.ravel(), weights=np.repeat(area / 3, 3), minlength=n), 1e-12)
    angsum = np.bincount(F.ravel(), weights=ang.ravel(), minlength=n)
    u, cnt = edge_counts(F)
    bnd = np.zeros(n, bool)
    bnd[u[cnt == 1].ravel()] = True
    defect = np.where(bnd, np.pi - angsum, 2 * np.pi - angsum)
    K = defect / Av
    rows, cols, vals = [], [], []
    for k in range(3):
        j, l = F[:, (k + 1) % 3], F[:, (k + 2) % 3]
        w = 0.5 * cot[:, k]
        rows += [j, l]; cols += [l, j]; vals += [w, w]
    W = sparse.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n)).tocsr()
    Hv = W @ V - sparse.diags(np.asarray(W.sum(1)).ravel()) @ V
    H = np.linalg.norm(Hv, axis=1) / (2 * Av)
    raw = ref_radius * (np.sqrt(np.abs(K)) + 0.25 * H)   # Gaussian term drives distortion, mean term adds bend
    e = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    A = sparse.coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n))
    A = ((A + A.T) > 0).astype(float).tocsr()
    if bnd.any() and (~bnd).any():          # boundary estimates are one-sided: borrow from interior neighbours
        good = (~bnd).astype(float)
        num, den = A @ (raw * good), A @ good
        fill = np.where(den > 0, num / np.maximum(den, 1e-12), 0)
        raw = np.where(bnd, fill, raw)
    s = np.clip(raw, 0, 1)
    S = sparse.diags(1 / np.maximum(np.asarray(A.sum(1)).ravel(), 1)) @ (A + sparse.eye(n))
    S = sparse.diags(1 / np.asarray(S.sum(1)).ravel()) @ S
    for _ in range(smooth):
        s = S @ s
    return s, defect
