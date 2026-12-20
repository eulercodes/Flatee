"""Build assets/banner.svg, social-preview.svg and social-preview.png from the demo pattern."""
import colorsys
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
INK, PAPER, THREAD = "#1d2433", "#f3efe6", "#d0482f"


def hexcol(i, l=0.8, s=0.5):
    r, g, b = colorsys.hls_to_rgb(((i * 47) % 360) / 360, l, s)
    return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))


def outlines(pattern, x0, y0, w, h):
    sw, sh = pattern["sheet"]["width"], pattern["sheet"]["height"]
    k = min(w / sw, h / sh)
    ox, oy = x0 + (w - sw * k) / 2, y0 + (h - sh * k) / 2
    out = []
    for pn in pattern["panels"]:
        uv = np.array(pn["uv"]).reshape(-1, 2)
        pts = uv[pn["boundary"]] * k + [ox, oy]
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + "Z"
        out.append(f'<path d="{d}" fill="{hexcol(pn["id"])}" stroke="{INK}" stroke-width="1.2" stroke-linejoin="round"/>')
        for c in pn["corners"]:
            out.append(f'<circle cx="{pts[c][0]:.1f}" cy="{pts[c][1]:.1f}" r="2.6" fill="{THREAD}"/>')
    return "\n".join(out)


def card(pattern, W, H, big):
    ts = 150 if big else 112
    sub = 34 if big else 26
    left = 70
    s = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Flatee: 3D surfaces to flat garment patterns">'
    s += f'<rect width="{W}" height="{H}" fill="{PAPER}"/>'
    s += f'<g opacity="1">{outlines(pattern, W * 0.54, H * 0.07, W * 0.43, H * 0.86)}</g>'
    # running stitch line under the wordmark
    y = H * (0.60 if big else 0.62)
    s += f'<line x1="{left}" y1="{y}" x2="{W * 0.44}" y2="{y}" stroke="{THREAD}" stroke-width="5" stroke-dasharray="18 12" stroke-linecap="round"/>'
    s += f'<text x="{left}" y="{H * (0.50 if big else 0.52)}" font-family="Georgia, \'Times New Roman\', serif" font-size="{ts}" font-weight="700" fill="{INK}" letter-spacing="-2">Flatee</text>'
    for n, line in enumerate(["3D surface in, flat 3- and 4-sided", "pieces out. Drag a slider", "to sew them back up."]):
        s += f'<text x="{left}" y="{y + sub * (1.9 + 1.2 * n)}" font-family="Helvetica, Arial, sans-serif" font-size="{sub}" fill="{INK}">{line}</text>'
    if big:
        s += f'<text x="{left}" y="{H - 44}" font-family="Helvetica, Arial, sans-serif" font-size="24" fill="#5b6478">github.com/eulercodes/Flatee</text>'
    return s + "</svg>"


def main():
    pattern = json.loads((ROOT / "flatee" / "viewer" / "demo" / "pattern.json").read_text(encoding="utf-8"))
    (ROOT / "assets").mkdir(exist_ok=True)
    (ROOT / "assets" / "banner.svg").write_text(card(pattern, 1280, 400, False), encoding="utf-8")
    (ROOT / "assets" / "social-preview.svg").write_text(card(pattern, 1280, 640, True), encoding="utf-8")
    try:
        import cairosvg
        cairosvg.svg2png(url=str(ROOT / "assets" / "social-preview.svg"), write_to=str(ROOT / "assets" / "social-preview.png"),
                         output_width=1280, output_height=640)
        cairosvg.svg2png(url=str(ROOT / "assets" / "banner.svg"), write_to=str(ROOT / "assets" / "banner.png"), output_width=1280)
    except Exception as e:  # PNG is optional locally; CI installs cairosvg
        print("PNG skipped:", e, file=sys.stderr)
    print("assets written")


if __name__ == "__main__":
    main()
