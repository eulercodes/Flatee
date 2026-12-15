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
    c = _ramp(st["score"])
    rgba = np.hstack([c, np.full((len(c), 1), 255, np.uint8)])
    trimesh.Trimesh(st["V"], st["F"], vertex_colors=rgba, process=False).export(str(path))
