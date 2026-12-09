"""Run scenario scripts in FRESH FreeCADCmd processes against an INSTALLED copy of the workbench.

FreeCAD's embedded Python has no pytest, so scenarios print JSON and plain pytest asserts on it. The workbench is
copied into an isolated FREECAD_USER_DATA/Mod/MR-generators exactly as an install would, and the repo itself is NOT
on sys.path: restore tests must find the proxy the way a user's FreeCAD does (a repo checkout is outside
__ModDirs__, so the restore gate would block it).
"""
import json
import os
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
FC = os.environ.get("FREECADCMD")
needs_fc = pytest.mark.skipif(not FC or not Path(FC).exists(), reason="set FREECADCMD to run")
MARK = "@@RESULT@@"

PREAMBLE = f'''
import json, sys
import FreeCAD as App
def dump(r): print({MARK!r} + json.dumps(r))
def px():
    from mr_generators.sash_window import proxy
    return proxy
def mk_settings(doc, name="ModelSettings"):
    s = doc.addObject("App::FeaturePython", name); px().ModelSettings(s); return s
def mk_window(doc, name="W", cls=None):
    o = doc.addObject("Part::FeaturePython", name); (cls or px().SashWindow)(o); return o
'''


def install(tmp_path, name="ud"):
    ud = tmp_path / name
    (ud / "home").mkdir(parents=True)
    wb = ud / "Mod" / "MR-generators"
    wb.mkdir(parents=True)
    for filename in ("Init.py", "InitGui.py", "package.xml"):
        shutil.copy(REPO / filename, wb / filename)
    shutil.copytree(REPO / "mr_generators", wb / "mr_generators", ignore=shutil.ignore_patterns("__pycache__"))
    return ud


def fc(ud, *bodies, timeout=300):
    """Run the body parts (each dedented on its own, so they can be concatenated) in a fresh process; returns (result, full_output). The result is whatever the scenario dump()ed."""
    script = Path(ud) / "_scenario.py"
    script.write_text("HERE = %r\n" % str(ud) + PREAMBLE + "".join(textwrap.dedent(b) for b in bodies))
    env = dict(os.environ, FREECAD_USER_DATA=str(ud), FREECAD_USER_HOME=str(Path(ud) / "home"))
    p = subprocess.run([FC, "-c", f"exec(open({str(script)!r}).read())"], env=env, capture_output=True, text=True,
                       timeout=timeout, check=False)
    out = p.stdout + p.stderr
    lines = [ln for ln in out.splitlines() if ln.startswith(MARK)]
    assert lines, "scenario produced no result:\n" + out[-3000:]
    return json.loads(lines[-1][len(MARK):]), out
