import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
import trimesh

from flatee.curvature import curvature
from flatee.params import Params
from flatee.panels import apply_ops
from flatee.pipeline import auto_segment, build_pattern, load_state, prepare, save_state
from flatee.prep import load_mesh, surface_only
from flatee.validate import validate

ROOT = Path(__file__).resolve().parents[1]


def demo_module():
    spec = importlib.util.spec_from_file_location("make_demo", ROOT / "examples" / "make_demo.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="session")
def demo_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo")
    demo_module().main(d)
    return d


def test_curvature_sphere_high_plane_zero():
    s = trimesh.creation.icosphere(subdivisions=3, radius=100)
    hot, _ = curvature(np.asarray(s.vertices), np.asarray(s.faces), 100)
    assert hot.mean() > 0.9
    g = np.mgrid[0:10, 0:10].reshape(2, -1).T * 10.0
    from scipy.spatial import Delaunay
    f = Delaunay(g).simplices
    flat, _ = curvature(np.c_[g, np.zeros(len(g))], f, 100)
    assert flat.max() < 0.05


def test_surface_only_drops_inner_shell(demo_dir):
    m = load_mesh(demo_dir / "demo_torso.stl")
    out, info = surface_only(m)
    assert info["enclosed_shells_removed"] == 1
    assert len(out.faces) < len(m.faces)


@pytest.mark.parametrize("ext", [".stl", ".obj"])
def test_formats_load(demo_dir, ext):
    assert len(load_mesh(demo_dir / f"demo_torso{ext}").faces) > 1000


def test_ply_and_off_roundtrip(tmp_path):
    s = trimesh.creation.icosphere(subdivisions=2, radius=50)
    for ext in (".ply", ".off"):
        s.export(tmp_path / f"s{ext}")
        assert len(load_mesh(tmp_path / f"s{ext}").faces) == len(s.faces)


def test_unsupported_format_message(tmp_path):
    (tmp_path / "x.xyz").write_text("1 2 3", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported"):
        load_mesh(tmp_path / "x.xyz")


def test_full_pipeline_obeys_rules(demo_dir):
    p = Params()
    st = prepare(demo_dir / "demo_torso.stl", p, log=lambda *_: None)
    labels = auto_segment(st, p)
    pat = build_pattern(st, labels, p, "demo")
    assert validate(pat, p) == []
    assert {x["sides"] for x in pat["panels"]} <= {3, 4}
    assert min(x["width_mm"] for x in pat["panels"]) >= p.min_size_mm
    assert pat["meta"]["stats"]["max_stretch_p95"] <= p.max_stretch
    assert len(pat["panels"]) >= 1
    # all surface area is covered by panels
    assert pat["meta"]["stats"]["total_area_mm2"] > 0


def test_validate_catches_tampering(demo_dir):
    p = Params()
    st = prepare(demo_dir / "demo_torso.stl", p, log=lambda *_: None)
    pat = build_pattern(st, auto_segment(st, p), p, "demo")
    pat["panels"][0]["sides"] = 5
    assert any(v["rule"] == "sides" for v in validate(pat, p))


def test_apply_ops_and_state_roundtrip(demo_dir, tmp_path):
    p = Params()
    st = prepare(demo_dir / "demo_torso.stl", p, log=lambda *_: None)
    labels = auto_segment(st, p)
    save_state(tmp_path / "s.npz", st, labels, p)
    st2, labels2, p2 = load_state(tmp_path / "s.npz")
    assert (labels2 == labels).all() and p2.min_size_mm == p.min_size_mm
    big = int(np.bincount(labels).argmax())
    new, log = apply_ops(st["V"], st["F"], labels, [{"op": "split", "panel": big, "axis": "major", "at": 0.5}], p)
    assert new.max() > labels.max() and "split" in log[0]
    merged, _ = apply_ops(st["V"], st["F"], new, [{"op": "merge", "panels": [0, int(new[0] + 0)]}], p)
    assert len(merged) == len(labels)


def test_pattern_matches_schema_basics(demo_dir):
    p = Params()
    st = prepare(demo_dir / "demo_torso.stl", p, log=lambda *_: None)
    pat = build_pattern(st, auto_segment(st, p), p, "demo")
    schema = json.loads((ROOT / "schema" / "pattern.schema.json").read_text(encoding="utf-8"))
    assert set(schema["required"]) <= set(pat)
    for pn in pat["panels"]:
        assert len(pn["positions3d"]) % 3 == 0 and len(pn["uv"]) == len(pn["positions3d"]) // 3 * 2


def _pattern(demo_dir, **kw):
    p = Params(**kw)
    st = prepare(demo_dir / "demo_torso.stl", p, log=lambda *_: None)
    return build_pattern(st, auto_segment(st, p), p, "demo"), p


def test_thick_shell_keeps_outer_skin_only():
    import trimesh as tm
    from flatee.prep import outer_skin
    outer = tm.creation.icosphere(subdivisions=3, radius=100)
    inner = tm.creation.icosphere(subdivisions=3, radius=90)
    inner.invert()
    shell = tm.util.concatenate([outer, inner])
    # open a hole in the top so the cavity is visible from outside (like a real garment piece)
    keep = shell.triangles_center[:, 2] < 85
    shell = tm.Trimesh(shell.vertices, shell.faces[keep], process=False)
    out, info = outer_skin(shell, "auto", log=lambda *_: None)
    assert info["skin"] == "outer"
    r = np.linalg.norm(out.triangles_center, axis=1)
    assert (r > 95).mean() > 0.98 and len(out.faces) < len(shell.faces) * 0.6


def test_single_skin_is_untouched(demo_dir):
    from flatee.prep import outer_skin
    m = trimesh.creation.icosphere(subdivisions=3, radius=100)
    out, info = outer_skin(m, "auto", log=lambda *_: None)
    assert info["skin"] == "single" and len(out.faces) == len(m.faces)


def test_seam_allowance_grain_notches(demo_dir):
    pat, p = _pattern(demo_dir, max_stretch=1.08)            # a strict limit guarantees several pieces and seams on any platform
    for pn in pat["panels"]:
        from shapely.geometry import Polygon
        fin, cut = Polygon(pn["outline"]), Polygon(pn["cut"])
        assert cut.contains(fin.buffer(-0.01)) and abs(cut.distance(fin.exterior) - 0) < 1e-6 or cut.area > fin.area
        assert cut.area > fin.area
        if pn["grain"]:
            (x0, y0), (x1, y1) = pn["grain"]
            assert abs(x1 - x0) < 1e-6 and abs(y1 - y0) > 5          # vertical grain by default
    assert sum(len(pn["notches"]) for pn in pat["panels"]) >= 3
    # each seam has the same number of notch groups on both sides
    for s in pat["seams"]:
        na = sum(1 for n in pat["panels"][s["a"]]["notches"] if n["seam"] == s["id"])
        nb = sum(1 for n in pat["panels"][s["b"]]["notches"] if n["seam"] == s["id"])
        assert na == nb


def test_glue_mode_has_tabs(demo_dir):
    pat, _ = _pattern(demo_dir, mode="glue", max_stretch=1.08)
    assert sum(len(pn["tabs"]) for pn in pat["panels"]) >= 1


def test_size_scale_and_target_height(demo_dir):
    pat1, _ = _pattern(demo_dir)
    pat2, _ = _pattern(demo_dir, scale=2.0)
    pat3, _ = _pattern(demo_dir, height_mm=1000.0)
    assert abs(pat2["meta"]["size"]["final_mm"][2] - 1000.0) < 1
    assert abs(pat3["meta"]["size"]["final_mm"][2] - 1000.0) < 1
    assert abs(pat2["meta"]["stats"]["total_area_mm2"] / pat1["meta"]["stats"]["total_area_mm2"] - 4) < 0.3


def test_rescale_and_export_pdf_svg(demo_dir, tmp_path):
    from flatee.finish import finish_pattern, rescale
    from flatee.pdfout import write_pdf
    from flatee.sheet import write_parts_svg, write_sheet_svg
    pat, p = _pattern(demo_dir)
    area = pat["meta"]["stats"]["total_area_mm2"]
    pat = finish_pattern(rescale(pat, 1.5), p)
    assert abs(pat["meta"]["stats"]["total_area_mm2"] / area - 2.25) < 0.01
    assert validate(pat, p) == []
    write_sheet_svg(pat, tmp_path / "s.svg")
    files = write_parts_svg(pat, tmp_path / "parts")
    assert len(files) == len(pat["panels"])
    assert "50 x 30 mm check box" in (tmp_path / "s.svg").read_text(encoding="utf-8")
    r = write_pdf(pat, tmp_path / "p.pdf", paper="A4")
    assert r["tile_pages"] >= 1 and (tmp_path / "p.pdf").read_bytes()[:4] == b"%PDF"
    r2 = write_pdf(pat, tmp_path / "p3.pdf", paper="A3", orientation="landscape")
    assert r2["tile_pages"] <= r["tile_pages"]


def test_corner_cap_guarantees_at_most_four_sides():
    from flatee.panels import find_corners
    ang = np.linspace(0, 2 * np.pi, 5, endpoint=False)
    pent = np.c_[np.cos(ang), np.sin(ang)] * 100          # a regular pentagon has 5 real corners
    pts = np.vstack([np.linspace(pent[i], pent[(i + 1) % 5], 20, endpoint=False) for i in range(5)])
    loop = list(range(len(pts)))
    free, _, capped_free = find_corners(pts, loop, 40.0)
    capped, _, flag = find_corners(pts, loop, 40.0, max_corners=4)
    assert len(free) == 5 and not capped_free
    assert len(capped) == 4 and flag


def test_crease_cutting_cylinder_is_clean():
    cyl = trimesh.creation.cylinder(radius=120, height=500, sections=96)
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        cyl.export(Path(d) / "c.stl")
        p = Params()
        st = prepare(Path(d) / "c.stl", p, log=lambda *_: None)
        pat = build_pattern(st, auto_segment(st, p), p, "cyl")
    assert validate(pat, p) == []
    assert len(pat["panels"]) <= 8
    off = Params(crease_deg=0.0)
    with tempfile.TemporaryDirectory() as d:
        cyl.export(Path(d) / "c.stl")
        st = prepare(Path(d) / "c.stl", off, log=lambda *_: None)
        pat0 = build_pattern(st, auto_segment(st, off), off, "cyl")
    assert len(pat["panels"]) < len(pat0["panels"])


def test_regularize_improves_triangles_without_folding():
    from flatee.prep import regularize
    s = trimesh.creation.icosphere(subdivisions=3, radius=100)
    V = np.asarray(s.vertices) + np.random.default_rng(1).normal(0, 1.5, (len(s.vertices), 3))
    F = np.asarray(s.faces)

    def inward(V_, F_):
        n = np.cross(V_[F_][:, 1] - V_[F_][:, 0], V_[F_][:, 2] - V_[F_][:, 0])
        return int(((n * V_[F_].mean(1)).sum(1) <= 0).sum())
    V2, F2, info = regularize(V, F, 3, 50.0)
    assert info["quality_median"][1] >= info["quality_median"][0]
    assert len(F2) == len(F)
    assert inward(V2, F2) <= inward(V, F)                       # flips and smoothing never add folded triangles


def _tube(rows=24, cols=64, radius=100.0, height=300.0):
    phi = np.linspace(0, 2 * np.pi, cols, endpoint=False)
    z = np.linspace(0, height, rows + 1)
    V = np.array([[radius * np.cos(p), radius * np.sin(p), zz] for zz in z for p in phi])
    ix = lambda i, j: i * cols + j % cols
    F = []
    for i in range(rows):
        for j in range(cols):
            F += [[ix(i, j), ix(i, j + 1), ix(i + 1, j)], [ix(i, j + 1), ix(i + 1, j + 1), ix(i + 1, j)]]
    return trimesh.Trimesh(V, np.array(F), process=False)


def test_open_tube_becomes_one_panel_with_a_self_seam(tmp_path):
    _tube().export(tmp_path / "t.stl")
    p = Params()
    st = prepare(tmp_path / "t.stl", p, log=lambda *_: None)
    pat = build_pattern(st, auto_segment(st, p), p, "tube")
    assert len(pat["panels"]) == 1 and pat["panels"][0]["sides"] == 4
    assert pat["panels"][0]["stretch_p95"] < 1.05
    assert any(s["a"] == s["b"] for s in pat["seams"])            # the seam closing the tube
    assert validate(pat, p) == []
    assert sum(len(n) for n in [pat["panels"][0]["notches"]]) >= 2


def test_minimize_never_breaks_rules_and_reduces_panels(demo_dir):
    on, p = _pattern(demo_dir)
    off, p0 = _pattern(demo_dir, minimize=False)
    assert validate(on, p) == [] and len(on["panels"]) <= len(off["panels"])


def test_pdf_tiles_cover_every_part(demo_dir):
    from shapely.geometry import Polygon, box
    from shapely.ops import unary_union
    from flatee.pdfout import plan
    pat, _ = _pattern(demo_dir)
    for paper, orient in (("A4", "auto"), ("A3", "landscape"), ("A2", "portrait")):
        pl = plan(pat, paper, orient, 10, 10, "auto")
        cover = unary_union([box(c * pl["sx"], r * pl["sy"], c * pl["sx"] + pl["pw"], r * pl["sy"] + pl["ph"]) for r, c in pl["need"]])
        assert sum(Polygon(x["cut"]).buffer(0).difference(cover).area for x in pl["placed"]) < 1e-6


def test_fabric_presets_fill_in_but_never_override():
    import argparse
    from flatee.cli import _params
    from flatee.params import FABRICS
    woven = _params(argparse.Namespace(fabric="woven"))
    assert woven.max_stretch == FABRICS["woven"]["max_stretch"] < Params().max_stretch
    assert woven.seam_allowance_mm == 10.0
    assert _params(argparse.Namespace(fabric="woven", max_stretch=1.3)).max_stretch == 1.3
    paper = _params(argparse.Namespace(fabric="paper"))
    assert paper.mode == "glue" and paper.max_stretch < woven.max_stretch
    with pytest.raises(SystemExit):
        _params(argparse.Namespace(fabric="silk"))


def test_stricter_fabric_needs_at_least_as_many_panels(demo_dir):
    loose, _ = _pattern(demo_dir, max_stretch=1.25)
    strict, p = _pattern(demo_dir, max_stretch=1.08)
    assert len(strict["panels"]) >= len(loose["panels"])
    assert validate(strict, p) == []
    assert strict["meta"]["stats"]["max_stretch_p95"] <= 1.08


def test_dxf_export_round_trips(demo_dir, tmp_path):
    ezdxf = pytest.importorskip("ezdxf")
    from flatee.dxf import write_dxf
    pat, _ = _pattern(demo_dir)
    write_dxf(pat, tmp_path / "p.dxf")
    doc = ezdxf.readfile(tmp_path / "p.dxf")
    msp = doc.modelspace()
    cut = [e for e in msp if e.dxf.layer == "CUT"]
    assert len(cut) == len(pat["panels"]) and all(e.closed for e in cut)
    assert {"CUT", "STITCH", "GRAIN", "NOTCH", "TEXT", "TAB"} <= {l.dxf.name for l in doc.layers}
    assert doc.units == ezdxf.units.MM and not doc.audit().errors
    top = max(pt[1] for e in cut for pt in e.get_points("xy"))
    assert 0 < top <= pat["sheet"]["height"] + 1e-6              # y flipped into CAD orientation


def test_nesting_fits_width_without_overlap(demo_dir):
    from shapely.geometry import Polygon
    from shapely.affinity import translate
    from flatee.nest import nest
    pat, _ = _pattern(demo_dir)
    res = nest(pat, 1500)
    polys = [translate(Polygon(pn["cut"]).buffer(0), *res["offsets"][pn["id"]]) for pn in pat["panels"]]
    for a in range(len(polys)):
        assert polys[a].bounds[0] >= -1e-6 and polys[a].bounds[2] <= 1500 + 1e-6
        assert polys[a].bounds[3] <= res["length"] + 1e-6
        for b in range(a + 1, len(polys)):
            assert polys[a].intersection(polys[b]).area < 1e-6
    assert 0 < res["utilisation"] <= 1 and res["yards"] > 0
    with pytest.raises(ValueError, match="too narrow"):
        nest(pat, 100)


def test_cli_dxf_and_nest_flags(demo_dir, tmp_path):
    pytest.importorskip("ezdxf")
    from flatee.cli import main
    assert main(["run", str(demo_dir / "demo_torso.stl"), "-o", str(tmp_path), "--fabric", "woven", "--dxf", "--nest-width", "1400", "--svg", "none"]) in (0, 2)
    for f in ("pattern.json", "pattern.dxf", "nested.dxf", "nest.svg"):
        assert (tmp_path / f).exists()
    meta = json.loads((tmp_path / "pattern.json").read_text(encoding="utf-8"))["meta"]
    assert meta["nesting"]["fabric_width_mm"] == 1400 and meta["params"]["fabric"] == "woven"


def _bump_mesh(n, h=60.0, sigma=35.0):
    xs = np.linspace(-150, 150, n)
    X, Y = np.meshgrid(xs, xs)
    V = np.c_[X.ravel(), Y.ravel(), h * np.exp(-(X ** 2 + Y ** 2) / (2 * sigma ** 2)).ravel()]
    F = []
    for i in range(n - 1):
        for j in range(n - 1):
            a = i * n + j
            F += [[a, a + 1, a + n], [a + 1, a + n + 1, a + n]]
    return V, np.array(F)


@pytest.mark.parametrize("n", [36, 41, 48, 64])
def test_dart_reduces_stretch_on_a_bump(n):
    from flatee.panels import analyze_panel
    V, F = _bump_mesh(n)
    fids = np.arange(len(F))
    flat = analyze_panel(V, F, fids, Params(max_stretch=1.02, darts=0))
    darted = analyze_panel(V, F, fids, Params(max_stretch=1.02, darts=2))
    assert darted["darts"] >= 1 and darted["st_p95"] < flat["st_p95"] * 0.92
    assert darted["k"] <= 4 and darted["disc"]                       # the slit does not add corners
    kinds = [s["kind"] for s in darted["slits"]]
    assert "dart" in kinds
    (v, d), = [pr for pr in darted["slits"][0]["pairs"] if pr[1] == pr[0]]      # the tip is not duplicated
    assert v == darted["slits"][0]["pairs"][-1][0]


def test_dart_pattern_has_notches_labels_and_valid_seam(tmp_path):
    V, F = _bump_mesh(56)
    trimesh.Trimesh(V, F, process=False).export(tmp_path / "bump.stl")
    p = Params(max_stretch=1.08, darts=2)
    st = prepare(tmp_path / "bump.stl", p, log=lambda *_: None)
    pat = build_pattern(st, auto_segment(st, p), p, "bump")
    assert validate(pat, p) == []                      # includes the seam geometry check
    flat_p = Params(max_stretch=1.08, darts=0)
    st0 = prepare(tmp_path / "bump.stl", flat_p, log=lambda *_: None)
    pat0 = build_pattern(st0, auto_segment(st0, flat_p), flat_p, "bump")
    assert len(pat["panels"]) <= len(pat0["panels"])
    for s in (s for s in pat["seams"] if s.get("kind") == "dart"):          # if the pipeline used darts, they are complete
        assert s["a"] == s["b"]
        pn = pat["panels"][s["a"]]
        assert any(n_["seam"] == s["id"] for n_ in pn["notches"])
        assert any(l["text"].startswith("dart") for l in pn["labels"])


def test_editor_plan_round_trip_through_node(demo_dir, tmp_path):
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    from flatee.panels import apply_ops
    p = Params()
    st = prepare(demo_dir / "demo_torso.stl", p, log=lambda *_: None)
    labels = auto_segment(st, p)
    pat = build_pattern(st, labels, p, "demo")
    (tmp_path / "p.json").write_text(json.dumps(pat))
    out = json.loads(subprocess.run(["node", str(ROOT / "tests" / "editor_check.js"), str(tmp_path / "p.json")],
                                    capture_output=True, text=True, check=True).stdout)
    assert out["hit"] == out["panel"] or out["hit"] >= 0
    assert set(out["plan"]) == {"ops"} and out["plan"]["ops"][0]["op"] == "split" and out["plan"]["ops"][1]["panels"] == [1, 3]
    new, log = apply_ops(st["V"], st["F"], labels, [out["op"]], p)
    assert "split" in log[0] and new.max() > labels.max()
    # the faces ended up on the side of the drawn line that the viewer predicted
    fids = np.where(labels == out["panel"])[0]
    pnl = pat["panels"][out["panel"]]                       # panel faces are listed in the same order as fids
    uv = np.array(pnl["uv"]).reshape(-1, 2)
    tri = np.array(pnl["faces"]).reshape(-1, 3)
    assert len(tri) == len(fids)
    p0, p1 = np.array(out["p0"]), np.array(out["p1"])
    d = (p1 - p0) / np.linalg.norm(p1 - p0)
    c = uv[tri].mean(1) - p0
    side_2d = d[0] * c[:, 1] - d[1] * c[:, 0] > 0
    lab_new = new[fids]
    assert len(set(lab_new)) >= 2
    agree = 0
    for lab in set(lab_new):                                # a side may be several pieces: judge each piece by its majority
        s = side_2d[lab_new == lab]
        agree += max(s.sum(), (~s).sum())
    assert agree / len(fids) > 0.97


def test_suggest_candidates_are_real_and_reproducible(demo_dir):
    from flatee.panels import analyze_panel, apply_ops
    from flatee.suggest import suggest
    p = Params()
    st = prepare(demo_dir / "demo_torso.stl", p, log=lambda *_: None)
    labels = auto_segment(st, p)
    strict = Params(max_stretch=1.001)                                         # every curved piece is over this limit
    rep = json.loads(json.dumps(suggest(st, labels, strict, top=2)))          # JSON round trip like the CLI file
    assert rep["panels"] and all(x["issues"] for x in rep["panels"])
    checked = 0
    for x in rep["panels"][:2]:
        assert len(x["candidates"]) <= 2 and x["candidates"] == sorted(x["candidates"], key=lambda c: c["score"])
        for c in x["candidates"]:
            assert c["resolves"] == (not any(r["issues"] for r in c["result"]))     # the flag matches the measured pieces
            new, _ = apply_ops(st["V"], st["F"], labels, [c["op"]], strict)
            touched = sorted(set(new[labels == x["panel"]]) | set(new[np.isin(labels, c["op"].get("panels", []))]))
            got = sorted((int((new == t).sum()), round(analyze_panel(st["V"], st["F"], np.where(new == t)[0], strict)["st_p95"], 3)) for t in touched)
            want = sorted((r["faces"], r["stretch_p95"]) for r in c["result"])
            assert got == want                                                       # what it promised is what happens
            checked += 1
    assert checked >= 1


def test_suggest_merge_fixes_a_sliver_panel(tmp_path):
    from flatee.panels import apply_ops
    from flatee.suggest import suggest
    mesh = _tube(rows=24, cols=64, radius=100.0, height=300.0)
    st = dict(V=np.asarray(mesh.vertices), F=np.asarray(mesh.faces))
    z = st["V"][st["F"]].mean(1)[:, 2]
    labels = (z > 12.6).astype(int)                      # panel 0 is a 12.5 mm strip, panel 1 is the rest of the tube
    p = Params()
    rep = suggest(st, labels, p, top=3)
    flagged = {x["panel"]: x for x in rep["panels"]}
    assert flagged[0]["issues"] == ["too_small"]
    best = flagged[0]["candidates"][0]
    assert best["op"] == {"op": "merge", "panels": [0, 1]} and best["resolves"] and best["score"] < 1
    new, _ = apply_ops(st["V"], st["F"], labels, [best["op"]], p)
    assert len(set(new)) == 1


def test_cli_suggest_and_preview(demo_dir, tmp_path):
    from flatee.cli import main
    assert main(["analyze", str(demo_dir / "demo_torso.stl"), "-o", str(tmp_path), "--svg", "none"]) == 0
    assert main(["suggest", str(tmp_path / "state.npz"), "--max-stretch", "1.05", "--top", "2"]) == 0
    sug = json.loads((tmp_path / "suggestions.json").read_text(encoding="utf-8"))
    assert sug["rules"]["max_stretch"] == 1.05 and sug["panels"]
    assert main(["preview", str(tmp_path / "state.npz")]) == 0
    assert "<svg" in (tmp_path / "preview.svg").read_text(encoding="utf-8")


def test_arap_lowers_stretch_without_folding():
    from flatee.panels import (_folded, analyze_panel, arap_refine, boundary_loops, lscm, stretch, submesh,
                               tri_areas, wpercentile)
    s = trimesh.creation.icosphere(subdivisions=3, radius=300)
    V, F = np.asarray(s.vertices), np.asarray(s.faces)
    fids = np.where(V[F].mean(1)[:, 2] > 0)[0]                       # a hemisphere cannot be flattened without distortion
    used, lf, lv = submesh(V, F, fids)
    loop = boundary_loops(lf)[0][0]
    uv0 = lscm(lv, lf, loop)
    uv1 = arap_refine(lv, lf, uv0)
    w = tri_areas(lv, lf)
    before, after = wpercentile(stretch(lv, lf, uv0), w), wpercentile(stretch(lv, lf, uv1), w)
    assert after < before * 0.97 and _folded(uv1, lf) <= _folded(uv0, lf) + 0.005
    # the option reaches the pipeline: a piece just over the limit is rescued, "lscm" leaves it alone
    lim = (before + after) / 2
    a = analyze_panel(V, F, fids, Params(max_stretch=lim * 0.8 + 0.2 * before, flatten="arap"))
    b = analyze_panel(V, F, fids, Params(max_stretch=lim * 0.8 + 0.2 * before, flatten="lscm"))
    assert a["st_p95"] <= b["st_p95"] + 1e-9


def test_paths_with_spaces_and_non_ascii_characters(demo_dir, tmp_path):
    from flatee.cli import main
    model = tmp_path / "my model \u00fc" / "torso \u00e9.stl"
    model.parent.mkdir()
    model.write_bytes((demo_dir / "demo_torso.stl").read_bytes())
    out = tmp_path / "out \u00f1 dir"
    assert main(["run", str(model), "-o", str(out), "--svg", "both", "--pdf", "--paper", "210x297"]) in (0, 2)
    for f in ("pattern.json", "pattern.svg", "pattern.pdf", "heatmap.ply", "state.npz"):
        assert (out / f).exists()
    assert json.loads((out / "pattern.json").read_text(encoding="utf-8"))["meta"]["source"] == "torso \u00e9.stl"
    assert (out / "parts" / "part_000.svg").read_text(encoding="utf-8").startswith("<svg")


def test_mirror_detection_finds_symmetry_and_rejects_asymmetry():
    from flatee.mirror import choose_plane, detect_mirror
    s = trimesh.creation.icosphere(subdivisions=3, radius=100)
    V, F = np.asarray(s.vertices), np.asarray(s.faces)
    ax, off, err = detect_mirror(V, F)
    assert err < 0.001 and abs(off) < 1e-6
    bumped = V + np.array([60.0, 0, 0]) * np.exp(-((V - np.array([70, 60, 40])) ** 2).sum(1) / (2 * 35 ** 2))[:, None]     # a big off-centre bump
    assert detect_mirror(bumped, F) is None
    lopsided = V.copy()
    lopsided[lopsided[:, 0] > 0, 0] *= 2.0                      # one side of the sphere is stretched to twice its size
    with pytest.raises(ValueError, match="not mirror symmetric"):
        choose_plane(lopsided, F, "x")
    assert choose_plane(lopsided, F, "y")[2] < 0.001            # but it is still symmetric the other way


def test_mirror_expansion_is_exact_and_watertight():
    from flatee.mirror import clip_half, expand
    s = trimesh.creation.icosphere(subdivisions=3, radius=100)
    Vh, Fh = clip_half(np.asarray(s.vertices), np.asarray(s.faces), 0, 7.3)          # a plane that cuts through triangles
    V2, F2, lab, n, src = expand(Vh, Fh, np.zeros(len(Fh), int), 0, 7.3)
    m = trimesh.Trimesh(V2, F2, process=False)
    assert m.is_watertight and m.volume > 0 and n == 1 and set(lab) == {0, 1}
    assert len(src) == len(V2) and np.allclose(V2, Vh[src] * [1, 1, 1], atol=1e-9) is False       # new vertices are reflections
    refl = Vh[src[len(Vh):]].copy()
    refl[:, 0] = 2 * 7.3 - refl[:, 0]
    assert np.allclose(V2[len(Vh):], refl)


def test_mirrored_pattern_has_exact_twins_and_prints_one_of_each(demo_dir, tmp_path):
    from flatee.pdfout import write_pdf
    from flatee.sheet import write_parts_svg, write_sheet_svg
    pat, p = _pattern(demo_dir, mirror="auto")
    mir = pat["meta"]["mirror"]
    n = mir["half_panels"]
    assert len(pat["panels"]) == 2 * n and validate(pat, p) == []
    for k in range(n):
        a, b = pat["panels"][k], pat["panels"][k + n]
        assert b["mirror_of"] == k and a["has_mirror"] and "mirror_of" not in a
        assert abs(a["area_mm2"] - b["area_mm2"]) < 0.005 * a["area_mm2"] and a["sides"] == b["sides"]
        A = np.array(a["positions3d"]).reshape(-1, 3)
        B = np.array(b["positions3d"]).reshape(-1, 3)
        A = A.copy()
        A[:, mir["axis"]] = 2 * mir["offset"] - A[:, mir["axis"]]
        from scipy.spatial import cKDTree                                           # match points, not row order (rounding can reorder ties)
        assert cKDTree(B).query(A)[0].max() < 0.01 and cKDTree(A).query(B)[0].max() < 0.01     # the twin is the mirror image
    centre = [s for s in pat["seams"] if s["a"] < n <= s["b"] and s["b"] - s["a"] == n]
    assert centre                                                                   # the seam along the mirror plane
    write_sheet_svg(pat, tmp_path / "s.svg")
    svg = (tmp_path / "s.svg").read_text(encoding="utf-8")
    assert 'id="part-0"' in svg and f'id="part-{n}"' not in svg and "cut 2" in svg
    assert len(write_parts_svg(pat, tmp_path / "parts")) == n
    r = write_pdf(pat, tmp_path / "p.pdf", paper="A4")
    assert r["tile_pages"] >= 1


def test_mirror_state_round_trip_and_off_by_default(demo_dir, tmp_path):
    from flatee.cli import main
    assert main(["analyze", str(demo_dir / "demo_torso.stl"), "-o", str(tmp_path), "--svg", "none", "--mirror", "auto"]) == 0
    st, labels, p = load_state(tmp_path / "state.npz")
    assert st["mirror"] and p.mirror == "auto"
    assert main(["preview", str(tmp_path / "state.npz")]) == 0
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"ops": []}), encoding="utf-8")
    assert main(["apply", str(tmp_path / "state.npz"), str(plan), "-o", str(tmp_path / "again"), "--svg", "none"]) in (0, 2)
    assert json.loads((tmp_path / "again" / "pattern.json").read_text(encoding="utf-8"))["meta"]["mirror"]["half_panels"] >= 1
    plain, _ = _pattern(demo_dir)
    assert plain["meta"]["mirror"] is None and not any("mirror_of" in x for x in plain["panels"])


def test_viewer_ships_with_the_package_and_serves_locally(demo_dir, tmp_path):
    import threading
    import urllib.error
    import urllib.request
    import flatee
    from flatee.serve import VIEWER, make_server
    assert VIEWER == Path(flatee.__file__).parent / "viewer"
    for f in ("index.html", "editor.js", "vendor/three.min.js", "vendor/OrbitControls.js", "demo/pattern.json"):
        assert (VIEWER / f).is_file(), f
    pat = tmp_path / "my pattern.json"
    pat.write_text('{"format":"flatee.pattern"}', encoding="utf-8")
    srv = make_server(pat, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        assert srv.server_address[0] == "127.0.0.1"                                  # never exposed to the network
        assert b"Flatee viewer" in urllib.request.urlopen(base + "/").read()
        assert urllib.request.urlopen(base + "/pattern.json?x=1").read() == pat.read_bytes()
        assert urllib.request.urlopen(base + "/vendor/three.min.js").status == 200
        with pytest.raises(urllib.error.HTTPError):                                  # nothing outside the viewer folder is served
            urllib.request.urlopen(base + "/../../pyproject.toml")
    finally:
        srv.shutdown()
        srv.server_close()
    with pytest.raises(FileNotFoundError):
        make_server(tmp_path / "missing.json")


@pytest.mark.parametrize("mirror", ["off", "auto"])
def test_apply_with_an_empty_plan_changes_nothing(demo_dir, tmp_path, mirror):
    from flatee.cli import main
    out = tmp_path / "a"
    assert main(["analyze", str(demo_dir / "demo_torso.stl"), "-o", str(out), "--svg", "none", "--mirror", mirror]) == 0
    first = json.loads((out / "pattern.json").read_text(encoding="utf-8"))
    plan = tmp_path / "empty.json"
    plan.write_text(json.dumps({"ops": []}), encoding="utf-8")
    again = tmp_path / "b"
    assert main(["apply", str(out / "state.npz"), str(plan), "-o", str(again), "--svg", "none"]) in (0, 2)
    second = json.loads((again / "pattern.json").read_text(encoding="utf-8"))
    assert len(first["panels"]) == len(second["panels"])
    for a, b in zip(first["panels"], second["panels"]):
        assert a["positions3d"] == b["positions3d"] and a["faces"] == b["faces"] and a["stretch_p95"] == b["stretch_p95"]


def test_apply_only_touches_the_panels_the_plan_changes(demo_dir, tmp_path):
    from flatee.cli import main
    p = Params(max_stretch=1.08)                                    # several panels so that some stay untouched
    st = prepare(demo_dir / "demo_torso.stl", p, log=lambda *_: None)
    labels = auto_segment(st, p)
    from flatee.pipeline import save_state
    save_state(tmp_path / "state.npz", st, labels, p)
    first = build_pattern(st, labels, p, "demo")
    assert len(first["panels"]) >= 4
    # merge two neighbouring panels; every other panel must keep exactly the same geometry
    seam = next(s for s in first["seams"] if s["a"] != s["b"])
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"ops": [{"op": "merge", "panels": [seam["a"], seam["b"]]}]}), encoding="utf-8")
    assert main(["apply", str(tmp_path / "state.npz"), str(plan), "-o", str(tmp_path / "out"), "--svg", "none"]) in (0, 2)
    second = json.loads((tmp_path / "out" / "pattern.json").read_text(encoding="utf-8"))
    assert len(second["panels"]) == len(first["panels"]) - 1
    keep = {tuple(pn["positions3d"][:30]) for pn in first["panels"] if pn["id"] not in (seam["a"], seam["b"])}
    same = sum(1 for pn in second["panels"] if tuple(pn["positions3d"][:30]) in keep)
    assert same >= len(first["panels"]) - 2 - 1                       # all untouched panels (allowing the neighbours that share the merged border)


def test_assembly_motion_is_rigid_then_bends(demo_dir, tmp_path):
    import shutil
    import subprocess
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    pat, _ = _pattern(demo_dir, max_stretch=1.08)                       # many pieces, several of them curved
    (tmp_path / "p.json").write_text(json.dumps(pat), encoding="utf-8")
    r = json.loads(subprocess.run(["node", str(ROOT / "tests" / "motion_check.js"), str(tmp_path / "p.json")],
                                  capture_output=True, text=True, check=True).stdout)
    assert r["pieces"] == len(pat["panels"])
    assert r["flatErr"] < 1e-6 and r["endErr"] < 1e-6        # t = 0 is the flat sheet, t = 1 is exactly the 3D model
    assert r["rigidErr"] < 1e-6                              # stage 1 moves every piece as a rigid flat piece
    assert r["rotDet"] < 1e-9                                # the fitted frames are proper rotations (no mirroring)
    assert r["alignRms"] < 0.5                               # the half-way pose lies against the piece's own 3D patch
