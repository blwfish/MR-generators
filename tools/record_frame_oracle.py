"""Record the FROZEN legacy frame oracle (spec section 3, D10). Needs FreeCAD; run on a COPY of the legacy file.

    MR_REPO=/path/to/MR-generators LEGACY_COPY=/path/to/copy.FCStd LEGACY_REV=<git rev of the legacy file> \\
        OUT_FILE=tests/legacy_frame_reference.py FreeCADCmd tools/record_frame_oracle.py

(The output goes to OUT_FILE because FreeCADCmd appends its own banner to stdout.)

For each frame parameter set it (1) drives the legacy spreadsheet on the copy, (2) ASSERTS AT RECORD TIME that the
legacy casing (Sweep001) and sill (Extrude010) equal the section-2 box construction (both set differences <= 1e-6 mm^3),
and (3) prints the box extents, volumes, bounding boxes, probe truths and legacy sash Y-extents as a Python module.
The committed test rebuilds the reference boxes from the stored extents, so the oracle stays valid after the legacy
file changes and is independent of the code under test.
"""
import os
import pprint
import sys

import FreeCAD as App
import Part

sys.path.insert(0, os.environ["MR_REPO"])
from mr_generators.sash_window import geometry as g

TOL = 1e-6
IN = 25.4
doc = App.openDocument(os.environ["LEGACY_COPY"])
sheet = next(o for o in doc.Objects if o.TypeId == "Spreadsheet::Sheet" and o.Label == "winp")
fusion, casing_obj, sill_obj = doc.getObject("Fusion"), doc.getObject("Sweep001"), doc.getObject("Extrude010")
upper_obj, lower_obj = doc.getObject("Cut003"), doc.getObject("Cut")
ROW = {name: 9 + i for i, name in enumerate(fusion.getEnumerationsOfProperty("Model"))}
S = g.SettingsValues(scale=float(sheet.get("scale")), thickness=sheet.get("materialThickness").Value, kerf=sheet.get("kerf").Value)

# name, legacy preset row, overrides of casing width / depth / footer / extra footer / width / height (inches; None = keep)
SETS = [(m, m, {}) for m in ("Gville-Station-main", "Gville-Station-upper", "Gville-Station-bathroom",
                             "G-cabin-main", "G-cabin-center", "G-cabin-bay-side")] + [
    ("off-2-3-2-0-on-4x6", "Gville-Station-main", {"G": 2, "H": 3, "I": 2, "J": 0}),
    ("off-6-8-5-2-on-4x6", "Gville-Station-main", {"G": 6, "H": 8, "I": 5, "J": 2}),
    ("off-0.86-1.4-1-0.1-on-4x6", "Gville-Station-main", {"G": 0.86, "H": 1.4, "I": 1, "J": 0.1}),
    ("off-4-2.5-3-0.1-on-1x1ft", "Gville-Station-main", {"G": 4, "H": 2.5, "I": 3, "J": 0.1, "B": 12, "C": 12}),
]


def value(row, col):
    v = sheet.get("%s%d" % (col, row))
    return v.Value if hasattr(v, "Value") else float(v)


def bbox_of(s):
    b = s.BoundBox
    return [round(v, 9) for v in (b.XMin, b.XMax, b.YMin, b.YMax, b.ZMin, b.ZMax)]


def box_shape(b):
    return Part.makeBox(b[1] - b[0], b[3] - b[2], b[5] - b[4], App.Vector(b[0], b[2], b[4]))


def fuse_all(boxes):
    shapes = [box_shape(b) for b in boxes]
    return shapes[0].fuse(shapes[1:]).removeSplitter()


def assert_equal(label, legacy, ref):
    a, b = legacy.cut(ref).Volume, ref.cut(legacy).Volume
    assert a <= TOL and b <= TOL, "%s: legacy.cut(ref)=%g ref.cut(legacy)=%g" % (label, a, b)
    return a, b


records = []
for name, model, over in SETS:
    fusion.Model = model
    row = ROW[model]
    for col, inches in over.items():
        sheet.set("%s%d" % (col, row), "=%s in" % inches)
    doc.recompute()
    inputs = {"width": value(row, "B"), "height": value(row, "C"), "panes_wide": int(sheet.get("D%d" % row)),
              "panes_high": int(sheet.get("E%d" % row)), "mullion": value(row, "F"), "casing_width": value(row, "G"),
              "casing_depth": value(row, "H"), "footer_height": value(row, "I"), "extra_footer": value(row, "J")}
    L = g.build_layout(g.WindowInputs(**inputs), S)
    fb = g.frame_boxes(L)
    casing_ext = [tuple(fb[n]) for n in g.CASING_BOX_NAMES]
    sill_ext = tuple(fb["sill"])
    # the Box tuple is (x0, x1, y0, y1, z0, z1), the same order box_shape() takes
    ref_casing, ref_sill = fuse_all(casing_ext), box_shape(sill_ext)
    lc, ls = casing_obj.Shape, sill_obj.Shape
    cc = assert_equal(name + " casing", lc, ref_casing)
    sc = assert_equal(name + " sill", ls, ref_sill)
    a, bb, t, cw, d = L.op_width / 2, L.op_height / 2, L.t, L.casing_width, L.casing_depth
    probes = [("flange_front_inside", (a - t + cw * 0.5 + t * 0.5 if cw > 2 * t else a + (cw - t) / 2, t / 2, 0.0)),
              ("flange_back_outside", (a + (cw - t) * 0.75, d - t / 2, 0.0)),
              ("lip_mid_inside", (a - t / 2, d / 2, 0.0)),
              ("head_flange_front_inside", (0.0, t / 2, bb + (cw - t) / 2)),
              ("head_flange_back_outside", (0.0, d - t / 2, bb + (cw - t) / 2)),
              ("below_casing_outside", (a - t / 2, d / 2, -bb - t / 2)),
              ("beyond_flange_outside", (a - t + cw + 0.05, t / 2, 0.0))]
    probe_truth = {}
    for label, p in probes:
        v = App.Vector(*p)
        legacy_says = lc.isInside(v, 1e-7, True)
        ref_says = ref_casing.isInside(v, 1e-7, True)
        assert legacy_says == ref_says, "%s probe %s legacy=%s ref=%s" % (name, label, legacy_says, ref_says)
        probe_truth[label] = {"point": p, "inside": bool(legacy_says)}
    ysash = {"upper": bbox_of(upper_obj.Shape)[2:4], "lower": bbox_of(lower_obj.Shape)[2:4]}
    assert abs(ysash["upper"][0] - (d - 2 * t)) < TOL and abs(ysash["upper"][1] - (d - t)) < TOL, name
    assert abs(ysash["lower"][0] - (d - t)) < TOL and abs(ysash["lower"][1] - d) < TOL, name
    records.append({
        "name": name, "legacy_model": model, "overrides_in_inches": over,
        "inputs": inputs, "settings": {"scale": S.scale, "thickness": S.thickness, "kerf": S.kerf},
        "casing_boxes": casing_ext, "sill_box": sill_ext,
        "casing_volume": round(lc.Volume, 9), "sill_volume": round(ls.Volume, 9), "casing_bbox": bbox_of(lc), "sill_bbox": bbox_of(ls),
        "set_difference_at_record_time": {"casing": [round(v, 9) for v in cc], "sill": [round(v, 9) for v in sc]},
        "probes": probe_truth, "legacy_sash_y": ysash,
    })

header = (
    '"""FROZEN legacy frame oracle (spec D10). GENERATED by tools/record_frame_oracle.py - do not edit by hand.\n'
    "Recorded from general-windows.FCStd (git rev %s) on a copy; every set asserted legacy == box construction at\n"
    "record time (both set differences <= %g mm^3). Box tuples are (x0, x1, y0, y1, z0, z1), model-scale mm.\"\"\"\n"
    % (os.environ.get("LEGACY_REV", "?"), TOL))
with open(os.environ["OUT_FILE"], "w") as out:
    out.write(header + "REFERENCE = " + pprint.pformat(records, width=120, sort_dicts=False) + "\n")
