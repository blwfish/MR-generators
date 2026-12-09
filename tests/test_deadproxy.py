"""Dead-proxy watcher: pure logic (plain pytest) + restore behaviour (FreeCADCmd, fresh processes)."""
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mr_generators import deadproxy  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


class Obj:
    def __init__(self, name, props, proxy="live"):
        self.Name, self.PropertiesList, self.Proxy = name, list(props), proxy


class Doc:
    def __init__(self, name, objects):
        self.Name, self.Objects = name, objects


K = deadproxy.GENERATOR_KIND_PROPERTY


def test_alive_dead_and_foreign_objects():
    objs = [Obj("A", [K]), Obj("B", [K], proxy=None), Obj("C", ["W"], proxy=None)]
    assert deadproxy.find_dead_proxy_objects(objs) == ["B"]   # C has no GeneratorKind: not ours


def test_empty_and_no_objects():
    assert deadproxy.find_dead_proxy_objects([]) == []


def test_reports_once_per_object_across_repeated_activation():
    lines = []
    w = deadproxy.DeadProxyWatcher(report=lines.append)
    doc = Doc("D", [Obj("B", [K], proxy=None)])
    w.slotActivateDocument(doc)
    w.slotActivateDocument(doc)
    assert len(lines) == 1 and "D#B" in lines[0]


def test_two_dead_objects_two_lines_and_same_name_in_other_document():
    lines = []
    w = deadproxy.DeadProxyWatcher(report=lines.append)
    w.slotActivateDocument(Doc("D1", [Obj("B", [K], None), Obj("C", [K], None)]))
    w.slotActivateDocument(Doc("D2", [Obj("B", [K], None)]))
    assert len(lines) == 3


def test_scan_failure_is_reported_and_counted_not_raised():
    lines = []
    w = deadproxy.DeadProxyWatcher(report=lines.append)
    w.slotActivateDocument(Doc("D", [object()]))     # no PropertiesList -> AttributeError
    assert w.scan_errors == 1 and "scan failed" in lines[0]


# ---------------------------------------------------------------- FreeCADCmd restore tests

FC = os.environ.get("FREECADCMD")
needs_fc = pytest.mark.skipif(not FC or not Path(FC).exists(), reason="set FREECADCMD to run")

PROXY_SRC = '''
import Part
class Thing:
    def __init__(self, obj):
        obj.addProperty("App::PropertyString", "GeneratorKind", "G", "").GeneratorKind = "test.Thing"
        obj.Proxy = self
    def execute(self, obj):
        obj.Shape = Part.makeBox(1, 1, 1)
'''


def _fc(userdata, code):
    env = dict(os.environ, FREECAD_USER_DATA=str(userdata), FREECAD_USER_HOME=str(userdata / "home"))
    script = userdata / "_run.py"
    script.write_text(textwrap.dedent(code))
    p = subprocess.run([FC, "-c", "exec(open(%r).read())" % str(script)], env=env,
                       capture_output=True, text=True, timeout=180)
    return p.stdout + p.stderr


@pytest.fixture
def userdata(tmp_path):
    ud = tmp_path / "ud"
    (ud / "home").mkdir(parents=True)
    wb = ud / "Mod" / "MR-generators"
    wb.mkdir(parents=True)
    shutil.copy(REPO / "Init.py", wb / "Init.py")
    shutil.copytree(REPO / "mr_generators", wb / "mr_generators", ignore=shutil.ignore_patterns("__pycache__"))
    return ud


def _save_doc(userdata, proxy_dir, doc_path):
    out = _fc(userdata, f"""
        import sys, FreeCAD as App
        sys.path.insert(0, {str(proxy_dir)!r})
        import thing_proxy
        d = App.newDocument("T"); o = d.addObject("Part::FeaturePython", "W"); thing_proxy.Thing(o)
        d.recompute(); d.saveAs({str(doc_path)!r}); print("SAVED")
    """)
    assert "SAVED" in out, out


def _load(userdata, doc_path):
    return _fc(userdata, f"""
        import FreeCAD as App
        d = App.openDocument({str(doc_path)!r}); o = d.getObject("W")
        print("PROXY_ALIVE=%s" % (getattr(o, "Proxy", None) is not None))
    """)


@needs_fc
def test_blocked_proxy_gives_exactly_one_loud_line(userdata, tmp_path):
    outside = tmp_path / "outside"; outside.mkdir(); (outside / "thing_proxy.py").write_text(PROXY_SRC)
    doc = tmp_path / "dead.FCStd"
    _save_doc(userdata, outside, doc)
    out = _load(userdata, doc)                      # fresh process: module NOT importable
    assert "PROXY_ALIVE=False" in out
    assert out.count("MR-generators: ") == 1, out
    assert "dead#W has no generator proxy" in out


@needs_fc
def test_healthy_proxy_is_silent(userdata, tmp_path):
    modmod = userdata / "Mod" / "TestProxyMod"; modmod.mkdir(parents=True)
    (modmod / "thing_proxy.py").write_text(PROXY_SRC)
    doc = tmp_path / "ok.FCStd"
    _save_doc(userdata, modmod, doc)
    out = _load(userdata, doc)                      # fresh process: module found under a Mod dir
    assert "PROXY_ALIVE=True" in out
    assert "MR-generators: " not in out
