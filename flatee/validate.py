"""Rule checks for a pattern (used by the CLI, CI and the AI agent loop)."""
import numpy as np

from .panels import stretch, tri_areas, wpercentile
from .params import Params


def validate(pattern, p: Params = None):
    p = p or Params.from_dict(pattern.get("meta", {}).get("params"))
    v = []
    if pattern.get("format") != "flatee.pattern":
        return [dict(rule="format", panel=None, detail="not a flatee.pattern file")]
    pos_all = {}
    for pn in pattern["panels"]:
        pid = pn["id"]
        P = np.array(pn["positions3d"]).reshape(-1, 3)
        UV = np.array(pn["uv"]).reshape(-1, 2)
        Fc = np.array(pn["faces"]).reshape(-1, 3)
        pos_all[pid] = P
        if Fc.size and Fc.max() >= len(P):
            v.append(dict(rule="indices", panel=pid, detail="face index out of range")); continue
        if pn["sides"] not in p.allowed_sides:
            v.append(dict(rule="sides", panel=pid, detail=f"{pn['sides']} sides, allowed {list(p.allowed_sides)}"))
        if not pn["is_disc"]:
            v.append(dict(rule="disc", panel=pid, detail="panel is not a flattenable disc")); continue
        if pn["width_mm"] < p.min_size_mm:
            v.append(dict(rule="min_size", panel=pid, detail=f"width {pn['width_mm']} mm < {p.min_size_mm} mm"))
        a = 0.5 * ((UV[Fc[:, 1], 0] - UV[Fc[:, 0], 0]) * (UV[Fc[:, 2], 1] - UV[Fc[:, 0], 1])
                   - (UV[Fc[:, 2], 0] - UV[Fc[:, 0], 0]) * (UV[Fc[:, 1], 1] - UV[Fc[:, 0], 1]))
        pos, neg = a[a > 0].sum(), -a[a < 0].sum()
        if min(pos, neg) > 0.01 * (pos + neg):
            v.append(dict(rule="foldover", panel=pid, detail=f"{min(pos, neg) / (pos + neg):.1%} of the piece is folded over itself"))
        st = stretch(P, Fc, UV)
        p95 = wpercentile(st, tri_areas(P, Fc))
        if p95 > p.max_stretch:
            v.append(dict(rule="stretch", panel=pid, detail=f"p95 stretch {p95:.3f} > {p.max_stretch}"))
    for s in pattern["seams"]:
        A, B = pos_all[s["a"]], pos_all[s["b"]]
        for e in s["edges"]:
            ea = np.sort(np.round(A[[e[0], e[1]]], 2), axis=0)
            eb = np.sort(np.round(B[[e[2], e[3]]], 2), axis=0)
            if not np.allclose(ea, eb, atol=0.02):
                v.append(dict(rule="seam", panel=s["a"], detail=f"seam edge mismatch with panel {s['b']}")); break
    return v
