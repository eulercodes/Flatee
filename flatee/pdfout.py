"""PDF export with smart tiling: overview map, parts list, assembly guide, then the tiled pages at 1:1."""
import math

from reportlab.lib.colors import Color, black
from reportlab.pdfgen import canvas
from shapely.geometry import Polygon, box

MM = 72 / 25.4
PAPERS = {"a5": (148, 210), "a4": (210, 297), "a3": (297, 420), "a2": (420, 594), "a1": (594, 841), "a0": (841, 1189),
          "letter": (215.9, 279.4), "legal": (215.9, 355.6), "tabloid": (279.4, 431.8)}
RED, GREY, LIGHT = Color(0.84, 0.14, 0.16), Color(0.33, 0.33, 0.33), Color(0.9, 0.9, 0.9)


def parse_paper(s):
    s = str(s).lower().strip()
    if s in PAPERS:
        return PAPERS[s]
    try:
        w, h = s.replace("mm", "").split("x")
        return float(w), float(h)
    except Exception:
        raise ValueError(f"Unknown paper {s!r}. Use one of {sorted(PAPERS)} or WIDTHxHEIGHT in mm, e.g. 210x297")


def _ascii(t):
    return str(t).replace("\u2192", "->")


def _shift(pn, dx, dy):
    def pt(p):
        return (p[0] + dx, p[1] + dy)
    return dict(id=pn["id"], sides=pn["sides"], cut=[pt(p) for p in pn["cut"]], outline=[pt(p) for p in pn["outline"]],
                tabs=[dict(seam=t["seam"], poly=[pt(p) for p in t["poly"]]) for t in pn.get("tabs", [])],
                notches=[(pt(n["a"]), pt(n["b"])) for n in pn["notches"]],
                labels=[dict(text=l["text"], at=pt(l["at"]), size=l["size"]) for l in pn["labels"]],
                grain=[pt(g) for g in pn["grain"]] if pn.get("grain") else None, label_at=pt(pn["label_at"]),
                size=pn["size_mm"], area=pn["area_mm2"], has_mirror=bool(pn.get("has_mirror")))


def _bounds(pn):
    xs = [p[0] for p in pn["cut"]]
    ys = [p[1] for p in pn["cut"]]
    return min(xs), min(ys), max(xs), max(ys)


def _layout(pat, width, margin, top, keep=False):
    """Place parts. keep=True reuses the sheet from pattern.json, otherwise shelf-pack to `width`."""
    items = [p for p in pat["panels"] if p["cut"] and p.get("mirror_of") is None]      # mirrored twins are not printed
    if keep:
        placed = [_shift(p, 0, 0) for p in items]
        W, H = pat["sheet"].get("print_width", pat["sheet"]["width"]), pat["sheet"].get("print_height", pat["sheet"]["height"])
        return placed, W, H
    b = [_bounds(p) for p in items]
    dims = [(x1 - x0, y1 - y0) for x0, y0, x1, y1 in b]
    width = max(width, max(w for w, _ in dims) + 2 * margin)       # a part wider than the sheet widens the sheet
    x, y, row = margin, top, 0.0
    placed = [None] * len(items)
    for i in sorted(range(len(items)), key=lambda i: -dims[i][1]):
        w, h = dims[i]
        if x + w + margin > width and x > margin:
            x, y, row = margin, y + row + margin, 0.0
        placed[i] = _shift(items[i], x - b[i][0], y - b[i][1])
        x += w + margin
        row = max(row, h)
    return placed, width, y + row + margin


def _tiles(placed, W, H, pw, ph, ov):
    sx, sy = pw - ov, ph - ov
    cols = max(1, math.ceil((W - ov) / sx))
    rows = max(1, math.ceil((H - ov) / sy))
    polys = [Polygon(p["cut"]).buffer(0.3) for p in placed]
    need = {}
    for r in range(rows):
        for c in range(cols):
            cell = box(c * sx, r * sy, (c + 1) * sx if c < cols - 1 else W + 1, (r + 1) * sy if r < rows - 1 else H + 1)
            if any(cell.intersects(pl) for pl in polys):
                need[(r, c)] = True
    return rows, cols, sx, sy, need


def plan(pat, paper, orientation, margin, ov, pack, log=print):
    pw0, ph0 = parse_paper(paper)
    orients = [orientation] if orientation in ("portrait", "landscape") else ["portrait", "landscape"]
    cands = []
    for o in orients:
        pgw, pgh = (pw0, ph0) if o == "portrait" else (ph0, pw0)
        pw, ph = pgw - 2 * margin, pgh - 2 * margin
        variants = [("keep", None)] if pack == "keep" else [("keep", None)] + [("pack", k) for k in range(1, 9)]
        for kind, k in variants:
            if kind == "keep":
                placed, W, H = _layout(pat, 0, 0, 0, keep=True)
            else:
                W = k * (pw - ov) + ov
                placed, W, H = _layout(pat, W, 8.0, 46.0)
            rows, cols, sx, sy, need = _tiles(placed, W, H, pw, ph, ov)
            aspect = abs(math.log2(max(W, 1) / max(H, 1)))
            cands.append((len(need), aspect, rows * cols, W * H,
                          dict(orient=o, page=(pgw, pgh), pw=pw, ph=ph, placed=placed, W=W, H=H, rows=rows, cols=cols,
                               sx=sx, sy=sy, need=need, kind=kind)))
    fewest = min(c[0] for c in cands)
    pool = [c for c in cands if c[0] <= math.ceil(fewest * 1.1)]      # near-minimal page counts, then the most compact shape
    best = min(pool, key=lambda c: (c[1], c[0], c[2], c[3]))[4:]
    return best[0]


# ---------- drawing ----------
def _poly(c, pts, tp, stroke=1, fill=0, dash=None, width=0.5, color=black, fillcolor=None):
    if not pts:
        return
    p = c.beginPath()
    x, y = tp(*pts[0])
    p.moveTo(x, y)
    for q in pts[1:]:
        p.lineTo(*tp(*q))
    p.close()
    c.setLineWidth(width * MM)
    c.setStrokeColor(color)
    if fillcolor is not None:
        c.setFillColor(fillcolor)
    c.setDash(*([[dash[0] * MM, dash[1] * MM]] if dash else [[]]))
    c.drawPath(p, stroke=stroke, fill=1 if fillcolor is not None else 0)
    c.setDash([])


def _text(c, x, y, s, size=3.0, bold=False, color=black, anchor="l"):
    c.setFillColor(color)
    c.setFont("Helvetica-Bold" if bold else "Helvetica", size * MM)
    f = {"l": c.drawString, "c": c.drawCentredString, "r": c.drawRightString}[anchor]
    f(x, y, _ascii(s))


def _arrow(c, tip, frm, tp, size=2.6):
    a = math.atan2(tip[1] - frm[1], tip[0] - frm[0])
    pts = [tip, (tip[0] + size * math.cos(a + 2.7), tip[1] + size * math.sin(a + 2.7)),
           (tip[0] + size * math.cos(a - 2.7), tip[1] + size * math.sin(a - 2.7))]
    _poly(c, pts, tp, stroke=0, fillcolor=GREY)


def _draw_part(c, p, tp, glue, text=True):
    for t in p["tabs"]:
        _poly(c, t["poly"], tp, fillcolor=Color(0.94, 0.9, 0.82), width=0.4)
    _poly(c, p["cut"], tp, width=0.5)
    _poly(c, p["outline"], tp, dash=(3, 2), width=0.35, color=RED)
    c.setStrokeColor(black)
    c.setLineWidth(0.6 * MM)
    for a, b in p["notches"]:
        c.line(*tp(*a), *tp(*b))
    if p["grain"]:
        g0, g1 = p["grain"]
        c.setStrokeColor(GREY)
        c.setLineWidth(0.4 * MM)
        c.line(*tp(*g0), *tp(*g1))
        _arrow(c, g0, g1, tp)
        _arrow(c, g1, g0, tp)
    if text:
        for l in p["labels"]:
            _text(c, *tp(*l["at"]), l["text"], l["size"], color=Color(0.2, 0.2, 0.2), anchor="c")


def _part_label(c, p, tp, at=None, cont=False):
    x, y = at or p["label_at"]
    X, Y = tp(x + 4, y - 4)
    _text(c, X, Y, f"#{p['id']}" + (" (cont.)" if cont else ""), 7, bold=True)
    if not cont:
        f, cu = p["size"]["finished"], p["size"]["cut"]
        X, Y = tp(x + 4, y - 8.5)
        _text(c, X, Y, f"{p['sides']} sides, finished {f[0]:.0f} x {f[1]:.0f} mm", 3)
        X, Y = tp(x + 4, y + 1)
        _text(c, X, Y, f"cut {cu[0]:.0f} x {cu[1]:.0f} mm", 3)


def _page_header(c, pg, title, sub=None):
    _text(c, 10 * MM, (pg[1] - 12) * MM, title, 6, bold=True)
    if sub:
        _text(c, 10 * MM, (pg[1] - 17.5) * MM, sub, 3.2)


def _ruler(c, x_mm, y_mm, length=100):
    c.setStrokeColor(black)
    c.setLineWidth(0.4 * MM)
    c.line(x_mm * MM, y_mm * MM, (x_mm + length) * MM, y_mm * MM)
    for k in range(0, length + 1, 10):
        h = 2.0 if k % 50 == 0 else 1.2
        c.line((x_mm + k) * MM, (y_mm - h) * MM, (x_mm + k) * MM, (y_mm + h) * MM)


def _pid(pat, k):
    mo = pat["panels"][k].get("mirror_of")
    return f"{mo}'" if mo is not None else str(k)


def _assembly_order(pat):
    adj = {}
    for s in pat["seams"]:
        adj.setdefault(s["a"], []).append((s["b"], s))
        adj.setdefault(s["b"], []).append((s["a"], s))
    start = max([p for p in pat["panels"] if p.get("mirror_of") is None], key=lambda p: p["area_mm2"])["id"]
    seen, order, used = {start}, [], set()
    queue = [start]
    while queue:
        a = queue.pop(0)
        for b, s in sorted(adj.get(a, []), key=lambda t: -t[1]["length_mm"]):
            if b not in seen:
                seen.add(b)
                used.add(s["id"])
                order.append((a, b, s))
                queue.append(b)
    rest = [s for s in pat["seams"] if s["id"] not in used]
    return start, order, rest


def write_pdf(pat, path, paper="A4", orientation="auto", margin=10.0, overlap=10.0, pack="auto", log=print):
    pl = plan(pat, paper, orientation, margin, overlap, pack, log)
    pg, pw, ph, placed, W, H = pl["page"], pl["pw"], pl["ph"], pl["placed"], pl["W"], pl["H"]
    rows, cols, sx, sy, need = pl["rows"], pl["cols"], pl["sx"], pl["sy"], pl["need"]
    order = sorted(need)
    pageno = {t: i + 1 for i, t in enumerate(order)}
    fin = pat["meta"].get("finish", {})
    glue = fin.get("mode") == "glue"
    name = pat["meta"].get("name", "pattern")
    sz = pat["meta"].get("size")
    c = canvas.Canvas(str(path), pagesize=(pg[0] * MM, pg[1] * MM))
    c.setTitle(f"Flatee {name} pattern")
    c.setAuthor("Flatee")
    tid = lambda r, cc: f"{chr(65 + r % 26)}{cc + 1}"

    # --- page: overview map ---
    _page_header(c, pg, f"{name}: overview map", f"{len(pat['panels'])} parts, sheet {W:.0f} x {H:.0f} mm, {len(order)} printed pages "
                 f"({cols} x {rows} grid, {paper.upper() if isinstance(paper, str) else paper} {pl['orient']}, overlap {overlap:g} mm)")
    info = ["Print the numbered pages at 100 % / actual size. Turn off 'fit to page' and 'scale to fit'.",
            "Check the 100 mm bar below with a ruler before cutting. Tape pages along the shaded overlap strips, matching the + marks.",
            f"Seams: {fin.get('seam_allowance_mm', 0):g} mm seam allowance (solid line = cut, dashed red = stitch)." if not glue else
            f"Glue tabs: {fin.get('tab_width_mm', 10):g} mm (shaded = tab, dashed red = fold line)."]
    if pat["meta"].get("mirror"):
        info.append("Mirror-symmetric garment: only one of each left/right pair is printed. Cut every part twice, once flipped over.")
    if sz:
        info.insert(0, f"Model {sz['source_mm'][0]:.0f} x {sz['source_mm'][1]:.0f} x {sz['source_mm'][2]:.0f} mm, scale {sz['scale'][0]:.3g} x "
                       f"{sz['scale'][1]:.3g} x {sz['scale'][2]:.3g}, finished size {sz['final_mm'][0]:.0f} x {sz['final_mm'][1]:.0f} x {sz['final_mm'][2]:.0f} mm "
                       f"(x, y, z; up = {sz['up']}).")
    for i, t in enumerate(info):
        _text(c, 10 * MM, (pg[1] - 24 - 4.6 * i) * MM, t, 3)
    top = 24 + 4.6 * len(info) + 4
    avail_w, avail_h = pg[0] - 20, pg[1] - top - 50
    k = min(avail_w / W, avail_h / H)
    ox, oy = 10 + (avail_w - W * k) / 2, top
    mp = lambda x, y: ((ox + x * k) * MM, (pg[1] - oy - y * k) * MM)
    for r in range(rows):
        for cc in range(cols):
            x0, y0 = cc * sx, r * sy
            x1, y1 = min(x0 + pw, W), min(y0 + ph, H)
            _poly(c, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], mp, width=0.15, color=Color(0.6, 0.6, 0.6), dash=(1.5, 1.5))
            if (r, cc) in need:
                _text(c, *mp(x0 + 2, y0 + 5 / k), f"p{pageno[(r, cc)]}  {tid(r, cc)}", 3.4, bold=True, color=Color(0.1, 0.3, 0.6))
            else:
                _poly(c, [(x0, y0), (x0 + sx, y0), (x0 + sx, y0 + sy), (x0, y0 + sy)], mp, stroke=0, fillcolor=Color(0.95, 0.95, 0.95))
    for p in placed:
        _poly(c, p["cut"], mp, width=0.25, fillcolor=Color(0.97, 0.93, 0.8))
        _poly(c, p["outline"], mp, width=0.15, color=RED, dash=(1.2, 0.8))
        x, y = p["label_at"]
        _text(c, *mp(x, y), f"#{p['id']}", max(2.2, min(6, 5 * k * 4)), bold=True, anchor="c")
    _ruler(c, 10, 14)
    _text(c, 10 * MM, 20 * MM, "Scale check: this bar must measure exactly 100 mm.", 3.2)
    c.rect((pg[0] - 62) * MM, 8 * MM, 50 * MM, 30 * MM, stroke=1, fill=0)
    _text(c, (pg[0] - 61) * MM, 40 * MM, "50 x 30 mm check box", 3)
    _text(c, 10 * MM, 5 * MM, f"Map scale about 1:{1 / k:.1f}. Grey tiles are empty and are not printed.", 2.8)
    c.showPage()

    # --- pages: parts list ---
    rows_txt = [(p["id"], p["sides"], p["size"]["finished"], p["size"]["cut"], p["area"] / 100,
                 [pageno[t] for t in order if any(_inter(pl2, t, sx, sy, pw, ph, cols, rows, W, H) for pl2 in [p])], p["has_mirror"]) for p in _by_id(pat, placed)]
    y = pg[1] - 28
    _page_header(c, pg, f"{name}: parts list", "Finished size is the stitch line; cut size includes allowance or tabs. Sizes are bounding boxes after rotating to the grain.")
    hdr = ["part", "sides", "finished mm", "cut mm", "area cm2", "cut", "on pages"]
    xs = [10, 26, 42, 74, 106, 126, 146]
    for x, h in zip(xs, hdr):
        _text(c, x * MM, y * MM, h, 3.2, bold=True)
    y -= 5
    for r in rows_txt:
        if y < 14:
            c.showPage()
            y = pg[1] - 20
        vals = [f"#{r[0]}", r[1], f"{r[2][0]:.0f} x {r[2][1]:.0f}", f"{r[3][0]:.0f} x {r[3][1]:.0f}", f"{r[4]:.1f}", "x2 (mirror)" if r[6] else "x1", ", ".join(map(str, r[5]))]
        for x, v in zip(xs, vals):
            _text(c, x * MM, y * MM, str(v), 3)
        y -= 4.4
    c.showPage()

    # --- pages: assembly guide ---
    start, steps, rest = _assembly_order(pat)
    lines = [f"Start with part #{start} (largest)." + (" Parts marked with an apostrophe (#3') are the mirror images of the printed parts." if pat["meta"].get("mirror") else ""),
             "Join parts in this order. Match the S numbers and the notch ticks (1, 2 or 3 ticks identify the seam)."]
    verb = "Glue" if glue else "Sew"
    for n, (a, b, s) in enumerate(steps, 1):
        lines.append(f"{n:>3}. {verb} #{_pid(pat, b)} to #{_pid(pat, a)} along S{s['id']}  ({s['length_mm']:.0f} mm, {s.get('notch_count', 1)} notch tick(s))")
    if rest:
        lines.append("Then close the remaining seams:")
        for s in rest:
            lines.append(f"      S{s['id']}: #{_pid(pat, s['a'])} to #{_pid(pat, s['b'])}  ({s['length_mm']:.0f} mm, {s.get('notch_count', 1)} notch tick(s))")
    y = pg[1] - 28
    _page_header(c, pg, f"{name}: assembly guide", f"{len(pat['seams'])} seams. {'Fold along the dashed line, glue the shaded tab under the neighbouring part.' if glue else 'Right sides together, stitch on the dashed red line.'}")
    for ln in lines:
        if y < 14:
            c.showPage()
            y = pg[1] - 20
        _text(c, 10 * MM, y * MM, ln, 3.2)
        y -= 4.6
    c.showPage()

    # --- tile pages ---
    for (r, cc) in order:
        x0, y0 = cc * sx, r * sy
        tp = lambda x, y, x0=x0, y0=y0: ((margin + x - x0) * MM, (pg[1] - margin - (y - y0)) * MM)
        c.saveState()
        clip = c.beginPath()
        clip.rect(margin * MM, margin * MM, pw * MM, ph * MM)
        c.clipPath(clip, stroke=0, fill=0)
        rect = box(x0, y0, x0 + pw, y0 + ph)
        # overlap strips (shaded, dashed boundary)
        for (ax, ay, bx, by, has) in [(x0 + sx, y0, x0 + pw, y0 + ph, cc < cols - 1), (x0, y0 + sy, x0 + pw, y0 + ph, r < rows - 1)]:
            if has:
                _poly(c, [(ax, ay), (bx, ay), (bx, by), (ax, by)], tp, stroke=0, fillcolor=Color(0.93, 0.95, 1.0))
                c.setStrokeColor(Color(0.5, 0.55, 0.8))
                c.setDash([1.5 * MM, 1.5 * MM])
                c.setLineWidth(0.2 * MM)
                if ax == x0 + sx:
                    c.line(*tp(ax, ay), *tp(ax, by))
                else:
                    c.line(*tp(ax, ay), *tp(bx, ay))
                c.setDash([])
        for p in placed:
            if Polygon(p["cut"]).buffer(0).intersects(rect):
                _draw_part(c, p, tp, glue)
                inside = rect.contains(Polygon([p["label_at"], (p["label_at"][0] + 1, p["label_at"][1]), (p["label_at"][0], p["label_at"][1] + 1)]))
                if inside:
                    _part_label(c, p, tp)
                else:
                    ip = Polygon(p["cut"]).buffer(0).intersection(rect)
                    if ip.area > 100:
                        q = ip.representative_point()
                        _part_label(c, p, tp, at=(q.x, q.y), cont=True)
        c.restoreState()
        # registration marks at the corners of the printable area and overlap lines
        c.setStrokeColor(black)
        c.setLineWidth(0.25 * MM)
        for X, Y in [(0, 0), (pw, 0), (0, ph), (pw, ph), (sx, 0), (sx, ph), (0, sy), (pw, sy)]:
            if (X == sx and cc >= cols - 1) or (Y == sy and r >= rows - 1):
                continue
            px, py = (margin + X) * MM, (pg[1] - margin - Y) * MM
            c.line(px - 2.5 * MM, py, px + 2.5 * MM, py)
            c.line(px, py - 2.5 * MM, px, py + 2.5 * MM)
        # header / footer / neighbours
        _text(c, margin * MM, (pg[1] - margin + 3) * MM, f"{name}  page {pageno[(r, cc)]} of {len(order)}  tile {tid(r, cc)}  (row {r + 1}, column {cc + 1})", 3, bold=True)
        _text(c, (pg[0] - margin) * MM, (pg[1] - margin + 3) * MM, "print at 100 % (actual size)", 3, anchor="r")
        _ruler(c, margin, 4.2)
        _text(c, (margin + 104) * MM, 3.4 * MM, "100 mm", 2.6)
        for dr, dc, side in [(-1, 0, "up"), (1, 0, "down"), (0, -1, "left"), (0, 1, "right")]:
            t = (r + dr, cc + dc)
            if t in pageno:
                lab = f"p{pageno[t]} {tid(*t)}"
                if side == "up":
                    _text(c, pg[0] / 2 * MM, (pg[1] - margin + 0.6) * MM, "^ " + lab, 2.8, anchor="c")
                elif side == "down":
                    _text(c, pg[0] / 2 * MM, (margin - 3.2) * MM, "v " + lab, 2.8, anchor="c")
                elif side == "left":
                    c.saveState(); c.translate((margin - 1.5) * MM, pg[1] / 2 * MM); c.rotate(90)
                    _text(c, 0, 0, "< " + lab, 2.8, anchor="c"); c.restoreState()
                else:
                    c.saveState(); c.translate((pg[0] - margin + 3) * MM, pg[1] / 2 * MM); c.rotate(-90)
                    _text(c, 0, 0, lab + " >", 2.8, anchor="c"); c.restoreState()
        c.showPage()
    c.save()
    return dict(pages=len(order) + 3, tile_pages=len(order), grid=[cols, rows], sheet_mm=[round(W), round(H)], orientation=pl["orient"],
                layout=pl["kind"])


def _by_id(pat, placed):
    return sorted(placed, key=lambda p: p["id"])


def _inter(p, t, sx, sy, pw, ph, cols, rows, W, H):
    r, cc = t
    rect = box(cc * sx, r * sy, cc * sx + pw, r * sy + ph)
    return Polygon(p["cut"]).buffer(0).intersects(rect)
