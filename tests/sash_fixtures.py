"""Shared inputs for the sash window tests (importable from plain pytest AND from FreeCADCmd scenario scripts)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mr_generators.sash_window import geometry as g

IN = 25.4
FT = 12 * IN              # 4 ft evaluates to 1219.1999999999998 in the legacy sheet; this mimics it
S87 = g.SettingsValues(scale=87.0, thickness=0.2, kerf=0.2)


def win(w_ft, h_ft, cols, rows_total, **kw):
    """A window whose frame is the legacy cross-section shared by the six presets
    (CasingWidth 3 in, CasingDepth 4 in, FooterHeight 3 in, ExtraFooter 0.1 in)."""
    base = {"width": w_ft * FT, "height": h_ft * FT, "panes_wide": cols, "panes_high": rows_total, "mullion": IN,
            "casing_width": 3 * IN, "casing_depth": 4 * IN, "footer_height": 3 * IN, "extra_footer": 0.1 * IN}
    base.update(kw)
    return g.WindowInputs(**base)


MAIN = win(4, 6, 4, 4)
# name -> (inputs, (OpWidth, OpHeight, sashH, cellW, cellH, rows/sash, travel)) at scale 87, kerf 0.2 (spec section 5)
PRESETS = {
    "main": (win(4, 6, 4, 4), (13.8138, 20.8207, 10.5563, 2.9425, 4.5483, 2, 10.2644)),
    "upper": (win(3, 4, 3, 4), (10.3103, 13.8138, 7.0529, 2.8529, 2.7966, 2, 6.7609)),
    "bathroom": (win(2, 4, 2, 2), (6.8069, 13.8138, 7.0529, 2.6736, 5.8851, 1, 6.7609)),
    "cabin-main": (win(3, 6, 1, 2), (10.3103, 20.8207, 10.5563, 9.1425, 9.3885, 1, 10.2644)),
    "bay-side": (win(2, 6, 1, 2), (6.8069, 20.8207, 10.5563, 5.6391, 9.3885, 1, 10.2644)),
}
