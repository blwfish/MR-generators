"""Regenerate/compare presets from a COPY of the legacy general-windows.FCStd (needs FreeCAD; never ships).

    LEGACY_COPY=/path/to/copy.FCStd FreeCADCmd tools/export_presets.py

Prints the legacy preset rows (winp!A9:J16) as JSON, lengths rounded to 1e-6. tests/test_presets.py compares
them with presets.py when LEGACY_JSON points at this output.
"""
import json
import os

import FreeCAD as App

KEYS = ("width", "height", "panes_wide", "panes_high", "mullion", "casing_width", "casing_depth", "footer_height", "extra_footer")

doc = App.openDocument(os.environ["LEGACY_COPY"])
sheet = next(o for o in doc.Objects if o.TypeId == "Spreadsheet::Sheet" and o.Label == "winp")
rows = {}
for r in range(9, 17):
    name = sheet.get("A%d" % r)
    vals = [sheet.get("%s%d" % (c, r)) for c in "BCDEFGHIJ"]
    vals = [v.Value if hasattr(v, "Value") else v for v in vals]
    rows[name] = {k: (int(v) if k.startswith("panes") else round(float(v), 6)) for k, v in zip(KEYS, vals, strict=True)}
print("LEGACY_JSON " + json.dumps(rows))
