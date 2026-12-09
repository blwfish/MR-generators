"""Part-based builder (shapes.py). Each scenario runs in a FRESH FreeCADCmd process (FreeCAD's embedded Python
has no pytest) and reports JSON; set FREECADCMD to a FreeCADCmd binary to run these, otherwise they skip."""
import json
import os
import subprocess
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
FC = os.environ.get("FREECADCMD")
needs_fc = pytest.mark.skipif(not FC or not Path(FC).exists(), reason="set FREECADCMD to run")
MARK = "@@RESULT@@"

PREAMBLE = f'''
import sys, json, time
sys.path.insert(0, {str(REPO)!r})
import FreeCAD as App, Part
from mr_generators.sash_window import geometry as g, shapes as sh
from tests.sash_fixtures import *
def dump(r): print({MARK!r} + json.dumps(r))
'''


def fc(tmp_path, body, timeout=300):
    script = tmp_path / "scenario.py"
    script.write_text(PREAMBLE + textwrap.dedent(body))
    p = subprocess.run([FC, "-c", f"exec(open({str(script)!r}).read())"], capture_output=True, text=True,
                       timeout=timeout, check=False)
    out = p.stdout + p.stderr
    lines = [ln for ln in out.splitlines() if ln.startswith(MARK)]
    assert lines, "scenario produced no result:\n" + out[-3000:]
    return json.loads(lines[-1][len(MARK):])


# ---------------------------------------------------------------- the build matrix

@needs_fc
def test_every_preset_at_every_position_is_one_valid_solid(tmp_path):
    r = fc(tmp_path, '''
        rows = []
        for name, (w, _) in PRESETS.items():
            for pu in (0, 1, 50, 99, 100):
                for pl in (0, 1, 50, 99, 100):
                    res = sh.build_window(g.WindowInputs(**{**w.__dict__, "upper_open": pu, "lower_open": pl}), S87)
                    s = res.solid
                    rows.append([name, pu, pl, s.ShapeType, s.isValid(), len(s.Solids), s.Volume, res.code])
        dump(rows)
    ''')
    assert len(r) == 5 * 25
    assert all(row[3] == "Solid" and row[4] and row[5] == 1 and row[6] > 0 and row[7] == "OK" for row in r)
    for name in {row[0] for row in r}:
        vols = [row[6] for row in r if row[0] == name]
        assert max(vols) / min(vols) < 1.06, (name, min(vols), max(vols))      # varies a little with position (~2%)


@needs_fc
def test_clamped_window_still_produces_geometry(tmp_path):
    r = fc(tmp_path, '''
        res = sh.build_window(g.WindowInputs(**{**MAIN.__dict__, "upper_open": 150, "lower_open": -3}), S87)
        dump([res.code, res.solid.ShapeType, res.solid.isValid(), sorted(res.derived)])
    ''')
    assert r[:3] == ["CLAMPED", "Solid", True]
    assert r[3] == ["OpHeight", "OpWidth", "PaneHeight", "PaneWidth", "PunchoutHeight", "PunchoutWidth"]


@needs_fc
def test_derived_values_come_from_the_layout(tmp_path):
    r = fc(tmp_path, '''
        res = sh.build_window(MAIN, S87)
        L = g.build_layout(MAIN, S87)
        dump([res.derived, L.derived()])
    ''')
    assert r[0] == r[1] and r[0]["OpWidth"] == pytest.approx(13.8138, abs=6e-5)


# ---------------------------------------------------------------- pre-fuse parts (frame oracle, sashes)

@needs_fc
def test_main_frame_parts_match_the_legacy_measurements(tmp_path):
    r = fc(tmp_path, '''
        L = g.build_layout(MAIN, S87)
        p = sh.build_parts(L)
        c, s = p["casing"], p["sill"]
        pt = lambda x, y, z: c.isInside(App.Vector(x, y, z), 1e-7, True)
        dump({"casing_vol": c.Volume, "casing_solids": len(c.Solids), "casing_type": c.ShapeType,
              "casing_valid": c.isValid(), "sill_vol": s.Volume,
              "cbb": [c.BoundBox.XMin, c.BoundBox.XMax, c.BoundBox.YMin, c.BoundBox.YMax, c.BoundBox.ZMin, c.BoundBox.ZMax],
              "sbb": [s.BoundBox.XMin, s.BoundBox.XMax, s.BoundBox.YMin, s.BoundBox.YMax, s.BoundBox.ZMin, s.BoundBox.ZMax],
              "probes": [pt(7.4, 0.1, 0), pt(7.4, 1.1, 0), pt(0, 0.1, 10.6), pt(0, 1.1, 10.6), pt(6.8, 0.6, 0)],
              "common_casing_sill": c.common(s).Volume})
    ''')
    assert r["casing_vol"] == pytest.approx(20.538, abs=2e-3)
    assert r["sill_vol"] == pytest.approx(2.667, abs=1e-3)
    assert (r["casing_solids"], r["casing_type"], r["casing_valid"]) == (1, "Solid", True)    # ONE solid, not a compound
    assert r["cbb"][1] == pytest.approx(7.583, abs=1e-3) and r["cbb"][5] == pytest.approx(11.086, abs=1e-3)
    assert r["cbb"][4] == pytest.approx(-20.8207 / 2, abs=1e-3)                                # 3-sided U: ends at the sill top
    assert r["sbb"][1] == pytest.approx(7.612, abs=1e-3)
    assert (r["sbb"][4], r["sbb"][5]) == (pytest.approx(-11.286, abs=1e-3), pytest.approx(-10.410, abs=1e-3))
    assert r["probes"] == [True, False, True, False, True]          # flange on the y=0 face; lip full depth
    assert r["common_casing_sill"] == pytest.approx(0, abs=1e-9)    # coincident faces only, hence the bridges


@needs_fc
def test_sash_solids_planes_and_mirror(tmp_path):
    r = fc(tmp_path, '''
        out = {}
        for name, (w, _) in PRESETS.items():
            L = g.build_layout(w, S87)
            p = sh.build_parts(L)
            row = {}
            for k in ("upper", "lower"):
                s = p[k]; b = s.BoundBox
                cell = L.pane_width * L.pane_height * L.t
                row[k] = {"solids": len(s.Solids), "valid": s.isValid(), "vol": s.Volume,
                          "expected": (2 * (L.op_width / 2) * L.sash_height * L.t) - L.n_cols * L.rows_per_sash * cell,
                          "bb": [b.XMin, b.XMax, b.YMin, b.YMax, b.ZMin, b.ZMax]}
            row["D"] = L.casing_depth; row["t"] = L.t; row["h2"] = L.op_height / 2; row["o"] = L.overlap
            row["common_ul"] = p["upper"].common(p["lower"]).Volume
            fr = p["casing"].fuse([p["sill"]] + p["bridges"])
            row["common_sash_frame"] = [p["upper"].common(fr).Volume, p["lower"].common(fr).Volume]
            out[name] = row
        dump(out)
    ''')
    for name, row in r.items():
        for k in ("upper", "lower"):
            s = row[k]
            assert (s["solids"], s["valid"]) == (1, True), (name, k)
            assert s["vol"] == pytest.approx(s["expected"], rel=1e-9), (name, k)
        D, t, h2, o = row["D"], row["t"], row["h2"], row["o"]
        u, lo = row["upper"]["bb"], row["lower"]["bb"]
        assert (u[2], u[3]) == (pytest.approx(D - 2 * t), pytest.approx(D - t))            # upper plane
        assert (lo[2], lo[3]) == (pytest.approx(D - t), pytest.approx(D))                  # lower plane
        assert (u[4], u[5]) == (pytest.approx(-o / 2), pytest.approx(h2))
        assert (lo[4], lo[5]) == (pytest.approx(-h2), pytest.approx(o / 2))                # z-mirror
        assert row["common_ul"] == pytest.approx(0, abs=1e-9)                              # never interfere
        assert all(v > 1e-6 for v in row["common_sash_frame"]), name                       # contact is by OVERLAP with the lip


@needs_fc
def test_sash_positions_move_by_the_travel(tmp_path):
    r = fc(tmp_path, '''
        L0 = g.build_layout(MAIN, S87)
        w100 = g.WindowInputs(**{**MAIN.__dict__, "upper_open": 100, "lower_open": 100})
        L = g.build_layout(w100, S87)
        p0, p = sh.build_parts(L0), sh.build_parts(L)
        dump({"T": L.travel, "up0": p0["upper"].BoundBox.ZMin, "up": p["upper"].BoundBox.ZMin,
              "lo0": p0["lower"].BoundBox.ZMax, "lo": p["lower"].BoundBox.ZMax})
    ''')
    assert r["up"] - r["up0"] == pytest.approx(-r["T"]) and r["lo"] - r["lo0"] == pytest.approx(r["T"])


# ---------------------------------------------------------------- the fused result

@needs_fc
def test_fused_volume_is_less_than_the_parts_by_the_overlaps(tmp_path):
    r = fc(tmp_path, '''
        L = g.build_layout(MAIN, S87)
        p = sh.build_parts(L)
        total = p["casing"].Volume + p["sill"].Volume + sum(b.Volume for b in p["bridges"]) + p["upper"].Volume + p["lower"].Volume
        dump([total, sh.build_window(MAIN, S87).solid.Volume])
    ''')
    total, fused = r
    assert 0 < total - fused < 0.10 * total


# ---------------------------------------------------------------- extremes: policy limits still build

@needs_fc
def test_windows_at_the_policy_limits_build_one_valid_solid(tmp_path):
    r = fc(tmp_path, '''
        E, out = g.EPSILON, {}
        def build(tag, w, s):
            res = sh.build_window(w, s); out[tag] = [res.solid.ShapeType, res.solid.isValid(), len(res.solid.Solids)]
        m = lambda w, s: w.mullion / s.scale
        # cells and visible stile at exactly epsilon (slivers fuse fine; the limits are policy)
        w = MAIN; s = S87; mm = m(w, s)
        build("cell_width_eps", g.WindowInputs(**{**w.__dict__, "width": (w.panes_wide * E + (w.panes_wide - 1) * mm + 4 * mm + s.kerf) * s.scale}), s)
        rows = w.panes_high // 2
        build("cell_height_eps", g.WindowInputs(**{**w.__dict__, "height": (2 * (rows * E + (rows - 1) * mm + 4 * mm) - mm + s.kerf) * s.scale}), s)
        build("visible_stile_eps", g.WindowInputs(**{**w.__dict__, "mullion": (s.thickness + E) / 2 * s.scale}), s)
        build("casing_eps", g.WindowInputs(**{**w.__dict__, "casing_width": (s.thickness + E) * s.scale}), s)
        build("depth_2t", g.WindowInputs(**{**w.__dict__, "casing_depth": 2 * s.thickness * s.scale}), s)
        build("footer_t", g.WindowInputs(**{**w.__dict__, "footer_height": s.thickness * s.scale}), s)
        build("kerf_0", w, g.SettingsValues(87.0, 0.2, 0.0))
        build("extra_footer_0", g.WindowInputs(**{**w.__dict__, "extra_footer": 0.0}), s)
        build("thickness_eps", g.WindowInputs(**{**w.__dict__, "mullion": 25.4, "casing_width": 30.0, "casing_depth": 4 * 25.4, "footer_height": 30.0}), g.SettingsValues(87.0, E, 0.2))
        # scale limits
        build("scale_1", g.WindowInputs(**w.__dict__), g.SettingsValues(1.0, 0.2, 0.2))
        build("scale_1000", g.WindowInputs(width=4 * FT, height=6 * FT, panes_wide=4, panes_high=4, mullion=20.0,
              casing_width=30.0, casing_depth=40.0, footer_height=20.0, extra_footer=0.0), g.SettingsValues(1000.0, 0.02, 0.0))
        dump(out)
    ''')
    assert len(r) == 11
    assert all(v == ["Solid", True, 1] for v in r.values()), r


@needs_fc
def test_pane_count_cap_builds_and_is_not_slow(tmp_path):
    r = fc(tmp_path, '''
        w = g.WindowInputs(**{**MAIN.__dict__, "panes_wide": g.MAX_PANES_WIDE, "panes_high": g.MAX_PANES_HIGH})
        t0 = time.time(); res = sh.build_window(w, S87); dt = time.time() - t0
        t0 = time.time(); sh.build_window(MAIN, S87); dt_main = time.time() - t0
        dump([res.solid.ShapeType, res.solid.isValid(), len(res.solid.Solids), dt, dt_main])
    ''')
    assert r[:3] == ["Solid", True, 1]
    assert r[3] < 10.0                      # freeze guard, not a performance promise (spec: ~0.5-1.1 s)
    print("12x16 build %.2f s, 4x4 build %.3f s" % (r[3], r[4]))


# ---------------------------------------------------------------- failure mapping (monkeypatched steps)

FAILURE_SCENARIO = '''
import mr_generators.sash_window.shapes as shapes_mod
orig = {k: getattr(shapes_mod, k) for k in ("build_parts", "assemble", "finalize")}
out = {}
class Boom(Exception): pass
def run(tag, **patch):
    for k, v in orig.items(): setattr(shapes_mod, k, v)
    for k, v in patch.items(): setattr(shapes_mod, k, v)
    try:
        res = shapes_mod.build_window(MAIN, S87)
        out[tag] = ["no error", res.code]
    except g.WindowBuildError as e:
        out[tag] = ["WindowBuildError", e.code, type(e.__cause__).__name__]
    except BaseException as e:
        out[tag] = ["other", type(e).__name__]
    for k, v in orig.items(): setattr(shapes_mod, k, v)
def raiser(exc):
    def f(*a, **k): raise exc
    return f
class FakeShape:
    def __init__(self, solids, valid=True, exc=None): self.Solids, self._v, self._e = solids, valid, exc
    def isValid(self):
        if self._e: raise self._e
        return self._v
box = Part.makeBox(1, 1, 1)
two = Part.makeCompound([box, Part.makeBox(1, 1, 1, App.Vector(10, 0, 0))])
run("build_value", build_parts=raiser(ValueError("length of box too small")))
run("build_occ", build_parts=raiser(Part.OCCError("x")))
run("build_runtime", build_parts=raiser(RuntimeError("x")))
run("fuse_value", assemble=raiser(ValueError("Null shape")))
run("fuse_occ", assemble=raiser(Part.OCCError("x")))
run("two_solids", assemble=lambda parts: two)
run("zero_solids", assemble=lambda parts: Part.Shape())
run("invalid_solid", assemble=lambda parts: FakeShape([box], valid=False))
run("isvalid_raises", assemble=lambda parts: FakeShape([box], exc=Part.OCCError("null")))
run("type_error", build_parts=raiser(TypeError("expect shape in sequence")))
run("index_error", assemble=raiser(IndexError("list index out of range")))
run("custom_exception", assemble=raiser(Boom("x")))
run("finalize_value", finalize=raiser(ValueError("x")))
def must_not_run(*a, **k): raise AssertionError("Part code ran for an invalid input")
out["invalid_input_first"] = None
for k, v in orig.items(): setattr(shapes_mod, k, v)
shapes_mod.build_parts = must_not_run
try: shapes_mod.build_window(g.WindowInputs(**{**MAIN.__dict__, "panes_wide": 0}), S87)
except g.WindowBuildError as e: out["invalid_input_first"] = ["WindowBuildError", e.code]
except BaseException as e: out["invalid_input_first"] = ["other", type(e).__name__]
shapes_mod.build_parts = orig["build_parts"]
run("healthy")
dump(out)
'''


@needs_fc
def test_failure_mapping(tmp_path):
    r = fc(tmp_path, FAILURE_SCENARIO)
    wbe = "WindowBuildError"
    assert r["build_value"] == [wbe, "BUILD_FAILED", "ValueError"]
    assert r["build_occ"] == [wbe, "BUILD_FAILED", "OCCError"]
    assert r["build_runtime"] == [wbe, "BUILD_FAILED", "RuntimeError"]
    assert r["fuse_value"] == [wbe, "FUSE_FAILED", "ValueError"]
    assert r["fuse_occ"] == [wbe, "FUSE_FAILED", "OCCError"]
    assert r["two_solids"][:2] == [wbe, "NOT_SINGLE_SOLID"]
    assert r["zero_solids"][:2] == [wbe, "NOT_SINGLE_SOLID"]            # a null fuse result is "no solid", not a crash
    assert r["invalid_solid"][:2] == [wbe, "INVALID_SHAPE"]
    assert r["isvalid_raises"][:2] == [wbe, "INVALID_SHAPE"]
    assert r["invalid_input_first"] == [wbe, "INVALID_INPUT"]           # rejected before any Part call
    assert r["healthy"] == ["no error", "OK"]


@needs_fc
def test_bugs_are_not_swallowed_or_relabelled(tmp_path):
    # TypeError / IndexError / anything outside BUILD_EXCEPTIONS must reach the proxy unchanged
    r = fc(tmp_path, FAILURE_SCENARIO)
    assert r["type_error"] == ["other", "TypeError"]
    assert r["index_error"] == ["other", "IndexError"]
    assert r["custom_exception"] == ["other", "Boom"]
    assert r["finalize_value"] == ["other", "ValueError"]                # finalize is not wrapped: a bug there is loud


# ---------------------------------------------------------------- record_failure on real objects

RECORD_SCENARIO = '''
import mr_generators.sash_window.shapes as shapes_mod
d = App.newDocument("R")
def make(status_code, status, codes):
    o = d.addObject("Part::FeaturePython", "W%d" % len(d.Objects))
    if status_code:
        o.addProperty("App::PropertyEnumeration", "StatusCode", "S", ""); o.StatusCode = codes
        o.setPropertyStatus("StatusCode", "ReadOnly")
    if status:
        o.addProperty("App::PropertyString", "Status", "S", ""); o.setPropertyStatus("Status", "ReadOnly")
    o.Shape = Part.makeBox(1, 1, 1)
    return o
err = g.WindowBuildError(g.FUSE_FAILED, "fusing failed: boom")
out = {}
o = make(True, True, list(g.STATUS_CODES))
out["full"] = [shapes_mod.record_failure(o, err), o.Shape.isNull(), o.StatusCode, o.Status]
o = make(True, True, ["OK", "CLAMPED", "INVALID_INPUT"])                   # list persisted by an OLDER version
out["stale"] = [shapes_mod.record_failure(o, err), o.Shape.isNull(), o.StatusCode, o.Status, list(o.getEnumerationsOfProperty("StatusCode"))]
o = make(False, True, [])
out["no_code_prop"] = [shapes_mod.record_failure(o, err), o.Shape.isNull(), o.Status]
o = make(False, False, [])
out["neither"] = [shapes_mod.record_failure(o, err), o.Shape.isNull()]
o = make(True, True, list(g.STATUS_CODES))
shapes_mod.record_failure(o, g.WindowBuildError(g.NO_SETTINGS, "none"))
shapes_mod.record_failure(o, err)
out["overwrite"] = [o.StatusCode, o.Status]
dump(out)
'''


@needs_fc
def test_record_failure_on_real_objects(tmp_path):
    r = fc(tmp_path, RECORD_SCENARIO)
    assert r["full"] == [True, True, "FUSE_FAILED", "fusing failed: boom"]            # shape nulled FIRST
    assert r["stale"][:4] == [True, True, "FUSE_FAILED", "fusing failed: boom"]
    assert r["stale"][4] == ["OK", "CLAMPED", "INVALID_INPUT", "NO_SETTINGS", "AMBIGUOUS_SETTINGS",
                             "BAD_SETTINGS_LINK", "BUILD_FAILED", "FUSE_FAILED", "NOT_SINGLE_SOLID", "INVALID_SHAPE"]
    assert r["no_code_prop"] == [False, True, "FUSE_FAILED: fusing failed: boom"]     # code can't be typed; say so in text
    assert r["neither"] == [False, True]                                              # still nulls, never raises
    assert r["overwrite"] == ["FUSE_FAILED", "fusing failed: boom"]


# ---------------------------------------------------------------- gaps found while reviewing my own tests

@needs_fc
def test_fuse_is_refined_and_contains_every_part(tmp_path):
    r = fc(tmp_path, '''
        L = g.build_layout(MAIN, S87)
        p = sh.build_parts(L)
        solid = sh.build_window(MAIN, S87).solid
        pieces = [p["sill"], *p["bridges"], p["upper"], p["lower"]]
        unrefined = p["casing"].fuse(pieces)
        contained = {"casing": p["casing"], "sill": p["sill"], "bridge0": p["bridges"][0], "bridge1": p["bridges"][1],
                     "upper": p["upper"], "lower": p["lower"]}
        dump({"faces_refined": len(solid.Faces), "faces_unrefined": len(unrefined.Faces),
              "vol_refined": solid.Volume, "vol_unrefined": unrefined.Volume,
              "missing": {k: v.Volume - solid.common(v).Volume for k, v in contained.items()}})
    ''')
    assert r["faces_refined"] < r["faces_unrefined"]                     # removeSplitter ran (D2)
    assert r["vol_refined"] == pytest.approx(r["vol_unrefined"], rel=1e-9)
    assert all(abs(v) < 1e-9 for v in r["missing"].values()), r["missing"]   # nothing dropped from the fuse


@needs_fc
def test_record_failure_nulls_the_shape_before_anything_that_can_raise(tmp_path):
    r = fc(tmp_path, '''
        class Obj:
            PropertiesList = ["StatusCode", "Status"]
            Shape = Part.makeBox(1, 1, 1)
            def __setattr__(self, k, v):
                if k == "StatusCode": raise RuntimeError("enum exploded")
                object.__setattr__(self, k, v)
        o = Obj()
        try: sh.record_failure(o, g.WindowBuildError(g.FUSE_FAILED, "x")); raised = None
        except RuntimeError as e: raised = str(e)
        dump([raised, o.Shape.isNull()])
    ''')
    assert r == ["enum exploded", True]        # the error is not swallowed AND the stale shape is already gone


@needs_fc
def test_casing_is_already_refined(tmp_path):
    # refining a second time must change nothing: no coplanar split faces left from the box union
    r = fc(tmp_path, '''
        c = sh.build_parts(g.build_layout(MAIN, S87))["casing"]
        dump([len(c.Faces), len(c.removeSplitter().Faces)])
    ''')
    assert r[0] == r[1]


@needs_fc
def test_only_solid_demands_exactly_one(tmp_path):
    # unreachable through validated inputs, so tested directly (a sash that a cutter splits must not slip through)
    r = fc(tmp_path, '''
        class F:
            def __init__(self, n): self.Solids = [object() for _ in range(n)]
        out = {}
        for n in (0, 1, 2):
            try: sh._only_solid(F(n), "upper sash"); out[n] = "ok"
            except g.WindowBuildError as e: out[n] = [e.code, "upper sash" in e.text]
        dump(out)
    ''')
    assert r == {"0": ["BUILD_FAILED", True], "1": "ok", "2": ["BUILD_FAILED", True]}
