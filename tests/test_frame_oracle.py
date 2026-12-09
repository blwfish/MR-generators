"""FROZEN legacy frame oracle (spec D10): the generator's casing and sill must equal what the legacy sketch tree
produced, for the six presets plus four off-preset frame parameter sets. The reference boxes were recorded from the
legacy file (tests/legacy_frame_reference.py, by tools/record_frame_oracle.py, which asserted legacy == boxes at
record time), so this test needs neither the legacy file nor the code under test to define 'correct'.

A volume or bounding-box match is NOT the oracle (a casing with the flange on the wrong face has the same volume and
bbox); the oracle is the two-way set difference of the shapes."""
import pytest

from mr_generators.sash_window import geometry as g
from tests.fc_harness import REPO, fc, install, needs_fc
from tests.legacy_frame_reference import REFERENCE

IDS = [r["name"] for r in REFERENCE]


def layout_of(rec):
    return g.build_layout(g.WindowInputs(**rec["inputs"]), g.SettingsValues(**rec["settings"]))


def test_reference_covers_the_six_presets_and_the_four_off_preset_sets():
    assert IDS[:6] == ["Gville-Station-main", "Gville-Station-upper", "Gville-Station-bathroom", "G-cabin-main",
                       "G-cabin-center", "G-cabin-bay-side"]
    assert len(IDS) == 10 and len(set(IDS)) == 10
    off = [r for r in REFERENCE if r["overrides_in_inches"]]
    assert len(off) == 4
    # the off-preset sets really do vary the cross-section (casing width, depth, footer, extra footer)
    sections = {(r["inputs"]["casing_width"], r["inputs"]["casing_depth"], r["inputs"]["footer_height"],
                 r["inputs"]["extra_footer"]) for r in REFERENCE}
    assert len(sections) == 5                       # the six presets share ONE cross-section, plus four others


def test_every_record_was_asserted_equal_at_record_time():
    for rec in REFERENCE:
        for part in ("casing", "sill"):
            assert max(rec["set_difference_at_record_time"][part]) <= 1e-6, (rec["name"], part)


@pytest.mark.parametrize("rec", REFERENCE, ids=IDS)
def test_pure_frame_boxes_equal_the_frozen_extents(rec):
    # plain pytest, no FreeCAD: the box construction in geometry.py has not drifted from what was recorded
    fb = g.frame_boxes(layout_of(rec))
    flat = lambda boxes: [v for b in boxes for v in b]
    assert flat(fb[n] for n in g.CASING_BOX_NAMES) == pytest.approx(flat(rec["casing_boxes"]), abs=1e-12)
    assert list(fb["sill"]) == pytest.approx(list(rec["sill_box"]), abs=1e-12)


@pytest.mark.parametrize("rec", REFERENCE, ids=IDS)
def test_legacy_sash_planes_equal_the_generators(rec):
    L = layout_of(rec)
    up, lo = g.sash_specs(L)
    assert [up.plate.y0, up.plate.y1] == pytest.approx(rec["legacy_sash_y"]["upper"], abs=1e-6)
    assert [lo.plate.y0, lo.plate.y1] == pytest.approx(rec["legacy_sash_y"]["lower"], abs=1e-6)


@needs_fc
def test_built_casing_and_sill_equal_the_legacy_frame(tmp_path):
    ud = install(tmp_path)
    r, _ = fc(ud, f"""
        ns = {{}}
        exec(open({str(REPO / "tests" / "legacy_frame_reference.py")!r}).read(), ns)
        from mr_generators.sash_window import geometry as g, shapes
        import Part
        def box(b): return Part.makeBox(b[1]-b[0], b[3]-b[2], b[5]-b[4], App.Vector(b[0], b[2], b[4]))
        out = {{}}
        for rec in ns["REFERENCE"]:
            L = g.build_layout(g.WindowInputs(**rec["inputs"]), g.SettingsValues(**rec["settings"]))
            parts = shapes.build_parts(L)
            bs = [box(b) for b in rec["casing_boxes"]]
            ref_casing = bs[0].fuse(bs[1:]).removeSplitter()
            ref_sill = box(rec["sill_box"])
            c, s = parts["casing"], parts["sill"]
            bb = lambda sh: [sh.BoundBox.XMin, sh.BoundBox.XMax, sh.BoundBox.YMin, sh.BoundBox.YMax, sh.BoundBox.ZMin, sh.BoundBox.ZMax]
            probes = {{k: [v["inside"], c.isInside(App.Vector(*v["point"]), 1e-7, True)] for k, v in rec["probes"].items()}}
            out[rec["name"]] = {{"casing_diff": [c.cut(ref_casing).Volume, ref_casing.cut(c).Volume],
                                "sill_diff": [s.cut(ref_sill).Volume, ref_sill.cut(s).Volume],
                                "casing_vol": [c.Volume, rec["casing_volume"]], "sill_vol": [s.Volume, rec["sill_volume"]],
                                "casing_bbox": [bb(c), rec["casing_bbox"]], "sill_bbox": [bb(s), rec["sill_bbox"]],
                                "probes": probes, "one_solid": len(c.Solids) == 1}}
        dump(out)
    """)
    assert set(r) == set(IDS)
    for name, o in r.items():
        assert max(o["casing_diff"]) <= 1e-6 and max(o["sill_diff"]) <= 1e-6, name       # the oracle proper
        assert o["casing_vol"][0] == pytest.approx(o["casing_vol"][1], abs=1e-6), name  # extra checks, not the oracle
        assert o["sill_vol"][0] == pytest.approx(o["sill_vol"][1], abs=1e-6), name
        assert o["casing_bbox"][0] == pytest.approx(o["casing_bbox"][1], abs=1e-6), name
        assert o["sill_bbox"][0] == pytest.approx(o["sill_bbox"][1], abs=1e-6), name
        assert all(a == b for a, b in o["probes"].values()), (name, o["probes"])
        assert o["one_solid"], name
