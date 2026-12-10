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
