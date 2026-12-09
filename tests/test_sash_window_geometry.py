"""Pure geometry of the sash window (no FreeCAD). Spec sections 2, 4a, 5, 6, 7 and 10 (threshold tests)."""
import dataclasses
import itertools
import math
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mr_generators.sash_window import geometry as g

IN = 25.4
S87 = g.SettingsValues(scale=87.0, thickness=0.2, kerf=0.2)
# The six legacy presets share one frame cross-section: CasingWidth 3 in, CasingDepth 4 in, FooterHeight 3 in,
# ExtraFooter 0.1 in. 4 ft evaluates to 1219.1999999999998 in the legacy sheet; mimic that.
FT = 12 * IN


def win(w_ft, h_ft, cols, rows_total, **kw):
    base = {"width": w_ft * FT, "height": h_ft * FT, "panes_wide": cols, "panes_high": rows_total, "mullion": IN,
            "casing_width": 3 * IN, "casing_depth": 4 * IN, "footer_height": 3 * IN, "extra_footer": 0.1 * IN}
    base.update(kw)
    return g.WindowInputs(**base)


MAIN = win(4, 6, 4, 4)
PRESETS = {
    "main": (win(4, 6, 4, 4), (13.8138, 20.8207, 10.5563, 2.9425, 4.5483, 2, 10.2644)),
    "upper": (win(3, 4, 3, 4), (10.3103, 13.8138, 7.0529, 2.8529, 2.7966, 2, 6.7609)),
    "bathroom": (win(2, 4, 2, 2), (6.8069, 13.8138, 7.0529, 2.6736, 5.8851, 1, 6.7609)),
    "cabin-main": (win(3, 6, 1, 2), (10.3103, 20.8207, 10.5563, 9.1425, 9.3885, 1, 10.2644)),
    "bay-side": (win(2, 6, 1, 2), (6.8069, 20.8207, 10.5563, 5.6391, 9.3885, 1, 10.2644)),
}


def rep(obj, **kw):
    return dataclasses.replace(obj, **kw)


def fails(w=MAIN, s=S87):
    """The WindowBuildError build_layout raises (asserting there is one)."""
    with pytest.raises(g.WindowBuildError) as ei:
        g.build_layout(w, s)
    return ei.value


def ok(w=MAIN, s=S87):
    return g.build_layout(w, s)


# ------------------------------------------------------------------ status vocabulary

def test_status_codes_are_pinned_because_the_enum_list_is_persisted():
    assert g.STATUS_CODES == ("OK", "CLAMPED", "INVALID_INPUT", "NO_SETTINGS", "AMBIGUOUS_SETTINGS",
                              "BAD_SETTINGS_LINK", "BUILD_FAILED", "FUSE_FAILED", "NOT_SINGLE_SOLID",
                              "INVALID_SHAPE")
    assert len(set(g.STATUS_CODES)) == len(g.STATUS_CODES)
    assert g.GEOMETRY_CODES == ("OK", "CLAMPED")
    assert set(g.FAILURE_CODES) == set(g.STATUS_CODES) - {"OK", "CLAMPED"}


@pytest.mark.parametrize("bad", ["OK", "CLAMPED", "NOPE", "", None])
def test_window_build_error_rejects_non_failure_codes(bad):
    with pytest.raises(ValueError):
        g.WindowBuildError(bad, "x")


def test_window_build_error_carries_code_text_field():
    e = g.WindowBuildError(g.FUSE_FAILED, "boom", "Width")
    assert (e.code, e.text, e.field, str(e)) == ("FUSE_FAILED", "boom", "Width", "boom")


# ------------------------------------------------------------------ settings resolution (4a)

def cand(kind=g.SETTINGS_KIND, scale=87.0):
    return g.SettingsCandidate(kind, g.SettingsValues(scale, 0.2, 0.2))


def code_of(candidates, link=None):
    with pytest.raises(g.WindowBuildError) as ei:
        g.resolve_settings(candidates, link)
    return ei.value.code


def test_resolve_single_unbound_and_bound():
    c = cand()
    assert g.resolve_settings([c]) is c.values
    assert g.resolve_settings([c], link=c) is c.values


def test_resolve_none_is_no_settings():
    assert code_of([]) == g.NO_SETTINGS


def test_resolve_two_is_ambiguous_even_when_one_is_bound():
    a, b = cand(), cand()
    assert code_of([a, b]) == g.AMBIGUOUS_SETTINGS
    assert code_of([a, b], link=a) == g.AMBIGUOUS_SETTINGS
    assert code_of([cand(), cand()]) == g.AMBIGUOUS_SETTINGS      # identical values are still two objects


@pytest.mark.parametrize("kind", [None, "", "sash_window.Window", "sash_window.ModelSettings "])
def test_resolve_link_to_a_non_settings_object_is_bad_link(kind):
    assert code_of([cand()], link=cand(kind=kind)) == g.BAD_SETTINGS_LINK


def test_resolve_stale_link_not_among_candidates_is_bad_link():
    assert code_of([cand()], link=cand()) == g.BAD_SETTINGS_LINK


def test_resolve_bad_link_beats_the_count_rules():
    assert code_of([], link=cand(kind=None)) == g.BAD_SETTINGS_LINK
    assert code_of([cand(), cand()], link=cand(kind=None)) == g.BAD_SETTINGS_LINK


def test_resolve_candidates_without_the_kind_do_not_count():
    assert code_of([cand(kind=None), cand(kind="other")]) == g.NO_SETTINGS
    only = cand()
    assert g.resolve_settings([cand(kind=None), only]) is only.values


# ------------------------------------------------------------------ worked vectors (scale 87, kerf 0.2)

@pytest.mark.parametrize("name", PRESETS)
def test_worked_vectors(name):
    w, (op_w, op_h, sash_h, cw, ch, rows, travel) = PRESETS[name]
    L = ok(w)
    assert L.op_width == pytest.approx(op_w, abs=6e-5)
    assert L.op_height == pytest.approx(op_h, abs=6e-5)
    assert L.sash_height == pytest.approx(sash_h, abs=6e-5)
    assert L.pane_width == pytest.approx(cw, abs=6e-5)
    assert L.pane_height == pytest.approx(ch, abs=6e-5)
    assert L.rows_per_sash == rows
    assert L.travel == pytest.approx(travel, abs=6e-5)
    assert (L.code, L.upper_open, L.lower_open) == (g.OK, 0, 0)


def test_main_scalars_match_the_spec():
    L = ok()
    assert L.m == pytest.approx(25.4 / 87)
    assert L.stile == pytest.approx(0.583908, abs=1e-6) and L.overlap == pytest.approx(0.291954, abs=1e-6)
    assert L.casing_depth == pytest.approx(1.168, abs=1e-3)
    assert L.punchout_width == pytest.approx(1219.2 / 87) and L.punchout_height == pytest.approx(1828.8 / 87)
    assert set(L.derived()) == {"OpWidth", "OpHeight", "PaneWidth", "PaneHeight", "PunchoutWidth", "PunchoutHeight"}


def test_derived_values_come_only_from_a_successful_layout():
    assert fails(rep(MAIN, panes_wide=0)).code == g.INVALID_INPUT   # rejected before any division: no ZeroDivisionError


# ------------------------------------------------------------------ frame oracle (pure box construction)

def vol(box):
    return (box.x1 - box.x0) * (box.y1 - box.y0) * (box.z1 - box.z0)


def inter(a, b):
    r = g.Box(max(a.x0, b.x0), min(a.x1, b.x1), max(a.y0, b.y0), min(a.y1, b.y1), max(a.z0, b.z0), min(a.z1, b.z1))
    return r if r.x0 < r.x1 and r.y0 < r.y1 and r.z0 < r.z1 else None


def union_volume(boxes):
    """Inclusion-exclusion; exact for axis-aligned boxes (small sets only)."""
    total = 0.0
    for k in range(1, len(boxes) + 1):
        for combo in itertools.combinations(boxes, k):
            cur = combo[0]
            for b in combo[1:]:
                cur = inter(cur, b)
                if cur is None:
                    break
            if cur is not None:
                total += (-1) ** (k + 1) * vol(cur)
    return total


def inside(boxes, p):
    x, y, z = p
    return any(b.x0 <= x <= b.x1 and b.y0 <= y <= b.y1 and b.z0 <= z <= b.z1 for b in boxes)


def casing(L):
    fb = g.frame_boxes(L)
    return [fb[n] for n in g.CASING_BOX_NAMES]


def test_casing_and_sill_volumes_match_the_legacy_measurements():
    L = ok()
    assert union_volume(casing(L)) == pytest.approx(20.538, abs=2e-3)
    assert vol(g.frame_boxes(L)["sill"]) == pytest.approx(2.667, abs=1e-3)


def test_frame_extents_match_the_legacy_measurements():
    L, fb = ok(), g.frame_boxes(ok())
    cs = casing(L)
    assert max(b.x1 for b in cs) == pytest.approx(7.583, abs=1e-3) and min(b.x0 for b in cs) == pytest.approx(-7.583, abs=1e-3)
    assert max(b.z1 for b in cs) == pytest.approx(11.086, abs=1e-3)
    assert min(b.z0 for b in cs) == pytest.approx(-L.op_height / 2)       # 3-sided U: no bottom piece
    s = fb["sill"]
    assert (s.x1, s.z0, s.z1) == (pytest.approx(7.612, abs=1e-3), pytest.approx(-11.286, abs=1e-3), pytest.approx(-10.410, abs=1e-3))
    assert (s.y0, s.y1) == (0, 0.2)


def test_frame_probes_flange_is_on_the_y0_face():
    cs = casing(ok())
    assert inside(cs, (7.4, 0.1, 0)) and not inside(cs, (7.4, 1.1, 0))          # flange: front only
    assert inside(cs, (0, 0.1, 10.6)) and not inside(cs, (0, 1.1, 10.6))
    assert inside(cs, (6.8, 0.6, 0))                                              # lip: full depth


def test_bridges_overlap_casing_and_sill_a_little_each():
    L, fb = ok(), g.frame_boxes(ok())
    for side in ("pos", "neg"):
        br = fb["bridge_" + side]
        assert vol(br) == pytest.approx(L.t * L.t * 2 * L.t)
        assert inter(br, fb["sill"]) is not None
        assert any(inter(br, fb[n]) is not None for n in g.CASING_BOX_NAMES)


def test_sill_is_flush_with_the_casing_bottom_edge():
    L, fb = ok(), g.frame_boxes(ok())
    assert fb["sill"].z1 == pytest.approx(-L.op_height / 2)


# ------------------------------------------------------------------ sash lattice (the legacy defect must NOT come back)

def lattice_checks(L):
    up, lo = g.sash_specs(L)
    a = L.op_width / 2
    for sash in (up, lo):
        p = sash.plate
        assert len(sash.cutters) == L.n_cols * L.rows_per_sash
        assert {round(c.x1 - c.x0, 9) for c in sash.cutters} == {round(L.pane_width, 9)}
        assert {round(c.z1 - c.z0, 9) for c in sash.cutters} == {round(L.pane_height, 9)}
        xs = sorted({(c.x0, c.x1) for c in sash.cutters})
        assert xs[0][0] - p.x0 == pytest.approx(L.stile)            # left stile
        assert p.x1 - xs[-1][1] == pytest.approx(L.stile)           # RIGHT stile (absent in the legacy model)
        zs = sorted({(c.z0, c.z1) for c in sash.cutters})
        # a sash always has a top and a bottom (or meeting) rail of one stile thickness
        assert zs[0][0] - p.z0 == pytest.approx(L.stile) and p.z1 - zs[-1][1] == pytest.approx(L.stile)
        for (_x0, x1), (nx0, _nx1) in itertools.pairwise(xs):
            assert nx0 - x1 == pytest.approx(L.m)                   # muntins
        for (_z0, z1), (nz0, _nz1) in itertools.pairwise(zs):
            assert nz0 - z1 == pytest.approx(L.m)
        for c in sash.cutters:                                     # no cell touches the plate edge in X/Z
            assert p.x0 < c.x0 and c.x1 < p.x1 and p.z0 < c.z0 and c.z1 < p.z1
            assert c.y0 == pytest.approx(p.y0 - L.t / 4) and c.y1 == pytest.approx(p.y1 + L.t / 4)
    assert (up.plate.x0, up.plate.x1) == (-a, a)
    return up, lo


@pytest.mark.parametrize("name", PRESETS)
def test_lattice_invariants_on_every_preset(name):
    lattice_checks(ok(PRESETS[name][0]))


def test_sash_planes_and_z_extents():
    L = ok()
    up, lo = lattice_checks(L)
    D, t, h2, o = L.casing_depth, L.t, L.op_height / 2, L.overlap
    assert (up.plate.y0, up.plate.y1) == pytest.approx((D - 2 * t, D - t))
    assert (lo.plate.y0, lo.plate.y1) == pytest.approx((D - t, D))
    assert (up.plate.z0, up.plate.z1) == pytest.approx((-o / 2, h2))
    assert (lo.plate.z0, lo.plate.z1) == pytest.approx((-h2, o / 2))
    assert up.plate.y1 == lo.plate.y0                                # they touch face to face, never overlap


def test_sashes_are_z_mirror_images():
    up, lo = g.sash_specs(ok())
    mirrored = {(c.x0, c.x1, -c.z1, -c.z0) for c in up.cutters}
    assert mirrored == {(c.x0, c.x1, c.z0, c.z1) for c in lo.cutters}


def test_tiling_identity_holds_for_random_valid_windows():
    rng = random.Random(1209)
    n_ok = n_bad = 0
    for _ in range(400):
        w = g.WindowInputs(
            width=rng.uniform(100, 4000), height=rng.uniform(100, 4000),
            panes_wide=rng.randint(0, 14), panes_high=rng.randint(0, 18), mullion=rng.uniform(2, 60),
            casing_width=rng.uniform(5, 200), casing_depth=rng.uniform(5, 200),
            footer_height=rng.uniform(1, 200), extra_footer=rng.uniform(0, 20))
        s = g.SettingsValues(scale=rng.uniform(1, 300), thickness=rng.uniform(0.01, 0.6), kerf=rng.uniform(0, 0.5))
        try:
            L = g.build_layout(w, s)
        except g.WindowBuildError as e:
            assert e.code == g.INVALID_INPUT
            n_bad += 1
            continue
        n_ok += 1
        assert 2 * L.stile + L.n_cols * L.pane_width + (L.n_cols - 1) * L.m == pytest.approx(L.op_width)
        assert 2 * L.stile + L.rows_per_sash * L.pane_height + (L.rows_per_sash - 1) * L.m == pytest.approx(L.sash_height)
        lattice_checks(L)
    assert n_ok > 20 and n_bad > 20          # the sweep must exercise both outcomes


# ------------------------------------------------------------------ kinematics (6)

def test_percent_zero_is_closed_and_100_hits_the_definition():
    L0 = ok(rep(MAIN, upper_open=0, lower_open=0))
    up, lo = g.sash_specs(L0)
    assert up.dz == 0 and lo.dz == 0
    L = ok(rep(MAIN, upper_open=100, lower_open=100))
    up, lo = g.sash_specs(L)
    h2, o = L.op_height / 2, L.overlap
    assert L.travel == pytest.approx(h2 - o / 2)
    # lower at 100%: bottom edge reaches the bottom of the CLOSED upper sash; top at the head
    assert lo.plate.z0 + lo.dz == pytest.approx(up.plate.z0)
    assert lo.plate.z1 + lo.dz == pytest.approx(h2)
    # upper at 100%: top edge comes down to the top of the CLOSED lower sash; bottom at the sill
    assert up.plate.z1 + up.dz == pytest.approx(lo.plate.z1)
    assert up.plate.z0 + up.dz == pytest.approx(-h2)


@pytest.mark.parametrize("p", [1, 50, 99])
def test_partial_percent_is_linear(p):
    L = ok(rep(MAIN, upper_open=p, lower_open=p))
    up, lo = g.sash_specs(L)
    assert lo.dz == pytest.approx(p / 100 * L.travel) and up.dz == pytest.approx(-p / 100 * L.travel)


@pytest.mark.parametrize("given,expected,clamped", [
    (0, 0, False), (1, 1, False), (99, 99, False), (100, 100, False),
    (101, 100, True), (-1, 0, True), (150, 100, True), (-3, 0, True), (10**9, 100, True)])
def test_percent_clamping_boundaries(given, expected, clamped):
    L = ok(rep(MAIN, upper_open=given, lower_open=50))
    assert L.upper_open == expected and L.lower_open == 50
    assert L.code == (g.CLAMPED if clamped else g.OK)


def test_each_sash_clamps_independently_and_either_one_flags():
    L = ok(rep(MAIN, upper_open=50, lower_open=101))
    assert (L.upper_open, L.lower_open, L.code) == (50, 100, g.CLAMPED)


@pytest.mark.parametrize("bad", [50.5, float("nan"), float("inf"), "50", None])
def test_non_whole_percent_is_invalid_input_not_a_silent_round(bad):
    e = fails(rep(MAIN, upper_open=bad))
    assert (e.code, e.field) == (g.INVALID_INPUT, "UpperSashOpen")


def test_whole_float_percent_is_accepted():
    assert ok(rep(MAIN, lower_open=50.0)).lower_open == 50


# ------------------------------------------------------------------ validation: finite (step 2)

WINDOW_NUMERIC = [("width", "Width"), ("height", "Height"), ("panes_wide", "PanesWide"), ("panes_high", "PanesHigh"),
                  ("mullion", "Mullion"), ("casing_width", "CasingWidth"), ("casing_depth", "CasingDepth"),
                  ("footer_height", "FooterHeight"), ("extra_footer", "ExtraFooter")]
SETTINGS_NUMERIC = [("scale", "Scale"), ("thickness", "MaterialThickness"), ("kerf", "Kerf")]


@pytest.mark.parametrize("attr,name", WINDOW_NUMERIC)
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_window_input_is_rejected_by_name(attr, name, bad):
    e = fails(rep(MAIN, **{attr: bad}))
    assert (e.code, e.field) == (g.INVALID_INPUT, name)


@pytest.mark.parametrize("attr,name", SETTINGS_NUMERIC)
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_settings_input_is_rejected_by_name(attr, name, bad):
    e = fails(MAIN, rep(S87, **{attr: bad}))
    assert (e.code, e.field) == (g.INVALID_INPUT, name)


def test_finite_check_precedes_every_relational_rule():
    # PanesWide = 0 would also fail rule 3; NaN Width must win because step 2 comes first
    assert fails(rep(MAIN, width=float("nan"), panes_wide=0)).field == "Width"
    assert fails(MAIN, rep(S87, scale=float("nan"), thickness=0.0)).field == "Scale"


# ------------------------------------------------------------------ validation: positivity (step 3)

@pytest.mark.parametrize("attr,name", [("width", "Width"), ("height", "Height"), ("footer_height", "FooterHeight")])
@pytest.mark.parametrize("v", [0.0, -1.0, -1e-9])
def test_positive_length_rules_zero_and_negative(attr, name, v):
    assert fails(rep(MAIN, **{attr: v})).field == name


def test_positive_length_just_above_zero_passes_this_step_but_fails_a_later_one():
    e = fails(rep(MAIN, footer_height=1e-9))
    assert e.field == "FooterHeight"                      # step 5 (needs >= t) catches it; still FooterHeight
    assert ok(rep(MAIN, footer_height=S87.thickness * 87)).footer_height == pytest.approx(0.2)


def test_scale_zero_and_negative_fail_before_the_range_rule():
    for sc in (0.0, -87.0):
        assert fails(MAIN, rep(S87, scale=sc)).field == "Scale"


@pytest.mark.parametrize("t,passes", [(0.01, True), (0.01 - 5e-10, True), (0.01 - 2e-9, False), (0.0099, False), (0.0, False), (-0.2, False)])
def test_material_thickness_epsilon_boundary_including_delta(t, passes):
    if passes:
        ok(MAIN, rep(S87, thickness=t))
    else:
        assert fails(MAIN, rep(S87, thickness=t)).field == "MaterialThickness"


@pytest.mark.parametrize("kerf,passes", [(0.0, True), (1e-12, True), (-1e-12, False), (-0.2, False)])
def test_kerf_zero_is_valid_negative_is_not(kerf, passes):
    if passes:
        ok(MAIN, rep(S87, kerf=kerf))
    else:
        assert fails(MAIN, rep(S87, kerf=kerf)).field == "Kerf"


@pytest.mark.parametrize("ef,passes", [(0.0, True), (1e-9, True), (-1e-9, False), (-25.4, False)])
def test_extra_footer_zero_is_valid_negative_rejected_by_policy(ef, passes):
    if passes:
        ok(rep(MAIN, extra_footer=ef))
    else:
        assert fails(rep(MAIN, extra_footer=ef)).field == "ExtraFooter"


@pytest.mark.parametrize("cols,passes", [(-1, False), (0, False), (1, True), (2, True)])
def test_panes_wide_lower_bound(cols, passes):
    if passes:
        ok(rep(MAIN, panes_wide=cols))
    else:
        assert fails(rep(MAIN, panes_wide=cols)).field == "PanesWide"


@pytest.mark.parametrize("rows,passes", [(-2, False), (0, False), (1, False), (2, True), (3, False), (4, True)])
def test_panes_high_is_even_and_at_least_two(rows, passes):
    if passes:
        assert ok(rep(MAIN, panes_high=rows)).rows_per_sash == rows // 2
    else:
        assert fails(rep(MAIN, panes_high=rows)).field == "PanesHigh"


# ------------------------------------------------------------------ validation: upper bounds (step 4)

@pytest.mark.parametrize("sc,passes", [(0.5, False), (0.999999, False), (1.0, True), (1000.0, True), (1000.000001, False)])
def test_scale_range_is_inclusive(sc, passes):
    # use a window big enough to stay valid at scale 1 and small enough at 1000
    w = win(4, 6, 2, 2, mullion=IN)
    s = rep(S87, scale=sc)
    if passes:
        # scale 1 makes lengths huge: only the range rule is under test, so allow the later length cap to speak
        try:
            g.build_layout(w, s)
        except g.WindowBuildError as e:
            assert e.field != "Scale"
    else:
        assert fails(w, s).field == "Scale"


@pytest.mark.parametrize("attr,name", [("width", "Width"), ("height", "Height"), ("footer_height", "FooterHeight"),
                                       ("extra_footer", "ExtraFooter"), ("casing_width", "CasingWidth"),
                                       ("casing_depth", "CasingDepth")])
def test_scaled_length_cap_boundary(attr, name):
    limit = g.MAX_SCALED_LENGTH * 87.0
    assert limit == 870000.0
    e_at = None
    try:
        g.build_layout(rep(MAIN, **{attr: limit}), S87)
    except g.WindowBuildError as e:
        e_at = e
    assert e_at is None or "limit" not in e_at.text            # exactly at the cap is NOT a cap failure
    e = fails(rep(MAIN, **{attr: limit * (1 + 1e-9)}))
    assert (e.field, "limit" in e.text) == (name, True)


# ------------------------------------------------------------------ validation: relational and epsilon rules (step 5)

def width_for_cell(c, w=MAIN, s=S87):
    m = w.mullion / s.scale
    return (w.panes_wide * c + (w.panes_wide - 1) * m + 4 * m + s.kerf) * s.scale


def height_for_cell(c, w=MAIN, s=S87):
    m, rows = w.mullion / s.scale, w.panes_high // 2
    op_h = 2 * (rows * c + (rows - 1) * m + 4 * m) - m
    return (op_h + s.kerf) * s.scale


EPS = g.EPSILON


def test_helper_solves_the_boundaries_exactly():
    assert ok(rep(MAIN, width=width_for_cell(0.5))).pane_width == pytest.approx(0.5)
    assert ok(rep(MAIN, height=height_for_cell(0.5))).pane_height == pytest.approx(0.5)


@pytest.mark.parametrize("c,passes", [(EPS + 1e-6, True), (EPS, True), (EPS - 5e-10, True), (EPS - 2e-9, False), (EPS - 1e-6, False), (0.0, False)])
def test_pane_width_epsilon_boundary(c, passes):
    w = rep(MAIN, width=width_for_cell(c))
    if passes:
        ok(w)
    else:
        assert fails(w).field == "PaneWidth"


@pytest.mark.parametrize("c,passes", [(EPS + 1e-6, True), (EPS, True), (EPS - 5e-10, True), (EPS - 2e-9, False), (EPS - 1e-6, False), (0.0, False)])
def test_pane_height_epsilon_boundary(c, passes):
    w = rep(MAIN, height=height_for_cell(c))
    if passes:
        ok(w)
    else:
        assert fails(w).field == "PaneHeight"


@pytest.mark.parametrize("d,passes", [(EPS + 1e-6, True), (EPS, True), (EPS - 1e-6, False), (0.0, False), (-0.05, False)])
def test_visible_stile_and_rail_epsilon_boundary(d, passes):
    # visible stile = 2m - t = d  ->  m = (t + d) / 2
    w = rep(MAIN, mullion=(S87.thickness + d) / 2 * S87.scale)
    if passes:
        ok(w)
    else:
        assert fails(w).field == "Mullion"


@pytest.mark.parametrize("d,passes", [(EPS + 1e-6, True), (EPS, True), (EPS - 1e-6, False), (0.0, False), (-0.1, False)])
def test_casing_beyond_opening_epsilon_boundary(d, passes):
    # CasingWidth/scale - t = d
    w = rep(MAIN, casing_width=(S87.thickness + d) * S87.scale)
    if passes:
        ok(w)
    else:
        assert fails(w).field == "CasingWidth"


@pytest.mark.parametrize("mult,passes", [(1.0, True), (1.0 + 1e-6, True), (1.0 - 1e-6, False), (1.0 - 1e-12, True), (1.0 - 1e-3, False)])
def test_casing_depth_must_hold_two_sash_planes(mult, passes):
    w = rep(MAIN, casing_depth=2 * S87.thickness * S87.scale * mult)
    if passes:
        ok(w)
    else:
        assert fails(w).field == "CasingDepth"


@pytest.mark.parametrize("mult,passes", [(1.0, True), (1.0 + 1e-6, True), (1.0 - 1e-6, False), (1.0 - 1e-12, True)])
def test_footer_must_cover_the_bridges(mult, passes):
    w = rep(MAIN, footer_height=S87.thickness * S87.scale * mult)
    if passes:
        ok(w)
    else:
        assert fails(w).field == "FooterHeight"


def test_kerf_must_be_smaller_than_the_smaller_dimension_strict():
    smaller = min(MAIN.width, MAIN.height) / 87.0
    assert fails(MAIN, rep(S87, kerf=smaller)).field == "Kerf"              # at: rejected (strict <)
    assert fails(MAIN, rep(S87, kerf=smaller + 1)).field == "Kerf"          # above
    below = fails(MAIN, rep(S87, kerf=smaller * (1 - 1e-6)))               # below the kerf rule: another rule speaks
    assert below.field != "Kerf"


def test_exact_boundary_values_survive_float_noise_both_ways():
    # (0.2*48)/48 == 0.2 is False in floats; the delta must make this pass at the boundary
    s = g.SettingsValues(scale=48.0, thickness=0.2, kerf=0.2)
    w = win(4, 6, 2, 2, casing_depth=2 * 0.2 * 48.0, footer_height=0.2 * 48.0)
    ok(w, s)
    assert fails(rep(w, casing_depth=2 * 0.2 * 48.0 * (1 - 1e-6)), s).field == "CasingDepth"


# ------------------------------------------------------------------ pane-count cap (step 6) and rule order

@pytest.mark.parametrize("cols,passes", [(12, True), (13, False)])
def test_panes_wide_cap(cols, passes):
    if passes:
        ok(rep(MAIN, panes_wide=cols))
    else:
        assert fails(rep(MAIN, panes_wide=cols)).field == "PanesWide"


@pytest.mark.parametrize("rows,passes", [(16, True), (18, False)])
def test_panes_high_cap(rows, passes):
    if passes:
        ok(rep(MAIN, panes_high=rows))
    else:
        assert fails(rep(MAIN, panes_high=rows)).field == "PanesHigh"


def test_odd_beyond_cap_reports_the_evenness_rule_first():
    e = fails(rep(MAIN, panes_high=17))
    assert (e.field, "even" in e.text) == ("PanesHigh", True)


def test_validation_order_is_pinned():
    # positivity (step 3) before relational/epsilon (step 5): PanesWide 0 beats a negative-cell width
    assert fails(rep(MAIN, panes_wide=0, width=1.0)).field == "PanesWide"
    # relational epsilon (step 5) before the pane cap (step 6): a tiny window with 18 rows reports the cell, not the cap
    tiny = rep(MAIN, height=60.0, panes_high=18)
    assert fails(tiny).field == "PaneHeight"
    # upper bound (step 4) before relational (step 5)
    assert fails(rep(MAIN, width=900000.0, panes_wide=0 + 4)).field == "Width"
    assert (fails(rep(MAIN, width=900000.0, extra_footer=-1.0)).field) == "ExtraFooter"   # step 3 still beats step 4


def test_unusual_parameter_set_not_from_the_spec_example():
    s = g.SettingsValues(scale=48.0, thickness=0.3, kerf=0.1)
    w = g.WindowInputs(width=900, height=1500, panes_wide=3, panes_high=6, mullion=20, casing_width=60,
                       casing_depth=90, footer_height=50, extra_footer=0)
    L = ok(w, s)
    lattice_checks(L)
    assert L.op_width == pytest.approx(900 / 48 - 0.1) and L.rows_per_sash == 3
    assert math.isfinite(L.travel) and L.travel > 0


def test_layout_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        ok().m = 1.0
