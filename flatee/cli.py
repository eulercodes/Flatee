import argparse
import json
import sys
from dataclasses import fields
from pathlib import Path

from . import __version__
from .export import write_heatmap, write_json, write_svg
from .params import Params
from .panels import apply_ops, refine, smooth_borders
from .pipeline import analysis, auto_segment, build_pattern, load_state, prepare, save_state
from .validate import validate


def _add_param_args(ap):
    g = ap.add_argument_group("algorithm parameters")
    for f in fields(Params):
        if f.name == "allowed_sides":
            continue
        g.add_argument("--" + f.name.replace("_", "-"), type=type(f.default), default=None, help=f"default {f.default}")


def _params(a, base=None):
    d = (base or Params()).to_dict()
    for f in fields(Params):
        v = getattr(a, f.name, None)
        if v is not None:
            d[f.name] = v
    return Params.from_dict(d)


def _write_all(out, st, labels, p, name):
    out.mkdir(parents=True, exist_ok=True)
    pat = build_pattern(st, labels, p, name)
    write_json(pat, out / "pattern.json")
    write_svg(pat, out / "pattern.svg")
    write_heatmap(st, out / "heatmap.ply")
    save_state(out / "state.npz", st, labels, p)
    rep = analysis(st, labels, p)
    (out / "analysis.json").write_text(json.dumps(rep, indent=1))
    viol = validate(pat, p)
    (out / "violations.json").write_text(json.dumps(viol, indent=1))
    s = pat["meta"]["stats"]
    print(f"{s['panels']} panels, sides {s['sides']}, max p95 stretch {s['max_stretch_p95']}, "
          f"min width {s['min_width_mm']} mm, {len(viol)} rule violation(s) -> {out}")
    return viol


def main(argv=None):
    ap = argparse.ArgumentParser(prog="flatee", description="3D surface -> flat 3/4-sided garment pattern pieces")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="full automatic pipeline")
    r.add_argument("model"); r.add_argument("-o", "--out", default="flatee-out")
    _add_param_args(r)
    an = sub.add_parser("analyze", help="prepare + auto-cut, write state.npz and analysis.json for an AI agent")
    an.add_argument("model"); an.add_argument("-o", "--out", default="flatee-work")
    _add_param_args(an)
    ap2 = sub.add_parser("apply", help="apply an agent plan (merge/split ops) to a saved state")
    ap2.add_argument("state"); ap2.add_argument("plan"); ap2.add_argument("-o", "--out", default=None)
    ap2.add_argument("--autofix", action="store_true", help="re-run rule enforcement after the plan")
    v = sub.add_parser("validate", help="check a pattern.json against the rules")
    v.add_argument("pattern"); v.add_argument("--min-size-mm", type=float); v.add_argument("--max-stretch", type=float)
    a = ap.parse_args(argv)

    if a.cmd in ("run", "analyze"):
        p = _params(a)
        st = prepare(a.model, p)
        labels = auto_segment(st, p)
        viol = _write_all(Path(a.out), st, labels, p, Path(a.model).stem)
        return 0 if not viol or a.cmd == "analyze" else 2
    if a.cmd == "apply":
        st, labels, p = load_state(a.state)
        plan = json.loads(Path(a.plan).read_text())
        if plan.get("params"):
            p = Params.from_dict({**p.to_dict(), **plan["params"]})
        labels, log = apply_ops(st["V"], st["F"], labels, plan.get("ops", []), p)
        for line in log:
            print(" -", line)
        if a.autofix:
            labels = refine(st["V"], st["F"], labels, p)
        st["V"] = smooth_borders(st["V"], st["F"], labels)
        viol = _write_all(Path(a.out or Path(a.state).parent), st, labels, p, st.get("source") or "model")
        return 0 if not viol else 2
    if a.cmd == "validate":
        pat = json.loads(Path(a.pattern).read_text())
        p = Params.from_dict(pat.get("meta", {}).get("params"))
        if a.min_size_mm: p.min_size_mm = a.min_size_mm
        if a.max_stretch: p.max_stretch = a.max_stretch
        viol = validate(pat, p)
        print(json.dumps(viol, indent=1) if viol else "ok: all rules satisfied")
        return 2 if viol else 0


if __name__ == "__main__":
    sys.exit(main())
