import argparse
import json
import sys
from dataclasses import fields
from pathlib import Path

from . import __version__
from .export import write_heatmap, write_json
from .finish import finish_pattern, pattern_sizes, rescale
from .panels import apply_ops, new_border_edges, refine
from .params import FABRICS, Params
from .pipeline import analysis, auto_segment, build_pattern, load_state, prepare, save_state, settle
from .prep import load_mesh
from .sheet import write_parts_svg, write_sheet_svg
from .validate import validate

ALIASES = {"height_mm": "--height", "width_mm": "--width", "length_mm": "--length"}


def _add_param_args(ap):
    g = ap.add_argument_group("algorithm, finishing and size parameters")
    for f in fields(Params):
        if f.name == "allowed_sides":
            continue
        names = ["--" + f.name.replace("_", "-")] + ([ALIASES[f.name]] if f.name in ALIASES else [])
        if isinstance(f.default, bool):
            g.add_argument(*names, dest=f.name, action=argparse.BooleanOptionalAction, default=None, help=f"default {f.default}")
        else:
            g.add_argument(*names, dest=f.name, type=type(f.default), default=None, help=f"default {f.default}")


def _add_export_args(ap):
    g = ap.add_argument_group("export")
    g.add_argument("--svg", choices=["sheet", "parts", "both", "none"], default="sheet", help="SVG: whole sheet, one file per part, both")
    g.add_argument("--pdf", action="store_true", help="also write pattern.pdf (overview map, parts list, assembly guide, tiled pages)")
    g.add_argument("--paper", default="A4", help="A5 A4 A3 A2 A1 A0 letter legal tabloid or WIDTHxHEIGHT in mm")
    g.add_argument("--orientation", choices=["auto", "portrait", "landscape"], default="auto")
    g.add_argument("--margin-mm", type=float, default=10.0, dest="page_margin")
    g.add_argument("--overlap-mm", type=float, default=10.0, dest="overlap")
    g.add_argument("--pack", choices=["auto", "keep"], default="auto", help="auto: re-pack parts to need the fewest pages; keep: use the pattern.json sheet")
    g.add_argument("--dxf", action="store_true", help="also write pattern.dxf (layers CUT, STITCH, GRAIN, NOTCH, TEXT, TAB; mm, y up)")
    g.add_argument("--nest-width", type=float, default=None, metavar="MM", help="nest the parts on a fabric roll of this width: writes nest.svg and reports the length needed")
    g.add_argument("--nest-gap-mm", type=float, default=6.0, dest="nest_gap")


def _params(a, base=None):
    d = (base or Params()).to_dict()
    fabric = getattr(a, "fabric", None) or d.get("fabric") or ""
    if fabric:
        if fabric not in FABRICS:
            sys.exit(f"unknown fabric {fabric!r}; choose one of {', '.join(sorted(FABRICS))}")
        d.update(FABRICS[fabric])               # preset first, explicit options below win
        d["fabric"] = fabric
    for f in fields(Params):
        v = getattr(a, f.name, None)
        if v is not None:
            d[f.name] = v
    return Params.from_dict(d)


def _emit(out, pat, a, log=print):
    out.mkdir(parents=True, exist_ok=True)
    res = None
    if getattr(a, "nest_width", None):
        from .nest import nest, write_nest_svg
        try:
            res = nest(pat, a.nest_width, a.nest_gap)
        except ValueError as e:
            sys.exit(f"error: {e}")
        pat["meta"]["nesting"] = dict(fabric_width_mm=res["width"], length_mm=round(res["length"], 1),
                                      utilisation=round(res["utilisation"], 3), yards=round(res["yards"], 2))
    write_json(pat, out / "pattern.json")
    if res:
        write_nest_svg(pat, res, out / "nest.svg")
        log(f"nesting: fabric {res['width']:.0f} mm wide needs {res['metres']:.2f} m ({res['yards']:.2f} yd), {res['utilisation']:.0%} of it used (one of each part)")
    if getattr(a, "dxf", False):
        from .dxf import write_dxf
        try:
            write_dxf(pat, out / "pattern.dxf")
            if res:
                write_dxf(pat, out / "nested.dxf", dict(height=res["length"], offsets=res["offsets"]))
        except RuntimeError as e:
            sys.exit(f"error: {e}")
    if a.svg in ("sheet", "both"):
        write_sheet_svg(pat, out / "pattern.svg")
    if a.svg in ("parts", "both"):
        write_parts_svg(pat, out / "parts")
    if a.pdf:
        from .pdfout import write_pdf
        r = write_pdf(pat, out / "pattern.pdf", a.paper, a.orientation, a.page_margin, a.overlap, a.pack)
        log(f"pdf: {r['tile_pages']} printed pages ({r['grid'][0]} x {r['grid'][1]} grid, {r['orientation']}, layout {r['layout']}) "
            f"+ overview, parts list and assembly guide")
    sz = pat["meta"].get("size")
    if sz:
        log(f"size: model {sz['source_mm']} mm -> garment {sz['final_mm']} mm (scale {sz['scale']}); sheet {pat['sheet']['width']:.0f} x {pat['sheet']['height']:.0f} mm")


def _write_all(out, st, labels, p, name, a):
    out.mkdir(parents=True, exist_ok=True)
    pat = build_pattern(st, labels, p, name)
    write_heatmap(st, out / "heatmap.ply")
    save_state(out / "state.npz", st, labels, p)
    (out / "analysis.json").write_text(json.dumps(analysis(st, labels, p), indent=1), encoding="utf-8")
    viol = validate(pat, p)
    (out / "violations.json").write_text(json.dumps(viol, indent=1), encoding="utf-8")
    s = pat["meta"]["stats"]
    print(f"{s['panels']} panels, sides {s['sides']}, max p95 stretch {s['max_stretch_p95']}, "
          f"min width {s['min_width_mm']} mm, {len(viol)} rule violation(s) -> {out}")
    if s.get("capped_panels"):
        print(f"note: {s['capped_panels']} panel(s) kept the 4 strongest of more than 4 corners (marked corners_capped in pattern.json)")
    _emit(out, pat, a)
    return viol


def main(argv=None):
    ap = argparse.ArgumentParser(prog="flatee", description="3D surface -> flat 3/4-sided garment pattern pieces")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="full automatic pipeline")
    r.add_argument("model"); r.add_argument("-o", "--out", default="flatee-out")
    _add_param_args(r); _add_export_args(r)
    an = sub.add_parser("analyze", help="prepare + auto-cut, write state.npz and analysis.json for an AI agent")
    an.add_argument("model"); an.add_argument("-o", "--out", default="flatee-work")
    _add_param_args(an); _add_export_args(an)
    ap2 = sub.add_parser("apply", help="apply an agent plan (merge/split ops) to a saved state")
    ap2.add_argument("state"); ap2.add_argument("plan"); ap2.add_argument("-o", "--out", default=None)
    ap2.add_argument("--autofix", action="store_true", help="re-run rule enforcement after the plan")
    _add_export_args(ap2)
    vw = sub.add_parser("view", help="open the viewer on your machine for a pattern.json (served on 127.0.0.1, nothing is uploaded)")
    vw.add_argument("pattern"); vw.add_argument("--port", type=int, default=8765, help="0 picks a free port")
    vw.add_argument("--no-open", action="store_true", help="only print the address")
    sg = sub.add_parser("suggest", help="tested fixes for problem panels: every candidate split/merge is applied and measured")
    sg.add_argument("state"); sg.add_argument("-o", "--out", default=None)
    sg.add_argument("--panel", type=int, action="append", help="only this panel (repeatable); default: all panels with issues")
    sg.add_argument("--top", type=int, default=3, help="candidates kept per panel")
    _add_param_args(sg)
    pv = sub.add_parser("preview", help="draw the current cut as an image (SVG, plus PNG with cairosvg) for an agent to look at")
    pv.add_argument("state"); pv.add_argument("-o", "--out", default=None)
    v = sub.add_parser("validate", help="check a pattern.json against the rules")
    v.add_argument("pattern"); v.add_argument("--min-size-mm", type=float); v.add_argument("--max-stretch", type=float)
    sz = sub.add_parser("size", help="read the 3D model size and preview a scale (nothing is written)")
    sz.add_argument("model"); _add_param_args(sz)
    ex = sub.add_parser("export", help="re-export a pattern.json: change size, allowance, mode; write SVG and PDF")
    ex.add_argument("pattern"); ex.add_argument("-o", "--out", default=None)
    ex.add_argument("--scale", type=float, dest="scale_f", help="uniform scale factor for the whole pattern")
    ex.add_argument("--height", type=float, dest="h"); ex.add_argument("--width", type=float, dest="w"); ex.add_argument("--length", type=float, dest="l")
    ex.add_argument("--fabric", choices=sorted(FABRICS), help="preset for seam allowance and mode")
    ex.add_argument("--mode", choices=["sew", "glue"]); ex.add_argument("--seam-allowance-mm", type=float, dest="sa")
    ex.add_argument("--tab-width-mm", type=float, dest="tab"); ex.add_argument("--grain-axis", choices=["x", "y"], dest="gaxis")
    ex.add_argument("--notch-spacing-mm", type=float, dest="nspace")
    _add_export_args(ex)
    a = ap.parse_args(argv)

    if a.cmd in ("run", "analyze"):
        p = _params(a)
        st = prepare(a.model, p)
        labels = auto_segment(st, p)
        viol = _write_all(Path(a.out), st, labels, p, Path(a.model).stem, a)
        return 0 if not viol or a.cmd == "analyze" else 2
    if a.cmd == "apply":
        st, labels, p = load_state(a.state)
        plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
        if plan.get("params"):
            p = Params.from_dict({**p.to_dict(), **plan["params"]})
        before = labels
        labels, log = apply_ops(st["V"], st["F"], labels, plan.get("ops", []), p)
        for line in log:
            print(" -", line)
        if a.autofix:
            labels = refine(st["V"], st["F"], labels, p)
            labels = settle(st, labels, p)
        else:
            added = new_border_edges(st["F"], before, labels)   # an empty plan or a merge adds no cut; a split smooths only its own
            if len(added):
                labels = settle(st, labels, p, new_edges=added, repair=False)
        viol = _write_all(Path(a.out or Path(a.state).parent), st, labels, p, st.get("source") or "model", a)
        return 0 if not viol else 2
    if a.cmd == "view":
        from .serve import make_server
        try:
            srv = make_server(a.pattern, a.port)
        except (FileNotFoundError, OSError) as e:
            sys.exit(f"error: {e}")
        url = f"http://127.0.0.1:{srv.server_address[1]}/?url=/pattern.json"
        print(f"viewer: {url}  (Ctrl+C to stop)")
        if not a.no_open:
            import webbrowser
            webbrowser.open(url)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            srv.server_close()
        return 0
    if a.cmd == "suggest":
        from .suggest import suggest
        st, labels, p0 = load_state(a.state)
        p = _params(a, p0)
        rep = suggest(st, labels, p, a.panel, a.top)
        out = Path(a.out or Path(a.state).with_name("suggestions.json"))
        out.write_text(json.dumps(rep, indent=1), encoding="utf-8")
        flagged = [x for x in rep["panels"] if x["issues"]]
        print(f"{len(rep['panels'])} panel(s) examined, {len(flagged)} with issues -> {out}")
        for x in rep["panels"]:
            best = x["candidates"][0] if x["candidates"] else None
            print(f"  panel {x['panel']}: {', '.join(x['issues']) or 'ok'}" + (f"; best: {best['op']['op']} (resolves={best['resolves']}, score {best['score']})" if best else ""))
        return 0
    if a.cmd == "preview":
        from .preview import write_preview
        st, labels, p = load_state(a.state)
        pat = build_pattern(st, labels, p, st.get("source") or "model")
        iss = {x["id"]: x["issues"] for x in analysis(st, labels, p)["panels"] if x["issues"]}
        if st.get("mirror"):                        # the twins share the issues of the half they mirror
            half = int(labels.max()) + 1
            iss.update({k + half: v for k, v in list(iss.items())})
        files = write_preview(pat, iss, p, Path(a.out or Path(a.state).with_name("preview")))
        print("wrote", ", ".join(str(f) for f in files))
        return 0
    if a.cmd == "validate":
        pat = json.loads(Path(a.pattern).read_text(encoding="utf-8"))
        p = Params.from_dict(pat.get("meta", {}).get("params"))
        if a.min_size_mm: p.min_size_mm = a.min_size_mm
        if a.max_stretch: p.max_stretch = a.max_stretch
        viol = validate(pat, p)
        print(json.dumps(viol, indent=1) if viol else "ok: all rules satisfied")
        return 2 if viol else 0
    if a.cmd == "size":
        from .prep import apply_size
        p = _params(a)
        m = load_mesh(a.model, p.unit_scale)
        V, info = apply_size(m.vertices, p, lambda *_: None)
        ax = info["axes"]
        print(f"model {Path(a.model).name}: {len(m.faces)} faces, up axis {p.up}")
        for n in ("width", "height", "length"):
            i = "xyz".index(ax[n])
            print(f"  {n:<6} ({ax[n]}): {info['source_mm'][i]:>9.1f} mm  ->  {info['final_mm'][i]:>9.1f} mm   (scale {info['scale'][i]:.4g})")
        return 0
    if a.cmd == "export":
        pat = json.loads(Path(a.pattern).read_text(encoding="utf-8"))
        fin = pat["meta"].get("finish", {})
        p = Params.from_dict(pat["meta"].get("params"))
        preset = FABRICS.get(a.fabric, {}) if a.fabric else {}
        p.mode = a.mode or preset.get("mode") or fin.get("mode", "sew")
        p.seam_allowance_mm = a.sa if a.sa is not None else (preset.get("seam_allowance_mm") or (fin.get("seam_allowance_mm") or Params().seam_allowance_mm if p.mode == "sew" else p.seam_allowance_mm))
        if a.tab or preset.get("tab_width_mm"): p.tab_width_mm = a.tab or preset["tab_width_mm"]
        p.grain_axis = a.gaxis or fin.get("grain_axis", "y")
        p.grain_from = fin.get("grain_from", "up")
        p.notch_spacing_mm = a.nspace or fin.get("notch_spacing_mm", 100.0)
        size = pat["meta"].get("size") or {}
        final = size.get("final_mm") or pat["meta"]["bbox_mm"]
        up_i = 1 if pat["meta"].get("up") == "y" else 2
        dep_i = 2 if up_i == 1 else 1
        f = a.scale_f
        for target, idx in ((a.h, up_i), (a.w, 0), (a.l, dep_i)):
            if target:
                if f is not None and a.scale_f:
                    sys.exit("give one of --scale, --height, --width, --length (use `flatee run` for non-uniform sizes)")
                f = target / final[idx]
        if f and abs(f - 1) > 1e-9:
            pat = rescale(pat, f)
            print(f"rescaled by {f:.4f}")
        pat = finish_pattern(pat, p)
        out = Path(a.out or Path(a.pattern).parent)
        _emit(out, pat, a)
        sizes = pattern_sizes(pat)
        print(f"{len(pat['panels'])} parts, total area {sizes['total_area_cm2']} cm2")
        return 0


if __name__ == "__main__":
    sys.exit(main())
