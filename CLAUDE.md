# MR-generators

FreeCAD workbench; the sash window is the first generator (spec: design-docs/freecad/window-generator-spec.md).

- Package `mr_generators`; module names are pickled into saved documents: choose once, never rename.
- Keep `mr_generators/__init__.py` and each generator's `__init__.py` import-safe (FreeCAD imports parents at restore).
- Pure logic (no FreeCAD import) is unit-tested under plain pytest; FreeCAD code is tested via FreeCADCmd (`FREECADCMD`).
- Bump the generator VERSION on every behavioural change.
- Test FreeCAD restore behaviour in a FRESH subprocess with an isolated FREECAD_USER_DATA.
