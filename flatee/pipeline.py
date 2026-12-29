"""End-to-end pipeline: prepare -> segment -> flatten -> pattern dict."""
import datetime
import json
from pathlib import Path

import numpy as np
import trimesh

from . import __version__
from .curvature import curvature
from .panels import (analyze_panel, dissolve_slivers, face_adjacency, fill_holes, grow, minimize_panels, neighbours, refine, relabel, smooth_borders)
from .params import Params
from .finish import finish_pattern
from .mirror import choose_plane, clip_half, expand
from .prep import apply_size, clean_manifold, regularize, decimate, flatten_small_features, load_mesh, outer_skin, surface_only, taubin


def prepare(path, p: Params, log=print):
    mesh = load_mesh(path, p.unit_scale)
    log(f"loaded {len(mesh.faces)} faces")
    Vs, size = apply_size(np.asarray(mesh.vertices, float), p, log)
    mesh = trimesh.Trimesh(Vs, np.asarray(mesh.faces), process=False)
    mesh, info = surface_only(mesh, p.small_part_frac)
    mesh, skin = outer_skin(mesh, p.skin, p.skin_rays, log)
    info["skin"] = skin
    V, F = np.asarray(mesh.vertices, float), np.asarray(mesh.faces, int)
    log(f"surface only: {len(F)} faces ({info['enclosed_shells_removed']} enclosed shells, "
        f"{info['tiny_shells_removed']} tiny shells removed)")
    V, F = decimate(V, F, p.work_faces)
    s, _ = curvature(V, F, p.ref_radius_mm)
    V, nsm = flatten_small_features(V, F, s, p.min_feature_mm)
    if nsm:
        log(f"flattened {nsm} vertices of small high-curvature features")
    if p.smooth_iters:
        V = taubin(V, F, p.smooth_iters)
        log(f"smoothed bumps ({p.smooth_iters} Taubin passes)")
    V, F = decimate(V, F, p.target_faces)
    V, F = clean_manifold(V, F)
    V, F, rinfo = regularize(V, F, p.regularize_iters, p.crease_deg)
    if rinfo:
        log(f"regularized mesh: {rinfo['flips']} edge flips, triangle quality median {rinfo['quality_median'][0]} -> {rinfo['quality_median'][1]}, "
            f"worst 10% {rinfo['quality_p10'][0]} -> {rinfo['quality_p10'][1]}")
    log(f"decimated to {len(F)} faces / {len(V)} vertices")
    mirror = None
    if p.mirror != "off":
        try:
            plane = choose_plane(V, F, p.mirror)
        except ValueError as e:
            raise SystemExit(f"error: {e}")
        if plane is None:
            log("no mirror symmetry found: cutting the whole model")
        else:
            ax, off, err = plane
            V, F = clip_half(V, F, ax, off)
            mirror = dict(axis=int(ax), offset=float(off), error=round(err, 4))
            log(f"mirror symmetric about {'xyz'[ax]} = {off:.1f} mm ({err:.2%} deviation): cutting one half of {len(F)} faces")
    score, defect = curvature(V, F, p.ref_radius_mm)
    return dict(V=V, F=F, score=score, defect=defect, prep=info, source=Path(path).name, size=size, mirror=mirror)


def auto_segment(st, p: Params):
    lab = grow(st["F"], st["defect"], len(st["V"]), p.curv_budget, st["V"], p.crease_deg)
    labels = refine(st["V"], st["F"], fill_holes(st["V"], st["F"], lab), p)
    if p.minimize:
        labels = minimize_panels(st["V"], st["F"], labels, p)
    return settle(st, labels, p)


def settle(st, labels, p, new_edges=None, repair=True):
    """Smooth the cut lines (only the `new_edges` when given), then re-check the rules on the smoothed
    geometry (smoothing can squeeze tiny panels). With repair=False the labels are left exactly as they are."""
    st["V"] = smooth_borders(st["V"], st["F"], labels, only_edges=new_edges)
    if not repair:
        return labels
    for _ in range(2):                                    # splits and merges again on the smoothed geometry
        labels = refine(st["V"], st["F"], labels, p)
    labels = dissolve_slivers(st["V"], st["F"], labels, p)
    return drop_slivers(st, labels, p)


def drop_slivers(st, labels, p, frac=0.002):
    """Remove leftover specks (a few mm2) that break the rules and cannot be joined to any neighbour."""
    V, F = st["V"], st["F"]
    P = V[F]
    area = 0.5 * np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
    keep = np.ones(len(F), bool)
    for l in np.unique(labels):
        fids = np.where(labels == l)[0]
        i = analyze_panel(V, F, fids, p)
        if (i["width"] < p.min_size_mm or i["st_p95"] > p.max_stretch) and area[fids].sum() < frac * area.sum():
            keep[fids] = False
    if keep.all():
        return labels
    st["F"] = F[keep]
    pairs, _ = face_adjacency(st["F"])
    return relabel(labels[keep], pairs)


def _pack(items, margin):
    """Shelf-pack rotated panel outlines. items: list of (w, h). Returns offsets and sheet size."""
    total = sum((w + margin) * (h + margin) for w, h in items)
    width = max(np.sqrt(total) * 1.35, max(w for w, _ in items) + 2 * margin)
    order = np.argsort([-h for _, h in items])
    x = y = margin
    row_h = 0.0
    off = {}
    for i in order:
        w, h = items[i]
        if x + w + margin > width and x > margin:
            x, y, row_h = margin, y + row_h + margin, 0.0
        off[int(i)] = (x, y)
        x += w + margin
        row_h = max(row_h, h)
    return off, float(width), float(y + row_h + margin)


def expanded(st, labels):
    """(V, F, score, labels, n_half) of the full model: the half plus its mirror image, or the model itself."""
    mir = st.get("mirror")
    if not mir:
        return st["V"], st["F"], st["score"], labels, None
    V, F, lab, n, src = expand(st["V"], st["F"], labels, mir["axis"], mir["offset"])
    return V, F, st["score"][src], lab, n


def build_pattern(st, labels, p: Params, name="model"):
    V, F, score, labels, n_half = expanded(st, labels)
    pairs, edges = face_adjacency(F)
    ids = [int(l) for l in np.unique(labels)]
    infos = {l: analyze_panel(V, F, np.where(labels == l)[0], p, cap=True) for l in ids}
    rot, sizes = {}, []
    for l in ids:
        i = infos[l]
        if i["uv"] is None:
            rot[l] = None; sizes.append((i["width"], i["width"])); continue
        c = i["uv"] - i["uv"].mean(0)
        ax = np.linalg.svd(c, full_matrices=False)[2]
        R = ax                                   # rows: major, minor (rotation, det may be -1 -> fix)
        if np.linalg.det(R) < 0:
            R = R * np.array([[1], [-1]])
        q = c @ R.T
        q[:, 1] *= -1                            # y-down sheets show the outside of the fabric
        rot[l] = q - q.min(0)
        sizes.append(tuple(rot[l].max(0)))
    off, W, H = _pack(sizes, p.sheet_margin_mm)
    gmap = {}
    panels = []
    for n, l in enumerate(ids):
        i = infos[l]
        used = i["used"]
        gmap[l] = (n, used)
        uv = rot[l] + np.array(off[n]) if rot[l] is not None else np.zeros((len(i["used_ext"]), 2))
        loop = i["loop"] or []
        panels.append(dict(
            id=n, sides=int(i["k"]), synthetic_corners=bool(i["synthetic"]), corners_capped=bool(i["capped"]), is_disc=bool(i["disc"]),
            area_mm2=round(i["area"], 2), width_mm=round(i["width"], 2),
            stretch_p95=round(i["st_p95"], 4), stretch_max=round(i["st_max"], 4),
            positions3d=np.round(V[i["used_ext"]], 3).ravel().tolist(),
            uv=np.round(uv, 3).ravel().tolist(),
            faces=i["lf"].ravel().tolist(),
            curvature=np.round(score[i["used_ext"]], 3).tolist(),
            face_stretch=np.round(i["face_st"], 2).tolist() if i.get("face_st") is not None else [],
            boundary=[int(x) for x in loop], corners=[int(x) for x in i["corners"]],
        ))
    seams = {}
    d = labels[pairs[:, 0]] != labels[pairs[:, 1]]
    for (fa, fb), e in zip(pairs[d], edges[d]):
        la, lb = int(labels[fa]), int(labels[fb])
        if la > lb:
            la, lb = lb, la
        na, ua = gmap[la]
        nb_, ub = gmap[lb]
        rec = [int(np.searchsorted(ua, e[0])), int(np.searchsorted(ua, e[1])),
               int(np.searchsorted(ub, e[0])), int(np.searchsorted(ub, e[1]))]
        seams.setdefault((na, nb_), []).append(rec)
    seam_list = [dict(a=a, b=b, edges=v, length_mm=0.0, kind="seam") for (a, b), v in sorted(seams.items())]
    for n, l in enumerate(ids):                  # tubes and darts are cut open and join themselves
        for sl in infos[l]["slits"]:
            ss = sl["pairs"]
            seam_list.append(dict(a=n, b=n, edges=[[ss[k][0], ss[k + 1][0], ss[k][1], ss[k + 1][1]] for k in range(len(ss) - 1)],
                                  length_mm=0.0, kind="closing" if sl["kind"] == "tube" else "dart"))
    # real seam lengths
    for s_ in seam_list:
        pa = np.array(panels[s_["a"]]["positions3d"]).reshape(-1, 3)
        s_["length_mm"] = round(float(sum(np.linalg.norm(pa[e[0]] - pa[e[1]]) for e in s_["edges"])), 1)
    if n_half is not None:
        for k in range(n_half):
            panels[k]["has_mirror"] = True
            panels[k + n_half]["mirror_of"] = k
    stats = dict(panels=len(panels), faces=int(len(F)),
                 sides={str(k): int(sum(1 for x in panels if x["sides"] == k)) for k in sorted({x["sides"] for x in panels})},
                 max_stretch_p95=round(max(x["stretch_p95"] for x in panels), 4),
                 min_width_mm=round(min(x["width_mm"] for x in panels), 2),
                 total_area_mm2=round(sum(x["area_mm2"] for x in panels), 1),
                 capped_panels=sum(1 for x in panels if x["corners_capped"]))
    bb = np.ptp(V, axis=0)
    pat = dict(format="flatee.pattern", version=1, units="mm",
                meta=dict(name=name, source=st.get("source"), generator=f"flatee {__version__}",
                          created=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                          params=p.to_dict(), stats=stats, bbox_mm=np.round(bb, 1).tolist(), up=p.up, size=st.get("size"), mirror=(dict(st["mirror"], half_panels=n_half) if n_half is not None else None)),
                sheet=dict(width=round(W, 2), height=round(H, 2)), panels=panels, seams=seam_list)
    return finish_pattern(pat, p)


def analysis(st, labels, p: Params):
    """Compact report for an AI agent: per-panel metrics, neighbours, issues and hotspots."""
    V, F, score = st["V"], st["F"], st["score"]
    pairs, edges = face_adjacency(F)
    nb = neighbours(V, F, labels, pairs, edges)
    out = []
    fscore = score[F].mean(1)
    for l in np.unique(labels):
        fids = np.where(labels == l)[0]
        i = analyze_panel(V, F, fids, p)
        pts = V[F[fids]].reshape(-1, 3)
        issues = []
        if not i["disc"]:
            issues.append("not_a_disc")
        if i["k"] > max(p.allowed_sides):
            issues.append("too_many_corners")
        if i["st_p95"] > p.max_stretch:
            issues.append("stretch_too_high")
        if i["width"] < p.min_size_mm:
            issues.append("too_small")
        out.append(dict(
            id=int(l), faces=int(len(fids)), area_mm2=round(i["area"], 1), width_mm=round(i["width"], 1),
            sides=int(i["k"]), is_disc=bool(i["disc"]), stretch_p95=round(i["st_p95"], 3),
            mean_curvature=round(float(fscore[fids].mean()), 3),
            centroid=np.round(pts.mean(0), 1).tolist(), bbox_min=np.round(pts.min(0), 1).tolist(),
            bbox_max=np.round(pts.max(0), 1).tolist(),
            neighbours={str(k): round(v, 1) for k, v in sorted(nb.get(int(l), {}).items())}, issues=issues))
    hi = np.argsort(-score)[:10]
    return dict(params=p.to_dict(), source=st.get("source"),
                heatmap=dict(mean=round(float(score.mean()), 3), p90=round(float(np.percentile(score, 90)), 3),
                             hottest_points_mm=np.round(V[hi], 1).tolist()),
                panels=out, open_issues=sum(1 for x in out if x["issues"]))


def save_state(path, st, labels, p):
    np.savez_compressed(path, V=st["V"], F=st["F"], score=st["score"], defect=st["defect"], labels=labels,
                        meta=json.dumps(dict(params=p.to_dict(), source=st.get("source"), prep=st.get("prep"), size=st.get("size"), mirror=st.get("mirror"))))


def load_state(path):
    z = np.load(path, allow_pickle=False)
    meta = json.loads(str(z["meta"]))
    st = dict(V=z["V"], F=z["F"], score=z["score"], defect=z["defect"], source=meta.get("source"), prep=meta.get("prep"), size=meta.get("size"), mirror=meta.get("mirror"))
    return st, z["labels"], Params.from_dict(meta["params"])
