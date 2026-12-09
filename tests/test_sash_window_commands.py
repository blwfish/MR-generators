"""commands.py (actions), gui.py (flows with fake callbacks) and the workbench wiring (InitGui, icons, package.xml)."""
import ast
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from tests.fc_harness import REPO, fc, install, needs_fc


@pytest.fixture
def ud(tmp_path):
    return install(tmp_path)


# ---------------------------------------------------------------- add_window / ensure_settings

@needs_fc
def test_add_window_creates_settings_once_and_binds_it(ud):
    r, _ = fc(ud, """
        from mr_generators.sash_window import commands as C, presets
        d = App.newDocument("D")
        s, created = C.ensure_settings(d); s2, created2 = C.ensure_settings(d)
        a = C.add_window(d); b = C.add_window(d, "G-cabin-bay-side")
        dump({"created": [created, created2], "same": s.Name == s2.Name,
              "defaults": [s.Scale, s.MaterialThickness.Value, s.Kerf.Value, s.SettingsKind],
              "n_settings": len([o for o in d.Objects if "SettingsKind" in o.PropertiesList]),
              "a": [a.Label, a.Preset, a.Width.Value, a.Settings.Name, a.StatusCode, a.Shape.ShapeType, a.Shape.isValid()],
              "b": [b.Label, b.Preset, b.Width.Value, b.PanesHigh, b.Settings.Name, b.StatusCode],
              "default_is_first": a.Preset == presets.PRESET_NAMES[0]})
    """)
    assert r["created"] == [True, False] and r["same"] and r["n_settings"] == 1
    assert r["defaults"] == [87.0, 0.2, 0.2, "sash_window.ModelSettings"]
    assert r["a"] == ["Gville-Station-main", "Gville-Station-main", 1219.2, "ModelSettings", "OK", "Solid", True]
    assert r["b"] == ["G-cabin-bay-side", "G-cabin-bay-side", 609.6, 2, "ModelSettings", "OK"]
    assert r["default_is_first"]


@needs_fc
def test_add_window_is_a_single_undo_step_including_the_created_settings(ud):
    r, _ = fc(ud, """
        from mr_generators.sash_window import commands as C
        d = App.newDocument("D"); d.UndoMode = 1
        names = lambda: sorted(o.Name for o in d.Objects)
        C.add_window(d)
        after_first = names(); d.undo(); after_undo = names(); d.redo(); after_redo = names()
        C.add_window(d); d.undo(); after_second_undo = names()           # only the window goes; settings stay
        dump([after_first, after_undo, after_redo, after_second_undo, d.UndoNames[:1] if d.UndoCount else []])
    """)
    assert r[0] == ["ModelSettings", "SashWindow"] and r[1] == [] and r[2] == r[0]
    assert r[3] == ["ModelSettings", "SashWindow"]


@needs_fc
def test_failed_add_window_leaves_the_document_untouched(ud):
    r, _ = fc(ud, """
        from mr_generators.sash_window import commands as C, presets
        d = App.newDocument("D"); d.UndoMode = 1
        out = {}
        try: C.add_window(d, "Gville-Station-transom"); out["unknown"] = "no raise"
        except presets.PresetError: out["unknown"] = "PresetError"
        out["objects_after_unknown"] = len(d.Objects); out["undo_after_unknown"] = d.UndoCount
        C.add_window(d)
        before = [len(d.Objects), d.UndoCount]
        px().ModelSettings(d.addObject("App::FeaturePython", "Second"))   # now ambiguous
        before2 = [len(d.Objects), d.UndoCount]
        try: C.add_window(d); out["ambiguous"] = "no raise"
        except C.SettingsAmbiguousError as e: out["ambiguous"] = "SettingsAmbiguousError"; out["msg"] = str(e)
        out["unchanged"] = [[len(d.Objects), d.UndoCount], before2]
        out["bad_preset_none_string"] = None
        dump(out)
    """)
    assert r["unknown"] == "PresetError" and r["objects_after_unknown"] == 0 and r["undo_after_unknown"] == 0
    assert r["ambiguous"] == "SettingsAmbiguousError" and "ModelSettings" in r["msg"] and "Second" in r["msg"]
    assert r["unchanged"][0] == r["unchanged"][1]                       # aborted: no stray object, no undo entry


# ---------------------------------------------------------------- verify_windows

VERIFY_BASE = """
from mr_generators.sash_window import commands as C
d = App.newDocument("D")
a = C.add_window(d); b = C.add_window(d, "G-cabin-main")
d.addObject("Part::Feature", "Bystander")
"""


@needs_fc
def test_verify_healthy_document(ud):
    r, _ = fc(ud, VERIFY_BASE, """
        rep = C.verify_windows(d)
        dump([list(rep.windows), list(rep.dead), list(rep.failed), list(rep.clamped), rep.settings_count,
              rep.problems, rep.ok_count, C.format_report(rep)])
    """)
    assert r[0] == ["SashWindow", "SashWindow001"] and r[1:5] == [[], [], [], 1]
    assert r[5] == 0 and r[6] == 2 and r[7] == "2 sash window(s): 2 ok."


@needs_fc
def test_verify_reports_failures_clamping_and_ambiguity(ud):
    r, _ = fc(ud, VERIFY_BASE, """
        out = {}
        a.PanesWide = 0; b.setExpression("UpperSashOpen", "150")
        rep = C.verify_windows(d)
        out["failed"] = [list(f) for f in rep.failed]; out["clamped"] = list(rep.clamped); out["ok"] = rep.ok_count
        out["text_failed"] = "INVALID_INPUT" in C.format_report(rep) and "PanesWide" in C.format_report(rep)
        out["text_clamped"] = "clamped" in C.format_report(rep)
        a.PanesWide = 4; b.setExpression("UpperSashOpen", None); b.UpperSashOpen = 0; d.recompute()
        px().ModelSettings(d.addObject("App::FeaturePython", "Second")); d.recompute()
        out["lazy_before_verify"] = [a.StatusCode, b.StatusCode]          # the documented limitation
        rep2 = C.verify_windows(d)
        out["after_verify"] = [[f[0], f[1]] for f in rep2.failed]; out["settings_count"] = rep2.settings_count
        out["text_settings"] = "2 ModelSettings" in C.format_report(rep2)
        dump(out)
    """)
    assert r["failed"][0][:2] == ["SashWindow", "INVALID_INPUT"] and "PanesWide" in r["failed"][0][2]
    assert r["clamped"] == ["SashWindow001"] and r["ok"] == 0
    assert r["text_failed"] and r["text_clamped"]
    assert r["lazy_before_verify"] == ["OK", "OK"]                        # untouched windows still look fine...
    assert r["after_verify"] == [["SashWindow", "AMBIGUOUS_SETTINGS"], ["SashWindow001", "AMBIGUOUS_SETTINGS"]]  # ...until verified
    assert r["settings_count"] == 2 and r["text_settings"]


@needs_fc
def test_verify_lists_dead_windows_found_by_kind_not_by_proxy(ud):
    r, _ = fc(ud, VERIFY_BASE, """
        a.Proxy = None                       # a window whose proxy failed to load
        rep = C.verify_windows(d)
        dump([list(rep.windows), list(rep.dead), list(rep.failed), rep.ok_count, rep.problems, C.format_report(rep)])
    """)
    assert r[0] == ["SashWindow", "SashWindow001"]          # still FOUND although its proxy is gone
    assert r[1] == ["SashWindow"] and r[2] == [] and r[3] == 1 and r[4] == 1
    assert "SashWindow: NO PROXY" in r[5] and "do not save" in r[5]


@needs_fc
def test_verify_without_windows_or_settings(ud):
    r, _ = fc(ud, """
        from mr_generators.sash_window import commands as C
        d = App.newDocument("D")
        empty = C.verify_windows(d)
        a = d.addObject("Part::FeaturePython", "W"); px().SashWindow(a); d.recompute()
        no_settings = C.verify_windows(d)
        dump([C.format_report(empty), empty.problems, list(no_settings.failed), no_settings.problems, no_settings.settings_count])
    """)
    assert r[0] == "No sash windows in this document." and r[1] == 0
    assert r[2][0][:2] == ["W", "NO_SETTINGS"] and r[3] == 2 and r[4] == 0     # failed window + settings problem


@needs_fc
def test_problem_count_boundaries(ud):
    r, _ = fc(ud, """
        from mr_generators.sash_window.commands import VerifyReport as V
        one = lambda **k: V(**{"windows": ("W",), "dead": (), "failed": (), "clamped": (), "settings_count": 1, **k})
        dump([one().problems, one(settings_count=0).problems, one(settings_count=2).problems,
              V((), (), (), (), 0).problems, V((), (), (), (), 3).problems,
              one(dead=("W",)).problems, one(failed=(("W", "X", "t"),)).problems, one(clamped=("W",)).problems,
              one(dead=("W",)).ok_count, one(failed=(("W", "X", "t"),)).ok_count, one().ok_count])
    """)
    assert r == [0, 1, 1, 0, 0, 1, 1, 1, 0, 0, 1]


# ---------------------------------------------------------------- GUI flows with fake callbacks

@needs_fc
def test_add_and_verify_flows(ud):
    r, _ = fc(ud, """
        from mr_generators.sash_window import gui, presets
        out, warned, shown, asked = {}, [], [], []
        def choose(names): asked.append(list(names)); return choose.answer
        warn, show = warned.append, shown.append
        out["no_doc"] = [gui.add_window_flow(None, choose, warn), warned[-1]]
        d = App.newDocument("D")
        choose.answer = None;       out["cancel"] = [gui.add_window_flow(d, choose, warn), len(d.Objects)]
        choose.answer = "G-cabin-main"; w = gui.add_window_flow(d, choose, warn); out["made"] = [w.Preset, len(d.Objects)]
        choose.answer = "nonsense"; out["unknown"] = [gui.add_window_flow(d, choose, warn), "unknown preset" in warned[-1]]
        px().ModelSettings(d.addObject("App::FeaturePython", "Second"))
        choose.answer = "G-cabin-main"; out["ambiguous"] = [gui.add_window_flow(d, choose, warn), "ModelSettings" in warned[-1]]
        out["asked_names_in_order"] = asked[0] == list(presets.PRESET_NAMES)
        out["verify_no_doc"] = [gui.verify_flow(None, show), shown[-1]]
        rep = gui.verify_flow(d, show); out["verify"] = [rep.settings_count, "AMBIGUOUS" in shown[-1] or "ModelSettings" in shown[-1]]
        dump(out)
    """)
    assert r["no_doc"] == [None, "Open or create a document first."]
    assert r["cancel"] == [None, 0]                                         # cancelling the chooser changes nothing
    assert r["made"] == ["G-cabin-main", 2] and r["unknown"] == [None, True] and r["ambiguous"] == [None, True]
    assert r["asked_names_in_order"] and r["verify_no_doc"] == [None, "Open a document first."]
    assert r["verify"] == [2, True]


@needs_fc
def test_command_objects_are_complete(ud):
    r, _ = fc(ud, """
        import os
        from mr_generators.sash_window import gui
        out = {}
        for name, cmd in gui.COMMANDS.items():
            res = cmd.GetResources()
            out[name] = [sorted(res), os.path.isfile(res["Pixmap"]), cmd.IsActive(), callable(cmd.Activated)]
        d = App.newDocument("D")
        out["active_with_doc"] = [cmd.IsActive() for cmd in gui.COMMANDS.values()]
        dump(out)
    """)
    assert set(r) == {"MRGen_AddSashWindow", "MRGen_VerifySashWindows", "active_with_doc"}
    for name in ("MRGen_AddSashWindow", "MRGen_VerifySashWindows"):
        assert r[name] == [["MenuText", "Pixmap", "ToolTip"], True, False, True]       # inactive with no document
    assert r["active_with_doc"] == [True, True]


@needs_fc
def test_initgui_runs_the_way_freecads_loader_runs_it(ud):
    # FreeCAD exec()s InitGui.py inside a method: no __file__, and its top-level names are invisible to the
    # class body and methods. FreeCADGui is an empty stub under FreeCADCmd, so a fake supplies the API.
    r, _ = fc(ud, """
        import os, sys, types
        registered, commands, toolbars, menus = [], {}, {}, {}
        class Workbench:
            def appendToolbar(self, name, items): toolbars[name] = list(items)
            def appendMenu(self, name, items): menus[name] = list(items)
        fake = types.ModuleType("FreeCADGui")
        fake.Workbench = Workbench
        fake.addWorkbench = registered.append
        fake.addCommand = commands.__setitem__
        sys.modules["FreeCADGui"] = fake
        path = os.path.join(HERE, "Mod", "MR-generators", "InitGui.py")
        def run_like_the_loader(target):
            source = open(target).read()
            code = compile(source, target, "exec")
            exec(code)
        run_like_the_loader(path)
        wb = registered[0]
        wb.Initialize()
        dump({"n": len(registered), "cls": type(wb).__name__, "text": wb.MenuText, "icon_exists": os.path.isfile(wb.Icon),
              "icon_name": os.path.basename(wb.Icon), "class_name": wb.GetClassName(),
              "commands": sorted(commands), "toolbars": toolbars, "menus": menus})
    """)
    assert r["n"] == 1 and r["cls"] == "MRGeneratorsWorkbench" and r["class_name"] == "Gui::PythonWorkbench"
    assert r["icon_exists"] and r["icon_name"] == "sash_window.svg"
    names = ["MRGen_AddSashWindow", "MRGen_VerifySashWindows"]
    assert r["commands"] == sorted(names)
    assert r["toolbars"] == {"Sash windows": names} and r["menus"] == {"Sash windows": names}


# ---------------------------------------------------------------- plain pytest: package wiring and resources

def test_package_xml_points_at_the_workbench_class_in_initgui():
    root = ET.parse(REPO / "package.xml").getroot()
    ns = {"p": "https://wiki.freecad.org/Package_Metadata"}
    wb = root.find("p:content/p:workbench", ns)
    assert wb.find("p:classname", ns).text == "MRGeneratorsWorkbench"
    assert wb.find("p:subdirectory", ns).text == "./"
    classes = [n.name for n in ast.parse((REPO / "InitGui.py").read_text()).body if isinstance(n, ast.ClassDef)]
    assert classes == ["MRGeneratorsWorkbench"]


def test_every_icon_used_exists_and_is_valid_svg():
    from mr_generators.icons import icon_path
    for name in ("sash_window.svg", "add_window.svg", "verify_windows.svg"):
        path = Path(icon_path(name))
        assert path.is_file(), name
        assert ET.parse(path).getroot().tag.endswith("svg")


def test_initgui_names_no_top_level_helpers_inside_methods():
    # the exec-in-a-method trap: a method may not rely on names bound at InitGui's top level except `Gui`
    tree = ast.parse((REPO / "InitGui.py").read_text())
    top_level = {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    top_level |= {a.asname or a.name for n in tree.body if isinstance(n, ast.Import | ast.ImportFrom) for a in n.names}
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
    for fn in (n for n in cls.body if isinstance(n, ast.FunctionDef)):
        used = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
        assert not (used & (top_level - {"Gui"})), (fn.name, used & top_level)


# ---------------------------------------------------------------- gaps the mutation run exposed in the first draft

@needs_fc
def test_transactions_are_always_closed_and_invalid_presets_never_open_one(ud):
    r, _ = fc(ud, """
        from mr_generators.sash_window import commands as C, presets
        d = App.newDocument("D"); d.UndoMode = 1
        class Spy:
            def __init__(self, doc): self.doc, self.opened = doc, 0
            def openTransaction(self, name): self.opened += 1; return self.doc.openTransaction(name)
            def __getattr__(self, n): return getattr(self.doc, n)
        spy = Spy(d)
        C.add_window(spy)
        out = {"pending_after_success": d.HasPendingTransaction, "opened_ok": spy.opened}
        spy.opened = 0
        try: C.add_window(spy, "no-such-preset")
        except presets.PresetError: pass
        out["opened_for_unknown"] = spy.opened
        px().ModelSettings(d.addObject("App::FeaturePython", "Second"))
        try: C.add_window(spy)
        except C.SettingsAmbiguousError: pass
        out["pending_after_failure"] = d.HasPendingTransaction
        dump(out)
    """)
    assert r["pending_after_success"] is False and r["opened_ok"] == 1     # committed, not left dangling
    assert r["opened_for_unknown"] == 0                                    # an invalid preset fails BEFORE any transaction
    assert r["pending_after_failure"] is False                             # and a failure inside one is aborted


@needs_fc
def test_objects_with_the_wrong_kind_are_neither_settings_nor_windows(ud):
    r, _ = fc(ud, """
        from mr_generators.sash_window import commands as C
        d = App.newDocument("D")
        fake_settings = d.addObject("App::FeaturePython", "FakeSettings")
        fake_settings.addProperty("App::PropertyString", "SettingsKind", "S", ""); fake_settings.SettingsKind = "other.Settings"
        fake_window = d.addObject("Part::FeaturePython", "FakeWindow")
        fake_window.addProperty("App::PropertyString", "GeneratorKind", "S", ""); fake_window.GeneratorKind = "other.Thing"
        s, created = C.ensure_settings(d)                     # the impostor must not count as the document's settings
        w = C.add_window(d)
        rep = C.verify_windows(d)
        dump([created, s.Name, list(rep.windows), rep.settings_count])
    """)
    assert r == [True, "ModelSettings", ["SashWindow"], 1]


@needs_fc
def test_a_failure_midway_rolls_back_everything_including_the_created_settings(ud):
    r, _ = fc(ud, """
        from mr_generators.sash_window import commands as C
        from mr_generators.sash_window import proxy
        d = App.newDocument("D"); d.UndoMode = 1
        class Boom:
            def __init__(self, obj): raise RuntimeError("proxy failed after the objects were created")
        original = proxy.SashWindow
        proxy.SashWindow = Boom
        try: C.add_window(d); raised = None
        except RuntimeError as e: raised = str(e)
        proxy.SashWindow = original
        dump([raised, [o.Name for o in d.Objects], d.HasPendingTransaction, d.UndoCount])
    """)
    assert r[0] == "proxy failed after the objects were created"        # the error is not swallowed
    assert r[1] == [] and r[2] is False and r[3] == 0                   # no half-built window, no orphan settings
