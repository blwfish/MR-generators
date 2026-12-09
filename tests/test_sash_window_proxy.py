"""FeaturePython proxy (proxy.py): creation, recompute, preset-fill guard, failure mapping, migration, restore.
Every scenario runs in a FRESH FreeCADCmd process against an installed copy of the workbench (tests/fc_harness.py)."""
import textwrap

import pytest

from tests.fc_harness import fc, install, needs_fc

WINDOW_PROPS = ["Preset", "Width", "Height", "PanesWide", "PanesHigh", "WindowType", "Mullion", "CasingWidth",
                "CasingDepth", "FooterHeight", "ExtraFooter", "UpperSashOpen", "LowerSashOpen", "Settings",
                "OpWidth", "OpHeight", "PaneWidth", "PaneHeight", "PunchoutWidth", "PunchoutHeight",
                "StatusCode", "Status", "GeneratorVersion", "GeneratorKind", "GeneratorNote"]
READ_ONLY = {"OpWidth", "OpHeight", "PaneWidth", "PaneHeight", "PunchoutWidth", "PunchoutHeight", "StatusCode",
             "Status", "GeneratorVersion", "GeneratorKind", "GeneratorNote"}


@pytest.fixture
def ud(tmp_path):
    return install(tmp_path)


# ---------------------------------------------------------------- creation and recompute

@needs_fc
def test_creation_declares_every_property_with_the_right_flags(ud):
    r, _ = fc(ud, f'''
        d = App.newDocument("D"); mk_settings(d); w = mk_window(d)
        names = {WINDOW_PROPS!r}
        dump({{"missing": [n for n in names if n not in w.PropertiesList],
               "ro": sorted(n for n in names if "ReadOnly" in w.getPropertyStatus(n)),
               "types": {{n: w.getTypeIdOfProperty(n) for n in names}},
               "kind": w.GeneratorKind, "note_has_install": "install the workbench" in w.GeneratorNote}})
    ''')
    assert r["missing"] == []
    assert set(r["ro"]) == READ_ONLY
    assert r["types"]["Width"] == "App::PropertyLength" and r["types"]["UpperSashOpen"] == "App::PropertyPercent"
    assert r["types"]["PanesHigh"] == "App::PropertyInteger" and r["types"]["Settings"] == "App::PropertyLink"
    assert r["kind"] == "sash_window.Window" and r["note_has_install"]


@needs_fc
def test_table_defaults_equal_the_first_preset(ud):
    # parity: the literal defaults used when a property is re-declared on restore must match the first preset
    r, _ = fc(ud, '''
        from mr_generators.sash_window import presets
        table = {row[0]: row[4] for row in px()._W}
        first = presets.get_preset(presets.PRESET_NAMES[0])
        dump({prop: [table[prop], first[key]] for key, prop in presets.KEY_TO_PROPERTY.items()})
    ''')
    assert all(a == b for a, b in r.values()), r


@needs_fc
def test_recompute_builds_one_solid_and_writes_results(ud):
    r, _ = fc(ud, '''
        d = App.newDocument("D"); s = mk_settings(d); w = mk_window(d); d.recompute()
        dump({"state": list(w.State), "code": w.StatusCode, "status": w.Status, "ver": w.GeneratorVersion,
              "shape": [w.Shape.ShapeType, w.Shape.isValid(), len(w.Shape.Solids)],
              "opw": w.OpWidth.Value, "oph": w.OpHeight.Value, "paw": w.PaneWidth.Value, "pah": w.PaneHeight.Value,
              "puw": w.PunchoutWidth.Value, "settings": w.Settings.Name, "preset": w.Preset})
    ''')
    assert r["state"] == ["Up-to-date"] and (r["code"], r["status"], r["ver"]) == ("OK", "ok", "1.0.0")
    assert r["shape"] == ["Solid", True, 1] and r["preset"] == "Gville-Station-main"
    assert r["opw"] == pytest.approx(13.8138, abs=6e-5) and r["oph"] == pytest.approx(20.8207, abs=6e-5)
    assert r["paw"] == pytest.approx(2.9425, abs=6e-5) and r["pah"] == pytest.approx(4.5483, abs=6e-5)
    assert r["puw"] == pytest.approx(1219.2 / 87)
    assert r["settings"] == "ModelSettings"            # an unbound window binds to the single settings object


@needs_fc
def test_changing_settings_recomputes_every_window(ud):
    r, _ = fc(ud, '''
        d = App.newDocument("D"); s = mk_settings(d); a = mk_window(d, "A"); b = mk_window(d, "B"); d.recompute()
        before = [a.OpWidth.Value, b.OpWidth.Value]
        s.Scale = 60; d.recompute()
        dump([before, [a.OpWidth.Value, b.OpWidth.Value], a.StatusCode, b.StatusCode])
    ''')
    assert r[1][0] == pytest.approx(1219.2 / 60 - 0.2) and r[1][1] == pytest.approx(1219.2 / 60 - 0.2)
    assert r[1] != r[0] and r[2:] == ["OK", "OK"]


@needs_fc
def test_sash_percentages_move_geometry_and_clamping_is_flagged(ud):
    r, _ = fc(ud, '''
        d = App.newDocument("D"); mk_settings(d); w = mk_window(d); d.recompute()
        v0 = w.Shape.BoundBox.ZMax
        w.UpperSashOpen = 100; w.LowerSashOpen = 100; d.recompute()
        ok = [w.StatusCode, w.Shape.isValid(), len(w.Shape.Solids)]
        w.setExpression("UpperSashOpen", "150"); d.recompute()
        clamped = [w.StatusCode, w.Status, w.Shape.isNull(), w.Shape.isValid()]
        dump([ok, clamped])
    ''')
    assert r[0] == ["OK", True, 1]
    assert r[1][0] == "CLAMPED" and r[1][2] is False and r[1][3] is True      # geometry IS produced


# ---------------------------------------------------------------- preset fill

@needs_fc
def test_preset_change_fills_the_nine_properties_and_never_the_percentages(ud):
    r, _ = fc(ud, '''
        d = App.newDocument("D"); mk_settings(d); w = mk_window(d); d.recompute()
        w.UpperSashOpen = 40; w.LowerSashOpen = 60
        w.Width = 999; w.Preset = "Gville-Station-bathroom"
        res = {"width": w.Width.Value, "height": w.Height.Value, "cols": w.PanesWide, "rows": w.PanesHigh,
               "up": w.UpperSashOpen, "lo": w.LowerSashOpen, "preset": w.Preset}
        w.Width = 5; w.Preset = "Gville-Station-bathroom"      # same value assigned again: accepted to refill
        res["refill"] = w.Width.Value
        dump(res)
    ''')
    assert (r["width"], r["height"], r["cols"], r["rows"]) == (609.6, 1219.2, 2, 2)
    assert (r["up"], r["lo"]) == (40, 60) and r["preset"] == "Gville-Station-bathroom"
    assert r["refill"] == 609.6


GUARD_SCENARIO = '''
CANARY = {canary}
if CANARY:
    class Canary(px().SashWindow): _PRESET_PROP = "ZPreset"
    cls, PP = Canary, "ZPreset"
else:
    cls, PP = None, "Preset"
d = App.newDocument("D"); d.UndoMode = 1; mk_settings(d); w = mk_window(d, "W", cls); d.recompute()
w.Width = 999
res = {{}}
# (i) change Preset inside a transaction, undo, redo
d.openTransaction("t"); setattr(w, PP, "Gville-Station-upper"); d.commitTransaction()
res["after_change"] = w.Width.Value
d.undo(); res["after_undo"] = [w.Width.Value, getattr(w, PP)]
d.redo(); res["after_redo"] = [w.Width.Value, getattr(w, PP)]
# (iii) copyObject into the same and into another document keeps an EDITED Width
w.Width = 999
c1 = d.copyObject(w, False); res["copy_same"] = c1.Width.Value
d2 = App.newDocument("D2"); mk_settings(d2); c2 = d2.copyObject(w, False); res["copy_other"] = c2.Width.Value
# (v) Preset bound by an expression never fills
w2 = mk_window(d, "W2", cls); w2.Width = 777
w2.setExpression(PP, "<<Gville-Station-bathroom>>"); d.recompute()
w2.Width = 777; w2.touch(); d.recompute()
res["expr_bound"] = [w2.Width.Value, getattr(w2, PP)]
dump(res)
'''


@needs_fc
@pytest.mark.parametrize("canary", [False, True], ids=["Preset", "ZPreset-canary"])
def test_preset_fill_guard(ud, canary):
    # canary: the preset property sorts AFTER Proxy, so onChanged reaches the proxy during restore/undo/copy;
    # the guard (not alphabetical luck) must be what protects the user's edited Width.
    r, _ = fc(ud, GUARD_SCENARIO.format(canary=canary))
    assert r["after_change"] == 914.4                          # a legitimate change fills inside a user transaction
    assert r["after_undo"][0] == 999.0                         # undo restores the EDIT, not a refill
    assert r["after_redo"][0] == 914.4
    assert r["copy_same"] == 999.0 and r["copy_other"] == 999.0
    assert r["expr_bound"][0] == 777.0                         # D15: an expression-bound Preset never fills


# ---------------------------------------------------------------- failures through the proxy

@needs_fc
def test_every_failure_code_through_the_proxy_and_recovery(ud):
    r, _ = fc(ud, '''
        d = App.newDocument("D"); s = mk_settings(d); a = mk_window(d, "A"); b = mk_window(d, "B"); d.recompute()
        def snap(o): return [o.StatusCode, o.Shape.isNull(), "Invalid" in o.State or "RecomputeError" in str(o.State)]
        out = {}
        a.PanesWide = 0; d.recompute(); out["invalid_input"] = snap(a); out["other_window"] = snap(b)
        out["invalid_text"] = a.Status
        a.PanesWide = 4; d.recompute(); out["recovered"] = snap(a)
        a.setExpression("Width", "-4 mm"); d.recompute(); out["negative_by_expression"] = snap(a)   # NOT clamped by FreeCAD
        a.setExpression("Width", None); a.Width = 1219.2; d.recompute()
        a.Settings = d.addObject("Part::Feature", "NotSettings"); d.recompute(); out["bad_link"] = snap(a)
        a.Settings = s; d.recompute()
        s2 = mk_settings(d, "Second")
        d.recompute(); out["untouched_after_second"] = [a.StatusCode, b.StatusCode]           # only recompute flags it
        a.touch(); d.recompute(); out["ambiguous_a"] = snap(a); out["b_untouched"] = b.StatusCode
        d.removeObject(s2.Name); a.touch(); d.recompute(); out["after_remove_second"] = snap(a)
        d.removeObject(s.Name); a.touch(); b.touch(); d.recompute(); out["no_settings"] = [snap(a), snap(b)]
        dump(out)
    ''')
    assert r["invalid_input"] == ["INVALID_INPUT", True, True] and "PanesWide" in r["invalid_text"]
    assert r["other_window"][0] == "OK" and r["other_window"][1] is False        # one bad window does not stop another
    assert r["recovered"][0] == "OK" and r["recovered"][1] is False
    assert r["negative_by_expression"][:2] == ["INVALID_INPUT", True]
    assert r["bad_link"][:2] == ["BAD_SETTINGS_LINK", True]
    assert r["untouched_after_second"] == ["OK", "OK"]                           # the documented limitation, pinned
    assert r["ambiguous_a"][:2] == ["AMBIGUOUS_SETTINGS", True] and r["b_untouched"] == "OK"
    assert r["after_remove_second"][:2] == ["OK", False]
    assert r["no_settings"][0][:2] == ["NO_SETTINGS", True] and r["no_settings"][1][:2] == ["NO_SETTINGS", True]


@needs_fc
@pytest.mark.parametrize("exc", ["TypeError", "IndexError", "ZeroDivisionError"])
def test_a_bug_is_recorded_as_build_failed_never_a_stale_ok(ud, exc):
    r, _ = fc(ud, f'''
        d = App.newDocument("D"); mk_settings(d); w = mk_window(d); d.recompute()
        assert w.StatusCode == "OK" and not w.Shape.isNull()
        from mr_generators.sash_window import shapes
        def boom(*a, **k): raise {exc}("injected")
        shapes.build_window = boom
        w.touch(); d.recompute()
        dump([w.StatusCode, w.Status, w.Shape.isNull(), "Invalid" in w.State])
    ''')
    assert r[0] == "BUILD_FAILED" and f"unexpected {exc}: injected" in r[1] and r[2] is True and r[3] is True


# ---------------------------------------------------------------- save / reopen / migration (fresh processes)

SAVE_BASE = '''
path = HERE + "/doc.FCStd"
d = App.newDocument("D"); mk_settings(d); w = mk_window(d); d.recompute()
w.Width = 999; w.UpperSashOpen = 50; d.recompute()
{extra}
d.saveAs(path); dump("saved")
'''
LOAD = '''
{pre}
d = App.openDocument(HERE + "/doc.FCStd"); w = d.getObject("W")
{body}
'''


def load_script(pre, body):
    return LOAD.format(pre=pre, body=textwrap.dedent(body))


@needs_fc
def test_save_reopen_keeps_proxy_edits_and_status(ud):
    fc(ud, SAVE_BASE.format(extra=""))
    r, _ = fc(ud, load_script(pre="", body='''
        res = {"proxy": type(w.Proxy).__name__, "module": type(w.Proxy).__module__, "width": w.Width.Value,
               "up": w.UpperSashOpen, "code": w.StatusCode, "settings": w.Settings.Name,
               "shape": [w.Shape.ShapeType, w.Shape.isValid()]}
        w.touch(); d.recompute(); res["after_touch"] = [w.StatusCode, w.Width.Value, list(w.State)]
        dump(res)
    '''))
    assert (r["proxy"], r["module"]) == ("SashWindow", "mr_generators.sash_window.proxy")     # production path restores
    assert r["width"] == 999.0 and r["up"] == 50                  # the edit survives: no preset fill during restore
    assert r["code"] == "OK" and r["settings"] == "ModelSettings" and r["shape"] == ["Solid", True]
    assert r["after_touch"] == ["OK", 999.0, ["Up-to-date"]]


@needs_fc
def test_failure_state_persists_through_save_and_reopen(ud):
    fc(ud, SAVE_BASE.format(extra='w.PanesWide = 0; d.recompute()'))
    r, _ = fc(ud, load_script(pre="", body='''
        dump([w.StatusCode, w.Status, w.Shape.isNull(), type(w.Proxy).__name__])
    '''))
    assert r[0] == "INVALID_INPUT" and "PanesWide" in r[1] and r[2] is True and r[3] == "SashWindow"


OLD_ENUMS = '''
with px().SashWindow._suppressed():
    w.StatusCode = ["OK", "CLAMPED"]; w.Preset = ["Gville-Station-main"]; w.WindowType = ["standard"]
'''


@needs_fc
def test_migration_enum_lists_saved_by_an_older_version(ud):
    fc(ud, SAVE_BASE.format(extra=OLD_ENUMS))
    r, _ = fc(ud, load_script(pre="", body='''
        res = {"status_list": list(w.getEnumerationsOfProperty("StatusCode")),
               "preset_list": list(w.getEnumerationsOfProperty("Preset")), "width": w.Width.Value}
        w.StatusCode = "FUSE_FAILED"; res["set_status"] = w.StatusCode          # a value added later must be assignable
        w.Preset = "G-cabin-bay-side"; res["after_preset"] = [w.Preset, w.Width.Value]   # and a legitimate change still fills
        dump(res)
    '''))
    assert r["status_list"][-1] == "INVALID_SHAPE" and len(r["status_list"]) == 10
    assert r["preset_list"][-1] == "G-cabin-bay-side" and len(r["preset_list"]) == 6
    assert r["width"] == 999.0                                 # re-sync did NOT fill from the preset
    assert r["set_status"] == "FUSE_FAILED" and r["after_preset"] == ["G-cabin-bay-side", 609.6]


@needs_fc
def test_migration_properties_missing_from_an_older_version(ud):
    fc(ud, SAVE_BASE.format(extra='w.removeProperty("GeneratorNote"); w.removeProperty("LowerSashOpen")'))
    r, _ = fc(ud, load_script(pre="", body='''
        res = {"note": "install the workbench" in w.GeneratorNote, "lo": w.LowerSashOpen, "width": w.Width.Value}
        w.touch(); d.recompute(); res["code"] = w.StatusCode
        dump(res)
    '''))
    assert r == {"note": True, "lo": 0, "width": 999.0, "code": "OK", "_": r.get("_")} or (
        r["note"] and r["lo"] == 0 and r["width"] == 999.0 and r["code"] == "OK")


@needs_fc
def test_presets_import_failure_at_restore_does_not_skip_redeclaration(ud):
    fc(ud, SAVE_BASE.format(extra=OLD_ENUMS + '\nw.removeProperty("LowerSashOpen")'))
    r, out = fc(ud, load_script(pre='sys.modules["mr_generators.sash_window.presets"] = None', body='''
        res = {"proxy": type(w.Proxy).__name__, "lo": w.LowerSashOpen, "width": w.Width.Value,
               "status_list": len(w.getEnumerationsOfProperty("StatusCode")),
               "preset_list": len(w.getEnumerationsOfProperty("Preset"))}
        dump(res)
    '''))
    assert r["proxy"] == "SashWindow"                            # the document opened and the proxy stayed attached
    assert r["lo"] == 0                                          # (1) re-declaration ran BEFORE the failing import
    assert r["width"] == 999.0
    assert "presets module unavailable at restore" in out        # and the failure was loud, not silent
    assert r["status_list"] == 10                                # StatusCode needs no presets: still re-synced
    assert r["preset_list"] == 1                                 # Preset needs the module: left as saved, and said so above


@needs_fc
def test_without_the_workbench_the_shape_survives_but_the_proxy_does_not(ud, tmp_path):
    fc(ud, SAVE_BASE.format(extra=""))
    bare = tmp_path / "bare"
    (bare / "home").mkdir(parents=True)
    (bare / "doc.FCStd").write_bytes((ud / "doc.FCStd").read_bytes())
    r, out = fc(bare, '''
        d = App.openDocument(HERE + "/doc.FCStd"); w = d.getObject("W")
        dump([w.Proxy is None, w.Shape.isNull(), w.GeneratorKind, "install the workbench" in w.GeneratorNote])
    ''')
    assert r == [True, False, "sash_window.Window", True]       # O1: the stored note is readable with no proxy at all
    assert "blocked import" in out


# ---------------------------------------------------------------- gaps the mutation run exposed in the first draft

CANARY_MODULE = (
    "from .proxy import SashWindow\n"
    "class Canary(SashWindow):\n"
    "    _PRESET_PROP = 'ZPreset'   # sorts AFTER Proxy, so FreeCAD calls onChanged for it during restore/merge\n"
)


def _with_canary(ud):
    (ud / "Mod" / "MR-generators" / "mr_generators" / "sash_window" / "_canary_testonly.py").write_text(CANARY_MODULE)
    return ud


@needs_fc
def test_canary_restore_keeps_an_edited_width(ud):
    # the REAL restore-time protection: with Preset sorting after Proxy, only the guard (Document.Restoring) saves Width
    _with_canary(ud)
    fc(ud, """
        from mr_generators.sash_window._canary_testonly import Canary
        d = App.newDocument("D"); mk_settings(d); w = mk_window(d, "W", Canary); d.recompute()
        w.Width = 999; d.saveAs(HERE + "/doc.FCStd"); dump("saved")
    """)
    r, _ = fc(ud, """
        d = App.openDocument(HERE + "/doc.FCStd"); w = d.getObject("W")
        dump([type(w.Proxy).__name__, w.Width.Value, w.ZPreset])
    """)
    assert r == ["Canary", 999.0, "Gville-Station-main"]


@needs_fc
def test_canary_merge_into_another_document_keeps_an_edited_width(ud):
    # Document.Importing: objects arriving through mergeProject must not be refilled either
    _with_canary(ud)
    fc(ud, """
        from mr_generators.sash_window._canary_testonly import Canary
        d = App.newDocument("D"); mk_settings(d); w = mk_window(d, "W", Canary); d.recompute()
        w.Width = 999; d.saveAs(HERE + "/doc.FCStd"); dump("saved")
    """)
    r, _ = fc(ud, """
        d2 = App.newDocument("Target"); d2.mergeProject(HERE + "/doc.FCStd")
        w = d2.getObject("W")
        dump([w.Width.Value, type(w.Proxy).__name__])
    """)
    assert r == [999.0, "Canary"]


@needs_fc
def test_expression_bound_preset_never_fills_even_on_direct_assignment(ud):
    # D15: Recomputing covers the recompute path, but assigning to a bound property outside a recompute is a
    # different route to onChanged: only the ExpressionEngine check stops that one.
    r, _ = fc(ud, """
        d = App.newDocument("D"); mk_settings(d); w = mk_window(d); d.recompute()
        w.setExpression("Preset", "<<Gville-Station-upper>>"); d.recompute()
        w.Width = 777
        w.Preset = "G-cabin-bay-side"
        dump(w.Width.Value)
    """)
    assert r == 777.0


@needs_fc
def test_suppression_nests_and_restores_the_previous_value(ud):
    r, _ = fc(ud, """
        S = px().SashWindow
        out = [S._suppress_preset_fill]
        with S._suppressed():
            out.append(S._suppress_preset_fill)
            with S._suppressed():
                out.append(S._suppress_preset_fill)
            out.append(S._suppress_preset_fill)        # the inner exit must NOT clear the outer suppression
        out.append(S._suppress_preset_fill)
        try:
            with S._suppressed():
                raise RuntimeError("x")
        except RuntimeError:
            pass
        out.append(S._suppress_preset_fill)            # restored even when the body raises
        dump(out)
    """)
    assert r == [False, True, True, True, False, False]


@needs_fc
def test_enum_resync_never_refills_an_edited_width(ud):
    r, _ = fc(ud, """
        d = App.newDocument("D"); mk_settings(d); w = mk_window(d); d.recompute()
        w.Width = 999
        from mr_generators.sash_window import presets
        w.Proxy._sync_enums(w, presets.PRESET_NAMES)        # the helper the restore path uses, outside a restore
        dump([w.Width.Value, w.Preset])
    """)
    assert r == [999.0, "Gville-Station-main"]


@needs_fc
def test_restore_rewrites_a_reworded_generator_note(ud):
    fc(ud, SAVE_BASE.format(extra='w.GeneratorNote = "an older, reworded note"'))
    r, _ = fc(ud, load_script(pre="", body='dump([w.GeneratorNote, w.GeneratorKind])'))
    assert "install the workbench" in r[0] and r[1] == "sash_window.Window"


@needs_fc
def test_execute_records_and_then_reraises(ud):
    # doc.recompute() swallows exceptions, so call execute() directly: it must record AND re-raise, never swallow
    r, _ = fc(ud, """
        d = App.newDocument("D"); mk_settings(d); w = mk_window(d); d.recompute()
        from mr_generators.sash_window import geometry as g, shapes
        out = {}
        w.PanesWide = 0
        try: w.Proxy.execute(w); out["typed"] = "no raise"
        except g.WindowBuildError as e: out["typed"] = [e.code, w.StatusCode]
        w.PanesWide = 4
        def boom(*a, **k): raise TypeError("injected")
        shapes.build_window = boom
        try: w.Proxy.execute(w); out["bug"] = "no raise"
        except TypeError as e: out["bug"] = [str(e), w.StatusCode]
        dump(out)
    """)
    assert r["typed"] == ["INVALID_INPUT", "INVALID_INPUT"]
    assert r["bug"] == ["injected", "BUILD_FAILED"]


SAME_SHAPE = """
def same(a, b):
    return abs(a.Volume - b.Volume) < 1e-9 and a.cut(b).Volume < 1e-9 and b.cut(a).Volume < 1e-9
"""


@needs_fc
def test_each_property_reaches_the_right_input(ud):
    # distinct values everywhere (thickness != kerf, upper != lower) so a swapped mapping cannot hide;
    # the oracle is the pure builder fed the same numbers
    r, _ = fc(ud, SAME_SHAPE + textwrap.dedent("""
        from mr_generators.sash_window import geometry as g, shapes
        d = App.newDocument("D"); s = mk_settings(d); w = mk_window(d)
        s.Scale = 72; s.MaterialThickness = 0.3; s.Kerf = 0.1
        w.Width = 1000; w.Height = 1500; w.PanesWide = 3; w.PanesHigh = 6; w.Mullion = 30
        w.CasingWidth = 80; w.CasingDepth = 110; w.FooterHeight = 70; w.ExtraFooter = 5
        w.UpperSashOpen = 100; w.LowerSashOpen = 30
        d.recompute()
        inputs = g.WindowInputs(width=1000, height=1500, panes_wide=3, panes_high=6, mullion=30, casing_width=80,
                                casing_depth=110, footer_height=70, extra_footer=5, upper_open=100, lower_open=30)
        expected = shapes.build_window(inputs, g.SettingsValues(72.0, 0.3, 0.1))
        swapped_pct = shapes.build_window(g.WindowInputs(**{**inputs.__dict__, "upper_open": 30, "lower_open": 100}),
                                          g.SettingsValues(72.0, 0.3, 0.1))
        swapped_tk = shapes.build_window(inputs, g.SettingsValues(72.0, 0.1, 0.3))
        dump({"code": w.StatusCode, "same": same(w.Shape, expected.solid),
              "distinguishable_pct": not same(expected.solid, swapped_pct.solid),
              "distinguishable_tk": not same(expected.solid, swapped_tk.solid),
              "opw": w.OpWidth.Value, "exp_opw": 1000 / 72 - 0.1})
    """))
    assert r["code"] == "OK" and r["same"] is True
    assert r["distinguishable_pct"] and r["distinguishable_tk"]        # the oracle really can tell a swap apart
    assert r["opw"] == pytest.approx(r["exp_opw"])


@needs_fc
def test_a_rebuild_stamps_the_current_generator_version(ud):
    r, _ = fc(ud, """
        d = App.newDocument("D"); mk_settings(d); w = mk_window(d); d.recompute()
        w.GeneratorVersion = "0.0.1"; w.touch(); d.recompute()
        dump(w.GeneratorVersion)
    """)
    assert r == "1.0.0"


@needs_fc
def test_restore_reasserts_the_settings_kind_that_windows_rely_on(ud):
    # a wrong or missing SettingsKind would make every window report NO_SETTINGS
    fc(ud, SAVE_BASE.format(extra='d.getObject("ModelSettings").SettingsKind = "tampered"'))
    r, _ = fc(ud, load_script(pre="", body='''
        s = d.getObject("ModelSettings")
        w.touch(); d.recompute()
        dump([s.SettingsKind, w.StatusCode])
    '''))
    assert r == ["sash_window.ModelSettings", "OK"]
