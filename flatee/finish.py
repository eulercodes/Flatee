"""Pattern finishing: grain alignment, seam allowance or glue tabs, notches, labels and sheet layout.

Works on a pattern dict (finished geometry in `uv` / `positions3d`) and can be re-run after rescaling.
"""
import numpy as np
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import unary_union

from .params import Params
from .panels import local_frames, tri_areas

UP = {"z": (0, 0, 1.0), "y": (0, 1.0, 0), "x": (1.0, 0, 0)}


def _poly(pts):
    p = Polygon(pts)
    if not p.is_valid:
        p = p.buffer(0)
    if isinstance(p, MultiPolygon):
        p = max(p.geoms, key=lambda g: g.area)
    return p


def _largest(g):
    return max(g.geoms, key=lambda x: x.area) if isinstance(g, MultiPolygon) else g


def grain_dir_2d(P3, F, uv, direction):
    """Where a 3D direction points on the flat piece (area-weighted over its triangles)."""
    P = P3[F]
    e1 = P[:, 1] - P[:, 0]
    e1n = e1 / np.maximum(np.linalg.norm(e1, axis=1), 1e-12)[:, None]
    n = np.cross(e1, P[:, 2] - P[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
    e2 = np.cross(n, e1n)
    d = np.asarray(direction, float)
    ut = d[None, :] - (n @ d)[:, None] * n
    ul = np.stack([(ut * e1n).sum(1), (ut * e2).sum(1)], 1)
    X, Y = local_frames(P3, F)
    U = uv[F]
    Ds = np.stack([U[:, 1] - U[:, 0], U[:, 2] - U[:, 0]], 2)
    Dx = np.stack([np.stack([X[:, 1] - X[:, 0], Y[:, 1] - Y[:, 0]], 1),
                   np.stack([X[:, 2] - X[:, 0], Y[:, 2] - Y[:, 0]], 1)], 2) + 1e-12 * np.eye(2)
    g = np.einsum("fij,fj->fi", Ds @ np.linalg.inv(Dx), ul)
    w = tri_areas(P3, F)
    tot = (g * w[:, None]).sum(0)
    q = np.linalg.norm(tot) / max((np.linalg.norm(ul, axis=1) * w).sum(), 1e-12)
    return (tot / np.linalg.norm(tot) if np.linalg.norm(tot) > 1e-9 else None), float(q)


def _rot(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, -s], [s, c]])


def _chains(edges):
    adj = {}
    for a, b in edges:
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    seen, out = set(), []
    for s in [v for v, n in adj.items() if len(n) == 1] + list(adj):
        if s in seen:
            continue
        path, cur = [s], s
        seen.add(s)
        while True:
            nxt = [n for n in adj[cur] if n not in seen]
            if not nxt:
                break
            cur = nxt[0]
            path.append(cur)
            seen.add(cur)
        out.append(path)
    return out


def _along(pts, s_vals, t):
    i = int(np.clip(np.searchsorted(s_vals, t) - 1, 0, len(pts) - 2))
    seg = max(s_vals[i + 1] - s_vals[i], 1e-12)
    f = (t - s_vals[i]) / seg
    p = pts[i] * (1 - f) + pts[i + 1] * f
    d = pts[i + 1] - pts[i]
    return p, d / max(np.linalg.norm(d), 1e-12)


def finish_pattern(pat, p: Params, log=print):
    panels = pat["panels"]
    up_vec = UP.get(p.grain_from) if p.grain_from != "up" else UP.get(pat["meta"].get("up", "z"))
    target = np.array([1.0, 0.0]) if p.grain_axis == "x" else np.array([0.0, -1.0])
    sa = p.seam_allowance_mm if p.mode == "sew" else 0.0
    local = []
    for pn in panels:
        P3 = np.array(pn["positions3d"]).reshape(-1, 3)
        F = np.array(pn["faces"]).reshape(-1, 3)
        uv = np.array(pn["uv"]).reshape(-1, 2)
        uv = uv - uv.mean(0)
        g, q = grain_dir_2d(P3, F, uv, up_vec) if pn["is_disc"] else (None, 0.0)
        if g is None or q < 0.15:                       # grain direction is degenerate here: use the long axis
            ax = np.linalg.svd(uv, full_matrices=False)[2][0]
            g = ax
        ang = np.arctan2(target[1], target[0]) - np.arctan2(g[1], g[0])
        uv = uv @ _rot(ang).T
        b = pn["boundary"]
        fin = _poly(uv[b]).simplify(0.1, preserve_topology=True) if b else Polygon()
        local.append(dict(uv=uv, fin=fin, P3=P3))
    # seams -> chains on each panel, with consistent 3D parametrisation on both sides
    mirror = pat["meta"].get("mirror")
    n_half = mirror["half_panels"] if mirror else None
    first = {}                                   # a mirrored seam gets the same S number as the seam it mirrors
    count = 0
    for s in pat["seams"]:
        twin_key = None
        if n_half is not None and s["a"] >= n_half and s["b"] >= n_half:
            twin_key = (s["a"] - n_half, s["b"] - n_half, s.get("kind", "seam"))
        if twin_key in first:
            s["id"] = first[twin_key].pop(0)
            continue
        count += 1
        s["id"] = count
        if n_half is not None and s["a"] < n_half and s["b"] < n_half:
            first.setdefault((s["a"], s["b"], s.get("kind", "seam")), []).append(count)

    def pid(k):
        mo = panels[k].get("mirror_of")
        return f"{mo}'" if mo is not None else str(k)
    marks = {i: [] for i in range(len(panels))}
    tabs_src = {i: [] for i in range(len(panels))}
    for s in pat["seams"]:
        for side, (k0, k1) in ((s["a"], (0, 1)), (s["b"], (2, 3))):
            other = s["b"] if side == s["a"] else s["a"]
            P3, uv = local[side]["P3"], local[side]["uv"]
            for path in _chains([(e[k0], e[k1]) for e in s["edges"]]):
                if len(path) < 2:
                    continue
                a3, z3 = np.round(P3[path[0]], 3), np.round(P3[path[-1]], 3)
                if tuple(a3) > tuple(z3):
                    path = path[::-1]
                c3 = P3[path]
                sv = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c3, axis=0), axis=1))]
                L = float(sv[-1])
                pts = uv[path]
                if L < (8 if s.get("kind") == "dart" else 20):          # short darts still need marks
                    continue
                if p.mode == "glue" and side == s["a"]:
                    tabs_src[side].append((s["id"], other, pts))
                n = max(1, int(round(L / p.notch_spacing_mm)))
                for k in range(n):
                    pt, tg = _along(pts, sv, L * (k + 0.5) / n)
                    marks[side].append(dict(seam=s["id"], other=pid(other), kind=s.get("kind", "seam"), pt=pt, tg=tg, count=1 + s["id"] % 3,
                                            label=(k == n // 2)))
    out_items = []
    for i, pn in enumerate(panels):
        fin = local[i]["fin"]
        tabs = []
        if p.mode == "glue" and not fin.is_empty:
            ring = fin.buffer(p.tab_width_mm, join_style=2, mitre_limit=2.0).difference(fin)
            for sid, other, pts in tabs_src[i]:
                t = ring.intersection(LineString(pts).buffer(p.tab_width_mm * 0.9, cap_style=2))
                for g in (t.geoms if hasattr(t, "geoms") else [t]):
                    if g.area > 1 and g.geom_type == "Polygon":
                        tabs.append((sid, other, g))
            cut = _largest(unary_union([fin] + [t[2] for t in tabs])) if tabs else fin
        else:
            cut = _largest(fin.buffer(sa, join_style=2, mitre_limit=3.0)) if sa > 0 else fin
        notches, labels = [], []
        for m in marks[i]:
            nrm = np.array([-m["tg"][1], m["tg"][0]])
            if fin.contains(Point(m["pt"] + nrm * 1.0)):
                nrm = -nrm
            depth = min(0.6 * sa, 5.0) if sa >= 4 else 3.0
            for j in range(m["count"]):
                c = m["pt"] + m["tg"] * (j - (m["count"] - 1) / 2) * 3.0
                q = c + nrm * (sa if sa >= 4 else 0.0)
                q2 = q - nrm * depth if sa >= 4 else q + nrm * depth
                notches.append(dict(seam=m["seam"], a=q.tolist(), b=q2.tolist()))
            if m["label"]:
                txt = f"dart S{m['seam']}" if m["kind"] == "dart" else f"S{m['seam']}\u2192#{m['other']}"
                labels.append(dict(text=txt, at=(m["pt"] - nrm * 5.0).tolist(), size=2.8))
        rp = fin.representative_point() if not fin.is_empty else Point(0, 0)
        # grain line: longest chord through the representative point along the grain direction
        d = target
        grain = None
        if not fin.is_empty:
            inner = fin.buffer(-3.0)
            inner = _largest(inner) if not inner.is_empty else fin
            line = LineString([(rp.x - d[0] * 5000, rp.y - d[1] * 5000), (rp.x + d[0] * 5000, rp.y + d[1] * 5000)])
            seg = inner.intersection(line)
            if not seg.is_empty:
                segs = list(seg.geoms) if hasattr(seg, "geoms") else [seg]
                seg = max(segs, key=lambda g: g.length)
                if seg.length >= 15:
                    c = np.array(seg.centroid.coords[0])
                    h = min(seg.length * 0.4, 400.0)
                    grain = [(c - d * h).tolist(), (c + d * h).tolist()]
        W, H = (fin.bounds[2] - fin.bounds[0], fin.bounds[3] - fin.bounds[1]) if not fin.is_empty else (0, 0)
        out_items.append(dict(fin=fin, cut=cut, tabs=tabs, notches=notches, labels=labels, grain=grain,
                              rp=(rp.x, rp.y), size=(W, H)))
    # layout (shelf packing of cut outlines, header space on top)
    margin = p.sheet_margin_mm
    header = 46.0
    bounds = [it["cut"].bounds for it in out_items]
    dims = [(b[2] - b[0], b[3] - b[1]) for b in bounds]
    total = sum((w + margin) * (h + margin) for w, h in dims)
    width = max(np.sqrt(total) * 1.35, max(w for w, _ in dims) + 2 * margin, 420.0)
    x, y, row_h = margin, header, 0.0
    offs = {}
    is_twin = [pn.get("mirror_of") is not None for pn in panels]
    order = [int(i) for i in np.argsort([-h for _, h in dims]) if not is_twin[i]]
    print_height = None
    print_width = 0.0
    if any(is_twin):                              # mirrored twins go below the pieces that are actually printed
        order_twins = [int(i) for i in np.argsort([-h for _, h in dims]) if is_twin[i]]
    else:
        order_twins = []
    for phase, ids in ((0, order), (1, order_twins)):
        if phase == 1 and ids:
            print_height = y + row_h + margin + 30.0
            x, y, row_h = margin, y + row_h + margin + 30.0, 0.0
        for i in ids:
            w, h = dims[i]
            if x + w + margin > width and x > margin:
                x, y, row_h = margin, y + row_h + margin + 8.0, 0.0
            offs[i] = (x - bounds[i][0], y - bounds[i][1])
            if phase == 0:
                print_width = max(print_width, x + w + margin)
            x += w + margin
            row_h = max(row_h, h)
    height = y + row_h + margin + 30.0
    if print_height is None:
        print_height = height

    def sh(pt, o):
        return [round(float(pt[0] + o[0]), 2), round(float(pt[1] + o[1]), 2)]

    def ring(poly, o):
        return [sh(c, o) for c in list(poly.exterior.coords)[:-1]] if not poly.is_empty else []
    for i, pn in enumerate(panels):
        it, o = out_items[i], offs[i]
        uv = local[i]["uv"] + np.array(o)
        pn["uv"] = np.round(uv, 3).ravel().tolist()
        pn["outline"] = ring(it["fin"], o)
        pn["cut"] = ring(it["cut"], o)
        pn["tabs"] = [dict(seam=t[0], other=t[1], poly=ring(t[2], o)) for t in it["tabs"]]
        pn["notches"] = [dict(seam=n["seam"], a=sh(n["a"], o), b=sh(n["b"], o)) for n in it["notches"]]
        pn["labels"] = [dict(text=l["text"], at=sh(l["at"], o), size=l["size"]) for l in it["labels"]]
        pn["grain"] = [sh(g, o) for g in it["grain"]] if it["grain"] else None
        pn["label_at"] = sh(it["rp"], o)
        pn["size_mm"] = dict(finished=[round(it["size"][0], 1), round(it["size"][1], 1)],
                             cut=[round(dims[i][0], 1), round(dims[i][1], 1)])
        pn["boundary_len_mm"] = round(float(it["fin"].length), 1)
    pat["sheet"] = dict(width=round(float(width), 1), height=round(float(height), 1), print_height=round(float(print_height), 1),
                     print_width=round(float(max(print_width, 420.0) if any(is_twin) else width), 1))
    pat["meta"]["finish"] = dict(mode=p.mode, seam_allowance_mm=sa, tab_width_mm=p.tab_width_mm,
                                 grain_axis=p.grain_axis, grain_from=p.grain_from, notch_spacing_mm=p.notch_spacing_mm)
    for s in pat["seams"]:
        s["notch_count"] = 1 + s["id"] % 3
    return pat


def rescale(pat, f):
    """Uniformly scale a finished pattern (flattening is scale-invariant); call finish_pattern afterwards."""
    for pn in pat["panels"]:
        for k in ("positions3d", "uv"):
            pn[k] = [round(v * f, 3) for v in pn[k]]
        pn["area_mm2"] = round(pn["area_mm2"] * f * f, 2)
        pn["width_mm"] = round(pn["width_mm"] * f, 2)
    for s in pat["seams"]:
        s["length_mm"] = round(s["length_mm"] * f, 1)
    m = pat["meta"]
    m["bbox_mm"] = [round(v * f, 1) for v in m["bbox_mm"]]
    st = m["stats"]
    st["total_area_mm2"] = round(st["total_area_mm2"] * f * f, 1)
    st["min_width_mm"] = round(st["min_width_mm"] * f, 2)
    if "size" in m:
        m["size"]["final_mm"] = [round(v * f, 1) for v in m["size"]["final_mm"]]
        m["size"]["scale"] = [round(v * f, 4) for v in m["size"]["scale"]]
    return pat


def pattern_sizes(pat):
    """Everything about sizes in one dict: model, scale, sheet, per-piece finished and cut sizes."""
    m = pat["meta"]
    pieces = [dict(id=pn["id"], sides=pn["sides"], finished_mm=pn["size_mm"]["finished"], cut_mm=pn["size_mm"]["cut"],
                   area_cm2=round(pn["area_mm2"] / 100, 1)) for pn in pat["panels"]]
    return dict(model=m.get("size"), sheet_mm=[pat["sheet"]["width"], pat["sheet"]["height"]], pieces=pieces,
                total_area_cm2=round(sum(x["area_cm2"] for x in pieces), 1))
