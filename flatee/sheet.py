"""SVG export: the whole sheet at 1:1, or one file per part. Style follows classic pattern sheets:
solid black = cut line, dashed red = stitch / finished line, grey arrows = grain, short black ticks = notches."""
from pathlib import Path
from xml.sax.saxutils import escape

INK, STITCH, GRAIN = "#000", "#d6232a", "#555"


def primaries(pat):
    """Pieces that are printed: for a mirror-symmetric garment only one of every left/right pair."""
    return [p for p in pat["panels"] if p.get("mirror_of") is None]


def _pts(r):
    return " ".join(f"{x:.2f},{y:.2f}" for x, y in r)


def _arrow(tip, frm, size=3.0):
    import math
    a = math.atan2(tip[1] - frm[1], tip[0] - frm[0])
    l, r = a + math.radians(155), a - math.radians(155)
    p1 = (tip[0] + size * math.cos(l), tip[1] + size * math.sin(l))
    p2 = (tip[0] + size * math.cos(r), tip[1] + size * math.sin(r))
    return f'<polygon points="{tip[0]:.2f},{tip[1]:.2f} {p1[0]:.2f},{p1[1]:.2f} {p2[0]:.2f},{p2[1]:.2f}" fill="{GRAIN}"/>'


def panel_svg(pn, glue=False):
    o = []
    i = pn["id"]
    if not pn["cut"]:
        return ""
    o.append(f'<g id="part-{i}">')
    for t in pn.get("tabs", []):
        o.append(f'<polygon points="{_pts(t["poly"])}" fill="#efe6d0" stroke="{INK}" stroke-width="0.5"/>')
        cx = sum(x for x, _ in t["poly"]) / len(t["poly"])
        cy = sum(y for _, y in t["poly"]) / len(t["poly"])
        o.append(f'<text x="{cx:.1f}" y="{cy:.1f}" font-size="2.6" text-anchor="middle" fill="#7a6a40">glue S{t["seam"]}</text>')
    if not glue:
        o.append(f'<polygon points="{_pts(pn["cut"])}" fill="none" stroke="{INK}" stroke-width="0.5" stroke-linejoin="round"/>')
    else:
        o.append(f'<polygon points="{_pts(pn["cut"])}" fill="none" stroke="{INK}" stroke-width="0.5"/>')
    o.append(f'<polygon points="{_pts(pn["outline"])}" fill="none" stroke="{STITCH}" stroke-width="0.35" stroke-dasharray="3 2"/>')
    for n in pn["notches"]:
        o.append(f'<line x1="{n["a"][0]}" y1="{n["a"][1]}" x2="{n["b"][0]}" y2="{n["b"][1]}" stroke="{INK}" stroke-width="0.6"/>')
    for l in pn["labels"]:
        o.append(f'<text x="{l["at"][0]}" y="{l["at"][1]}" font-size="{l["size"]}" text-anchor="middle" fill="#333">{escape(l["text"])}</text>')
    g = pn.get("grain")
    if g:
        o.append(f'<line x1="{g[0][0]:.2f}" y1="{g[0][1]:.2f}" x2="{g[1][0]:.2f}" y2="{g[1][1]:.2f}" stroke="{GRAIN}" stroke-width="0.4"/>')
        o.append(_arrow(g[0], g[1]) + _arrow(g[1], g[0]))
        mx, my = (g[0][0] + g[1][0]) / 2, (g[0][1] + g[1][1]) / 2
        o.append(f'<text x="{mx + 2.5:.1f}" y="{my:.1f}" font-size="2.6" fill="{GRAIN}">grain</text>')
    x, y = pn["label_at"]
    f, c = pn["size_mm"]["finished"], pn["size_mm"]["cut"]
    o.append(f'<text x="{x + 4:.1f}" y="{y - 8:.1f}" font-size="7" font-weight="bold" fill="{INK}">#{i}</text>')
    o.append(f'<text x="{x + 4:.1f}" y="{y - 3:.1f}" font-size="3" fill="#222">{pn["sides"]} sides, finished {f[0]:.0f} x {f[1]:.0f} mm</text>')
    o.append(f'<text x="{x + 4:.1f}" y="{y + 1:.1f}" font-size="3" fill="#222">cut {c[0]:.0f} x {c[1]:.0f} mm</text>')
    if pn.get("has_mirror"):
        o.append(f'<text x="{x + 4:.1f}" y="{y + 5:.1f}" font-size="3.4" font-weight="bold" fill="{STITCH}">cut 2: one flipped over (mirror)</text>')
    o.append("</g>")
    return "\n".join(o)


def _legend(x, y, mode):
    s = [f'<line x1="{x}" y1="{y}" x2="{x + 14}" y2="{y}" stroke="{INK}" stroke-width="0.5"/><text x="{x + 17}" y="{y + 1.4}" font-size="3.4">cut line</text>',
         f'<line x1="{x + 48}" y1="{y}" x2="{x + 62}" y2="{y}" stroke="{STITCH}" stroke-width="0.35" stroke-dasharray="3 2"/><text x="{x + 65}" y="{y + 1.4}" font-size="3.4">{"stitch line" if mode == "sew" else "fold / glue line"}</text>',
         f'<line x1="{x + 108}" y1="{y}" x2="{x + 122}" y2="{y}" stroke="{GRAIN}" stroke-width="0.4"/><text x="{x + 125}" y="{y + 1.4}" font-size="3.4">grain</text>',
         f'<line x1="{x + 150}" y1="{y - 2}" x2="{x + 150}" y2="{y + 2}" stroke="{INK}" stroke-width="0.6"/><text x="{x + 153}" y="{y + 1.4}" font-size="3.4">notch (match S numbers: 1, 2 or 3 ticks)</text>']
    return "\n".join(s)


def _size_line(pat):
    sz = pat["meta"].get("size")
    if not sz:
        return ""
    return (f'Model {sz["source_mm"][0]:.0f} x {sz["source_mm"][1]:.0f} x {sz["source_mm"][2]:.0f} mm, '
            f'scale {sz["scale"][0]:.3g} x {sz["scale"][1]:.3g} x {sz["scale"][2]:.3g}, '
            f'garment {sz["final_mm"][0]:.0f} x {sz["final_mm"][1]:.0f} x {sz["final_mm"][2]:.0f} mm (x, y, z).')


def sheet_svg(pat):
    W, H = pat["sheet"].get("print_width", pat["sheet"]["width"]), pat["sheet"].get("print_height", pat["sheet"]["height"])
    fin = pat["meta"].get("finish", {})
    mode = fin.get("mode", "sew")
    sa = fin.get("seam_allowance_mm", 0)
    name = escape(str(pat["meta"].get("name", "pattern")))
    what = f"cut line = finished + {sa:g} mm seam allowance" if mode == "sew" else f"glue tabs {fin.get('tab_width_mm', 10):g} mm wide"
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{H}mm" viewBox="0 0 {W} {H}" font-family="Arial, Helvetica, sans-serif">',
         f'<rect width="{W}" height="{H}" fill="#fff"/>',
         f'<text x="10" y="14" font-size="9" font-weight="bold">{name}: pattern sheet, print at 100 % (1:1)</text>',
         f'<text x="10" y="21" font-size="3.8">Sheet {W:.0f} x {H:.0f} mm, {len(primaries(pat))} parts, {len(pat["seams"])} seams; {what}. {escape(_size_line(pat))}</text>',
         '<text x="10" y="26.5" font-size="3.8">Match notches and S numbers when joining: S3 on one part meets S3 on the other. Grain arrows run along the fabric grain.</text>',
         _legend(10, 33, mode)]
    for pn in primaries(pat):
        o.append(panel_svg(pn, mode == "glue"))
    o.append(f'<line x1="10" y1="{H - 14}" x2="110" y2="{H - 14}" stroke="{INK}" stroke-width="0.6"/>'
             f'<line x1="10" y1="{H - 16}" x2="10" y2="{H - 12}" stroke="{INK}" stroke-width="0.6"/>'
             f'<line x1="110" y1="{H - 16}" x2="110" y2="{H - 12}" stroke="{INK}" stroke-width="0.6"/>'
             f'<text x="10" y="{H - 18}" font-size="3.6">Scale check: this bar must measure exactly 100 mm. If not, the print is not at 100 %.</text>'
             f'<rect x="130" y="{H - 36}" width="50" height="30" fill="none" stroke="{INK}" stroke-width="0.4"/>'
             f'<text x="130" y="{H - 38}" font-size="3.4">50 x 30 mm check box</text>')
    o.append("</svg>")
    return "\n".join(o)


def part_svg(pat, pn):
    xs = [p[0] for p in pn["cut"]]
    ys = [p[1] for p in pn["cut"]]
    m = 12.0
    x0, y0, x1, y1 = min(xs) - m, min(ys) - m - 14, max(xs) + m, max(ys) + m + 16
    if x1 - x0 < 130:
        cx = (x0 + x1) / 2
        x0, x1 = cx - 65, cx + 65
    w, h = x1 - x0, y1 - y0
    fin = pat["meta"].get("finish", {})
    body = panel_svg(pn, fin.get("mode") == "glue")
    name = escape(str(pat["meta"].get("name", "pattern")))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.2f}mm" height="{h:.2f}mm" viewBox="{x0:.2f} {y0:.2f} {w:.2f} {h:.2f}" '
            f'font-family="Arial, Helvetica, sans-serif"><rect x="{x0:.2f}" y="{y0:.2f}" width="{w:.2f}" height="{h:.2f}" fill="#fff"/>'
            f'<text x="{x0 + 4:.1f}" y="{y0 + 8:.1f}" font-size="5" font-weight="bold">{name} part #{pn["id"]}, print at 100 %</text>'
            f'{body}'
            f'<line x1="{x0 + 6:.1f}" y1="{y1 - 6:.1f}" x2="{x0 + 56:.1f}" y2="{y1 - 6:.1f}" stroke="{INK}" stroke-width="0.5"/>'
            f'<text x="{x0 + 6:.1f}" y="{y1 - 8:.1f}" font-size="3">50 mm check bar</text></svg>')


def write_sheet_svg(pat, path):
    Path(path).write_text(sheet_svg(pat), encoding="utf-8")


def write_parts_svg(pat, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("part_*.svg"):                 # leftovers from an earlier run with more parts
        old.unlink()
    out = []
    for pn in primaries(pat):
        if pn["cut"]:
            f = folder / f"part_{pn['id']:03d}.svg"
            f.write_text(part_svg(pat, pn), encoding="utf-8")
            out.append(f)
    return out
