"""DXF export (millimetres, y up) for cutters, plotters and CAD. Needs the optional extra: pip install 'flatee[dxf]'."""
from pathlib import Path


def write_dxf(pat, path, layout=None):
    try:
        import ezdxf
    except ImportError as e:
        raise RuntimeError("DXF export needs the optional extra: pip install 'flatee[dxf]'") from e
    doc = ezdxf.new("R2010", setup=True)
    doc.units = ezdxf.units.MM
    for name, color, ltype in (("CUT", 7, "CONTINUOUS"), ("STITCH", 1, "DASHED"), ("GRAIN", 8, "CONTINUOUS"),
                               ("NOTCH", 7, "CONTINUOUS"), ("TEXT", 5, "CONTINUOUS"), ("TAB", 30, "CONTINUOUS")):
        doc.layers.add(name, color=color, linetype=ltype)
    msp = doc.modelspace()
    H = pat["sheet"]["height"] if layout is None else layout["height"]
    for pn in pat["panels"]:
        if not pn["cut"]:
            continue
        dx, dy = (0.0, 0.0) if layout is None else layout["offsets"][pn["id"]]
        P = lambda pt: (pt[0] + dx, H - (pt[1] + dy))                       # y-down sheet to y-up CAD
        i = pn["id"]
        msp.add_lwpolyline([P(p) for p in pn["cut"]], close=True, dxfattribs={"layer": "CUT"})
        msp.add_lwpolyline([P(p) for p in pn["outline"]], close=True, dxfattribs={"layer": "STITCH"})
        for t in pn.get("tabs", []):
            msp.add_lwpolyline([P(p) for p in t["poly"]], close=True, dxfattribs={"layer": "TAB"})
        for n in pn["notches"]:
            msp.add_line(P(n["a"]), P(n["b"]), dxfattribs={"layer": "NOTCH"})
        if pn.get("grain"):
            msp.add_line(P(pn["grain"][0]), P(pn["grain"][1]), dxfattribs={"layer": "GRAIN"})
            for tip, frm in ((pn["grain"][0], pn["grain"][1]), (pn["grain"][1], pn["grain"][0])):
                import math
                a = math.atan2(P(tip)[1] - P(frm)[1], P(tip)[0] - P(frm)[0])
                for s in (2.7, -2.7):
                    msp.add_line(P(tip), (P(tip)[0] + 3 * math.cos(a + s), P(tip)[1] + 3 * math.sin(a + s)), dxfattribs={"layer": "GRAIN"})
        x, y = P(pn["label_at"])
        f, c = pn["size_mm"]["finished"], pn["size_mm"]["cut"]
        msp.add_text(f"#{i}", height=7, dxfattribs={"layer": "TEXT", "insert": (x + 4, y + 2)})
        msp.add_text(f"{pn['sides']} sides, finished {f[0]:.0f} x {f[1]:.0f} mm, cut {c[0]:.0f} x {c[1]:.0f} mm", height=3,
                     dxfattribs={"layer": "TEXT", "insert": (x + 4, y - 3)})
        for l in pn["labels"]:
            lx, ly = P(l["at"])
            msp.add_text(l["text"].replace("\u2192", "->"), height=l["size"], dxfattribs={"layer": "TEXT", "insert": (lx - 6, ly)})
    doc.saveas(str(Path(path)))
    return path
