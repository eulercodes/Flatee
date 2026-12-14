"""A picture of the current cut for an agent (or a person) to look at: pieces coloured by stretch,
ids, sizes and issue tags. Writes SVG, and PNG when cairosvg is installed."""
from pathlib import Path
from xml.sax.saxutils import escape


def _color(v, lo=1.0, hi=1.4):
    t = min(1.0, max(0.0, (v - lo) / (hi - lo)))
    stops = [(38, 70, 166), (43, 163, 168), (240, 215, 70), (214, 48, 49)]
    x = t * 3
    i = min(2, int(x))
    f = x - i
    c = [round(stops[i][k] * (1 - f) + stops[i + 1][k] * f) for k in range(3)]
    return "#%02x%02x%02x" % tuple(c)


def preview_svg(pat, issues, p):
    W, H = pat["sheet"]["width"], pat["sheet"]["height"]
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{min(2000, W * 2):.0f}" font-family="Arial, Helvetica, sans-serif">',
         f'<rect width="{W}" height="{H}" fill="#fff"/>',
         f'<text x="10" y="14" font-size="9" font-weight="bold">{escape(str(pat["meta"].get("name", "pattern")))}: {len(pat["panels"])} pieces, '
         f'rules: stretch up to {p.max_stretch}, {"/".join(map(str, p.allowed_sides))} sides, at least {p.min_size_mm:g} mm wide</text>',
         '<text x="10" y="24" font-size="5">fill = stretch (blue 1.0 to red 1.4), red outline = breaks a rule, number = piece id</text>']
    for pn in pat["panels"]:
        if not pn["cut"]:
            continue
        bad = issues.get(pn["id"], [])
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in pn["cut"])
        o.append(f'<polygon points="{pts}" fill="{_color(pn["stretch_p95"])}" fill-opacity="0.75" '
                 f'stroke="{"#d00" if bad else "#222"}" stroke-width="{2.2 if bad else 0.6}"/>')
        x, y = pn["label_at"]
        o.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="14" font-weight="bold" text-anchor="middle">{pn["id"]}</text>')
        o.append(f'<text x="{x:.1f}" y="{y + 8:.1f}" font-size="7" text-anchor="middle">{pn["sides"]} sides, {pn["width_mm"]:.0f} mm, x{pn["stretch_p95"]:.2f}</text>')
        if bad:
            o.append(f'<text x="{x:.1f}" y="{y + 17:.1f}" font-size="7" fill="#b00" text-anchor="middle">{escape(", ".join(bad))}</text>')
    o.append("</svg>")
    return "\n".join(o)


def write_preview(pat, issues, p, path):
    path = Path(path)
    svg = preview_svg(pat, issues, p)
    path.with_suffix(".svg").write_text(svg, encoding="utf-8")
    try:
        import cairosvg
        cairosvg.svg2png(bytestring=svg.encode("utf-8"), write_to=str(path.with_suffix(".png")), background_color="white")
        return [path.with_suffix(".svg"), path.with_suffix(".png")]
    except Exception:
        return [path.with_suffix(".svg")]
