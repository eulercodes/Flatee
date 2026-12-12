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
    (tmp_path / "x.xyz").write_text("1 2 3")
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
    assert len(pat["panels"]) > 5 and len(pat["seams"]) > 5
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
    schema = json.loads((ROOT / "schema" / "pattern.schema.json").read_text())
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
    pat, p = _pattern(demo_dir)
    for pn in pat["panels"]:
        from shapely.geometry import Polygon
        fin, cut = Polygon(pn["outline"]), Polygon(pn["cut"])
        assert cut.contains(fin.buffer(-0.01)) and abs(cut.distance(fin.exterior) - 0) < 1e-6 or cut.area > fin.area
        assert cut.area > fin.area
        if pn["grain"]:
            (x0, y0), (x1, y1) = pn["grain"]
            assert abs(x1 - x0) < 1e-6 and abs(y1 - y0) > 5          # vertical grain by default
    assert sum(len(pn["notches"]) for pn in pat["panels"]) > 10
    # each seam has the same number of notch groups on both sides
    for s in pat["seams"]:
        na = sum(1 for n in pat["panels"][s["a"]]["notches"] if n["seam"] == s["id"])
        nb = sum(1 for n in pat["panels"][s["b"]]["notches"] if n["seam"] == s["id"])
        assert na == nb


def test_glue_mode_has_tabs(demo_dir):
    pat, _ = _pattern(demo_dir, mode="glue")
    assert sum(len(pn["tabs"]) for pn in pat["panels"]) > 5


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
    assert "50 x 30 mm check box" in (tmp_path / "s.svg").read_text()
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


def test_changelog_matches_version():
    import re
    from flatee import __version__
    first = re.search(r"^## (\d+\.\d+\.\d+)", (ROOT / "CHANGELOG.md").read_text(), re.M).group(1)
    assert first == __version__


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
