"""Nest the cut outlines on a roll of fabric of a given width and report the length needed."""
from pathlib import Path

from shapely.geometry import Polygon

from .sheet import panel_svg


def nest(pat, width_mm, gap_mm=6.0, edge_mm=10.0):
    """Shelf nesting, grain along the roll length (y). One of each piece. Returns offsets, length and utilisation."""
    items = []
    for pn in pat["panels"]:
        if pn["cut"]:
            xs = [p[0] for p in pn["cut"]]
            ys = [p[1] for p in pn["cut"]]
            items.append((pn["id"], min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)))
    usable = width_mm - 2 * edge_mm
    too_wide = [i for i in items if i[3] > usable]
    if too_wide:
        raise ValueError("fabric width %.0f mm is too narrow for part(s) %s (widest cut piece %.0f mm + edges)"
                         % (width_mm, [i[0] for i in too_wide], max(i[3] for i in items)))
    items.sort(key=lambda t: -t[4])
    offsets, shelves = {}, []                     # shelf = [y, height, x_used]
    for pid, x0, y0, w, h in items:
        for sh in shelves:
            if sh[2] + w <= usable and h <= sh[1]:
                offsets[pid] = (edge_mm + sh[2] - x0, sh[0] - y0)
                sh[2] += w + gap_mm
                break
        else:
            y = edge_mm if not shelves else shelves[-1][0] + shelves[-1][1] + gap_mm
            shelves.append([y, h, w + gap_mm])
            offsets[pid] = (edge_mm - x0, y - y0)
    length = shelves[-1][0] + shelves[-1][1] + edge_mm if shelves else 0.0
    area = sum(Polygon(pn["cut"]).buffer(0).area for pn in pat["panels"] if pn["cut"])
    return dict(width=float(width_mm), length=float(length), offsets=offsets,
                utilisation=float(area / (width_mm * length)) if length else 0.0,
                metres=length / 1000.0, yards=length / 914.4)


def write_nest_svg(pat, res, path):
    W, L = res["width"], res["length"]
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{L}mm" viewBox="0 0 {W} {L}" font-family="Arial, Helvetica, sans-serif">',
         f'<rect width="{W}" height="{L}" fill="#fff" stroke="#999" stroke-width="0.5" stroke-dasharray="6 4"/>',
         f'<text x="{W - 6}" y="9" font-size="4" text-anchor="end">fabric {W:.0f} mm wide, {L / 1000:.2f} m ({res["yards"]:.2f} yd) needed, '
         f'{res["utilisation"]:.0%} used. Grain runs along the length. One of each part.</text>']
    glue = pat["meta"].get("finish", {}).get("mode") == "glue"
    for pn in pat["panels"]:
        if pn["cut"]:
            dx, dy = res["offsets"][pn["id"]]
            o.append(f'<g transform="translate({dx:.2f},{dy:.2f})">{panel_svg(pn, glue)}</g>')
    o.append("</svg>")
    Path(path).write_text("\n".join(o), encoding="utf-8")
