"""Benchmark Flatee on a fixed set of shapes so changes can be compared honestly.

    python tools/benchmark.py                      # synthetic set
    python tools/benchmark.py --chest 06_chest.stl --chest-args "--unit-scale 25.4 --up y"   # add a real scan
    python tools/benchmark.py -o benchmarks/current.json --compare benchmarks/baseline.json
"""
import argparse
import importlib.util
import json
import shlex
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from flatee import __version__  # noqa: E402
from flatee.params import Params  # noqa: E402
from flatee.pipeline import auto_segment, build_pattern, prepare  # noqa: E402
from flatee.validate import validate  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def shapes(tmp):
    spec = importlib.util.spec_from_file_location("make_demo", ROOT / "examples" / "make_demo.py")
    md = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(md)
    out = {}
    md.main(tmp)
    out["torso_with_guts"] = (tmp / "demo_torso.stl", {})
    s = trimesh.creation.icosphere(subdivisions=4, radius=300)
    s.export(tmp / "sphere.stl")
    out["sphere_r300"] = (tmp / "sphere.stl", {})
    t = trimesh.creation.cylinder(radius=120, height=500, sections=96)
    t.export(tmp / "cylinder.stl")
    out["cylinder"] = (tmp / "cylinder.stl", {})
    rng = np.random.default_rng(7)
    b = trimesh.creation.icosphere(subdivisions=5, radius=250)
    v = np.asarray(b.vertices)
    for _ in range(40):                       # lumpy, scan-like surface
        c = rng.normal(size=3); c = c / np.linalg.norm(c) * 250
        v += (v / 250) * (18 * np.exp(-(np.linalg.norm(v - c, axis=1) / 40) ** 2))[:, None]
    trimesh.Trimesh(v, b.faces, process=False).export(tmp / "lumpy.stl")
    out["lumpy_sphere"] = (tmp / "lumpy.stl", {"smooth_iters": 150, "ref_radius_mm": 60.0, "curv_budget": 1.0})
    outer = trimesh.creation.icosphere(subdivisions=4, radius=200)
    inner = trimesh.creation.icosphere(subdivisions=4, radius=188)
    inner.invert()
    sh = trimesh.util.concatenate([outer, inner])
    sh = trimesh.Trimesh(sh.vertices, sh.faces[sh.triangles_center[:, 2] < 150], process=False)
    sh.export(tmp / "lined_shell.stl")
    out["lined_shell"] = (tmp / "lined_shell.stl", {})
    return out


def run_one(path, over):
    p = Params(**over)
    t0 = time.time()
    st = prepare(path, p, log=lambda *_: None)
    lab = auto_segment(st, p)
    pat = build_pattern(st, lab, p, Path(path).stem)
    v = validate(pat, p)
    s = pat["meta"]["stats"]
    return dict(panels=s["panels"], sides=s["sides"], violations=len(v), max_stretch_p95=s["max_stretch_p95"],
                min_width_mm=s["min_width_mm"], capped=s.get("capped_panels", 0), seconds=round(time.time() - t0, 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--compare", default=None)
    ap.add_argument("--chest", default=None)
    ap.add_argument("--fail-on-regress", action="store_true", help="exit 1 if violations increase against --compare")
    ap.add_argument("--chest-args", default="--unit-scale 25.4 --up y")
    a = ap.parse_args()
    res = {}
    with tempfile.TemporaryDirectory() as d:
        cases = shapes(Path(d))
        if a.chest:
            from flatee.cli import _params, main as _m  # noqa: F401
            over = {}
            toks = shlex.split(a.chest_args)
            i = 0
            while i < len(toks):
                k = toks[i].lstrip("-").replace("-", "_")
                f = Params.__dataclass_fields__[k]
                over[k] = type(f.default)(toks[i + 1]); i += 2
            over.update({"ref_radius_mm": 60.0, "curv_budget": 1.0, "target_faces": 1800, "smooth_iters": 300})
            cases["chest_scan"] = (Path(a.chest), over)
        for name, (path, over) in cases.items():
            res[name] = run_one(path, over)
            r = res[name]
            print(f"{name:<18} panels {r['panels']:>3}  sides {r['sides']}  violations {r['violations']:>2}  "
                  f"stretch {r['max_stretch_p95']:<6} minw {r['min_width_mm']:<6} {r['seconds']}s")
    doc = dict(flatee=__version__, results=res)
    if a.out:
        Path(a.out).write_text(json.dumps(doc, indent=1))
    if a.compare:
        base = json.loads(Path(a.compare).read_text())
        print(f"\nvs {a.compare} (flatee {base['flatee']}):")
        for k, r in res.items():
            b = base["results"].get(k)
            if b:
                print(f"{k:<18} panels {b['panels']}->{r['panels']}  violations {b['violations']}->{r['violations']}  "
                      f"stretch {b['max_stretch_p95']}->{r['max_stretch_p95']}  time {b['seconds']}s->{r['seconds']}s")
        if a.fail_on_regress:
            worse = [k for k, r in res.items() if k in base["results"] and r["violations"] > base["results"][k]["violations"]]
            if worse:
                print("REGRESSION in:", ", ".join(worse))
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
