import json
from pathlib import Path

import numpy as np
import trimesh


def write_json(pattern, path):
    Path(path).write_text(json.dumps(pattern, separators=(",", ":")), encoding="utf-8")


def _ramp(t):
    t = np.clip(t, 0, 1)[:, None]
    stops = np.array([[38, 70, 166], [43, 163, 168], [240, 215, 70], [214, 48, 49]], float)
    x = t * (len(stops) - 1)
    i = np.minimum(x.astype(int), len(stops) - 2)
    f = x - i
    return (stops[i[:, 0]] * (1 - f) + stops[i[:, 0] + 1] * f).astype(np.uint8)


def write_heatmap(st, path):
    V, F, score = st["V"], st["F"], st["score"]
    if st.get("mirror"):
        from .mirror import expand
        mir = st["mirror"]
        V, F, _lab, _n, src = expand(V, F, np.zeros(len(F), int), mir["axis"], mir["offset"])
        score = score[src]
    c = _ramp(score)
    rgba = np.hstack([c, np.full((len(c), 1), 255, np.uint8)])
    trimesh.Trimesh(V, F, vertex_colors=rgba, process=False).export(str(path))
