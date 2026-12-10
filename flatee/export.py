import json
from pathlib import Path

import numpy as np
import trimesh


def write_json(pattern, path):
    Path(path).write_text(json.dumps(pattern, separators=(",", ":")))


def _hex(i):
    import colorsys
    r, g, b = colorsys.hls_to_rgb(((i * 47) % 360) / 360, 0.86, 0.55)
    return '#%02x%02x%02x' % (int(r * 255), int(g * 255), int(b * 255))


def write_svg(pattern, path):
    W, H = pattern["sheet"]["width"], pattern["sheet"]["height"]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}mm" height="{H}mm">',
           '<style>text{font:6px sans-serif;fill:#222}</style>',
           f'<rect width="{W}" height="{H}" fill="#fff"/>']
    for pn in pattern["panels"]:
        uv = np.array(pn["uv"]).reshape(-1, 2)
        b = pn["boundary"]
        if not b:
            continue
        pts = uv[b]
        d = "M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in pts) + "Z"
        out.append(f'<path d="{d}" fill="{_hex(pn["id"])}" stroke="#111" stroke-width="0.4"/>')
        for c in pn["corners"]:
            out.append(f'<circle cx="{pts[c][0]:.2f}" cy="{pts[c][1]:.2f}" r="1.2" fill="#c0392b"/>')
        cx, cy = pts.mean(0)
        out.append(f'<text x="{cx:.1f}" y="{cy:.1f}" text-anchor="middle">{pn["id"]} · {pn["sides"]} sides</text>')
    out.append("</svg>")
    Path(path).write_text("\n".join(out))


def _ramp(t):
    t = np.clip(t, 0, 1)[:, None]
    stops = np.array([[38, 70, 166], [43, 163, 168], [240, 215, 70], [214, 48, 49]], float)
    x = t * (len(stops) - 1)
    i = np.minimum(x.astype(int), len(stops) - 2)
    f = x - i
    return (stops[i[:, 0]] * (1 - f) + stops[i[:, 0] + 1] * f).astype(np.uint8)


def write_heatmap(st, path):
    c = _ramp(st["score"])
    rgba = np.hstack([c, np.full((len(c), 1), 255, np.uint8)])
    trimesh.Trimesh(st["V"], st["F"], vertex_colors=rgba, process=False).export(str(path))
