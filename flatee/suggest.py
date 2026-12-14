"""Tested fixes for an AI agent: every candidate split or merge is applied for real and the pieces it would
create are measured, so the agent picks from outcomes instead of guessing."""
import numpy as np
from shapely.geometry import LineString, Polygon

from .panels import analyze_panel, apply_ops, face_adjacency, neighbours, split_candidates_ex


def issues_of(info, p):
    out = []
    if not info["disc"]:
        out.append("not_a_disc")
    if info["k"] > max(p.allowed_sides):
        out.append("too_many_corners")
    if info["st_p95"] > p.max_stretch:
        out.append("stretch_too_high")
    if info["width"] < p.min_size_mm:
        out.append("too_small")
    return out


def _piece(info, p):
    return dict(faces=int(len(info["fids"])), sides=int(info["k"]), width_mm=round(float(info["width"]), 1),
                stretch_p95=round(float(info["st_p95"]), 3), is_disc=bool(info["disc"]), issues=issues_of(info, p))


def _uv_to_3d(info, pt):
    lv, lf, uv = info["lv"], info["lf"], info["uv"]
    A, B, C = uv[lf[:, 0]], uv[lf[:, 1]], uv[lf[:, 2]]
    v0, v1, v2 = B - A, C - A, np.asarray(pt) - A
    den = v0[:, 0] * v1[:, 1] - v1[:, 0] * v0[:, 1]
    den = np.where(np.abs(den) < 1e-12, 1e-12, den)
    u = (v2[:, 0] * v1[:, 1] - v1[:, 0] * v2[:, 1]) / den
    v = (v0[:, 0] * v2[:, 1] - v2[:, 0] * v0[:, 1]) / den
    k = int(np.argmax(np.minimum(np.minimum(u, v), 1 - u - v)))
    w = 1 - u[k] - v[k]
    return w * lv[lf[k, 0]] + u[k] * lv[lf[k, 1]] + v[k] * lv[lf[k, 2]]


def _line3d(info, normal, thr):
    """Endpoints (3D) of the straight line {x . normal = thr} where it crosses the flattened piece."""
    uv, loop = info["uv"], info["loop"]
    poly = Polygon(uv[loop]).buffer(0)
    d = np.array([-normal[1], normal[0]])
    q = normal * thr
    seg = poly.intersection(LineString([q - d * 1e5, q + d * 1e5]))
    if seg.is_empty:
        return None
    parts = list(seg.geoms) if hasattr(seg, "geoms") else [seg]
    seg = max(parts, key=lambda g: g.length)
    c = np.array(seg.coords)
    if len(c) < 2:
        return None
    pts = [c[0] + (c[-1] - c[0]) * 0.002, c[-1] - (c[-1] - c[0]) * 0.002]     # just inside the outline
    return [_uv_to_3d(info, t).round(3).tolist() for t in pts]


def _score(pieces, p, extra_panels):
    s = 0.0
    for pc in pieces:
        s += 10.0 * len(pc["issues"]) + 10.0 * max(0.0, pc["stretch_p95"] - p.max_stretch) \
            + max(0.0, (p.min_size_mm - pc["width_mm"]) / p.min_size_mm) + max(0, pc["sides"] - max(p.allowed_sides))
    return round(s + 0.05 * extra_panels, 4)


def suggest(st, labels, p, panels=None, top=3):
    V, F = st["V"], st["F"]
    pairs, edges = face_adjacency(F)
    nb = neighbours(V, F, labels, pairs, edges)
    infos = {int(l): analyze_panel(V, F, np.where(labels == l)[0], p) for l in np.unique(labels)}
    targets = [int(x) for x in panels] if panels else [l for l, i in infos.items() if issues_of(i, p)]
    report = []
    for l in targets:
        info = infos[l]
        cands = []
        for a, b, (kind, vec, thr) in split_candidates_ex(V, F, info, p):
            if kind == "uv":
                l3 = _line3d(info, vec, thr)
                if l3 is None:
                    continue
                op = {"op": "split", "panel": l, "line3d": l3}
            else:
                op = {"op": "split", "panel": l, "axis": [round(float(x), 6) for x in vec], "at": thr}
            cands.append(op)
        for o in sorted(nb.get(l, {}), key=lambda k: -nb[l][k]):
            cands.append({"op": "merge", "panels": sorted([l, int(o)])})
        scored = []
        for op in cands:
            new, _ = apply_ops(V, F, labels, [op], p)
            touched = set(new[(labels == l) | (np.isin(labels, op.get("panels", [])))])
            pieces = [_piece(analyze_panel(V, F, np.where(new == t)[0], p), p) for t in sorted(int(x) for x in touched)]
            n_before = 1 if op["op"] == "split" else 2
            scored.append(dict(op=op, result=pieces, resolves=not any(pc["issues"] for pc in pieces),
                               score=_score(pieces, p, len(pieces) - n_before)))
        scored.sort(key=lambda c: c["score"])
        seen, best = set(), []
        for c in scored:                               # drop near-duplicates (same piece sizes and metrics)
            key = tuple((pc["faces"], pc["stretch_p95"]) for pc in c["result"])
            if key not in seen:
                seen.add(key)
                best.append(c)
            if len(best) >= top:
                break
        report.append(dict(panel=l, issues=issues_of(info, p), metrics=_piece(info, p), neighbours={str(k): round(v, 1) for k, v in nb.get(l, {}).items()},
                           candidates=best))
    return dict(rules=dict(max_stretch=p.max_stretch, min_size_mm=p.min_size_mm, sides=list(p.allowed_sides)), panels=report)
