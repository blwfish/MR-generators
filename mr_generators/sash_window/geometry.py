"""Sash window geometry: PURE Python (no FreeCAD import). Spec: design-docs/freecad/window-generator-spec.md

Everything here is arithmetic on plain numbers so it runs under plain pytest:
  * the closed StatusCode vocabulary (STATUS_CODES) and WindowBuildError   (spec section 7)
  * resolve_settings(): which ModelSettings applies to a window            (section 4a)
  * validate(): the ordered input rules                                    (section 5)
  * build_layout(): derived lengths, sash lattice, frame boxes, kinematics (sections 2, 5, 6)

Units: inputs are FULL-SCALE millimetres (a 4 ft window is 1219.2); every length in a Layout is
model-scale millimetres (full-scale / Scale). Coordinates: window face is the XZ plane, depth is +Y,
origin at the window centre, z = 0 at the meeting rail.
"""
import math
from dataclasses import dataclass
from typing import NamedTuple

# --------------------------------------------------------------------------- status vocabulary [D9]

OK = "OK"
CLAMPED = "CLAMPED"
INVALID_INPUT = "INVALID_INPUT"
NO_SETTINGS = "NO_SETTINGS"
AMBIGUOUS_SETTINGS = "AMBIGUOUS_SETTINGS"
BAD_SETTINGS_LINK = "BAD_SETTINGS_LINK"
BUILD_FAILED = "BUILD_FAILED"
FUSE_FAILED = "FUSE_FAILED"
NOT_SINGLE_SOLID = "NOT_SINGLE_SOLID"
INVALID_SHAPE = "INVALID_SHAPE"

# The ONE definition. Order is persisted as the FreeCAD enum list: append only, never reorder or rename.
STATUS_CODES = (
    OK, CLAMPED, INVALID_INPUT, NO_SETTINGS, AMBIGUOUS_SETTINGS, BAD_SETTINGS_LINK,
    BUILD_FAILED, FUSE_FAILED, NOT_SINGLE_SOLID, INVALID_SHAPE,
)
GEOMETRY_CODES = (OK, CLAMPED)                      # geometry is produced
FAILURE_CODES = tuple(c for c in STATUS_CODES if c not in GEOMETRY_CODES)   # no geometry


class WindowBuildError(Exception):
    """A window cannot be built. `code` is the typed signal (always one of FAILURE_CODES);
    `text` is for humans; `field` names the user-visible property chiefly responsible (or None)."""

    def __init__(self, code, text, field=None):
        if code not in FAILURE_CODES:
            raise ValueError("WindowBuildError needs one of %s, got %r" % (FAILURE_CODES, code))
        super().__init__(text)
        self.code, self.text, self.field = code, text, field


# --------------------------------------------------------------------------- policy constants

EPSILON = 0.01                 # D8: minimum feature size, model-scale mm
DELTA = 1e-9                   # tolerance, permissive direction, model-scale mm
SCALE_MIN, SCALE_MAX = 1.0, 1000.0                 # D14
MAX_SCALED_LENGTH = 10000.0                        # D14, model-scale mm
MAX_PANES_WIDE, MAX_PANES_HIGH = 12, 16            # D11 freeze guard
OVERLAP_IN_MULLIONS = 1        # meeting-rail overlap o = 1 x m (user-confirmed)
STILE_IN_MULLIONS = 2          # stile and every rail = 2 x m (user-confirmed)
CUTTER_OVERSHOOT_IN_T = 0.25   # cutters overshoot the sash plate in Y only, by t/4 each side
SETTINGS_KIND = "sash_window.ModelSettings"


# --------------------------------------------------------------------------- data

@dataclass(frozen=True)
class WindowInputs:
    """The window's own properties, FULL-SCALE mm (percentages are whole numbers)."""
    width: float
    height: float
    panes_wide: int
    panes_high: int            # TOTAL over both sashes
    mullion: float
    casing_width: float
    casing_depth: float
    footer_height: float
    extra_footer: float
    upper_open: int = 0
    lower_open: int = 0


@dataclass(frozen=True)
class SettingsValues:
    scale: float
    thickness: float           # MaterialThickness, model-scale mm
    kerf: float                # model-scale mm


@dataclass(frozen=True)
class SettingsCandidate:
    """Duck-typed stand-in for a document object: `kind` is its SettingsKind property value
    (None when the object has no such property)."""
    kind: str | None
    values: SettingsValues


class Box(NamedTuple):
    x0: float
    x1: float
    y0: float
    y1: float
    z0: float
    z1: float


@dataclass(frozen=True)
class SashSpec:
    name: str                  # "upper" | "lower"
    plate: Box                 # closed position
    cutters: tuple[Box, ...]   # cell cutters, Y-overshooting the plate; closed position
    dz: float                  # travel offset for the requested opening percentage


@dataclass(frozen=True)
class Layout:
    code: str                  # OK or CLAMPED
    text: str
    scale: float
    t: float
    m: float                   # model-scale mullion
    stile: float               # = rail = 2m
    overlap: float             # o
    op_width: float
    op_height: float
    punchout_width: float
    punchout_height: float
    pane_width: float          # cellW
    pane_height: float         # cellH
    n_cols: int
    rows_per_sash: int
    sash_height: float
    travel: float              # T
    casing_width: float        # scaled
    casing_depth: float        # D, scaled
    footer_height: float       # scaled
    extra_footer: float        # scaled
    upper_open: int            # after clamping
    lower_open: int

    def derived(self):
        """The read-only derived FreeCAD properties, by property name."""
        return {
            "OpWidth": self.op_width, "OpHeight": self.op_height,
            "PaneWidth": self.pane_width, "PaneHeight": self.pane_height,
            "PunchoutWidth": self.punchout_width, "PunchoutHeight": self.punchout_height,
        }


# --------------------------------------------------------------------------- settings (4a)

def resolve_settings(candidates, link=None):
    """Return the SettingsValues a window must use, or raise WindowBuildError.

    `candidates`: SettingsCandidate for every document object that claims to be settings.
    `link`: the candidate the window's Settings property points at, or None.
    Pinned order: a bad link beats the count rules; then zero -> NO_SETTINGS; then more than one ->
    AMBIGUOUS_SETTINGS (EVERY window checks this, bound or not); then the bound or the single one.
    """
    valid = [c for c in candidates if c.kind == SETTINGS_KIND]
    if link is not None and (link.kind != SETTINGS_KIND or not any(link is c for c in valid)):
        raise WindowBuildError(BAD_SETTINGS_LINK, "Settings points at an object that is not a ModelSettings", "Settings")
    if not valid:
        raise WindowBuildError(NO_SETTINGS, "this document has no ModelSettings (use Add window to create one)", "Settings")
    if len(valid) > 1:
        raise WindowBuildError(AMBIGUOUS_SETTINGS, "this document has %d ModelSettings; exactly one is required" % len(valid), "Settings")
    return (link or valid[0]).values


# --------------------------------------------------------------------------- derived lengths

def _ge(x, bound):
    """x >= bound, permissive by DELTA (floating point flips exact boundaries)."""
    return x >= bound - DELTA


def _raw_dims(w, s):
    """Derived lengths with NO validation (callers validate first, or only compare)."""
    m = w.mullion / s.scale
    stile = STILE_IN_MULLIONS * m
    o = OVERLAP_IN_MULLIONS * m
    op_w = w.width / s.scale - s.kerf
    op_h = w.height / s.scale - s.kerf
    n_cols = w.panes_wide
    rows = w.panes_high // 2
    sash_h = op_h / 2 + o / 2
    cell_w = (op_w - 2 * stile - (n_cols - 1) * m) / n_cols
    cell_h = (sash_h - 2 * stile - (rows - 1) * m) / rows
    return m, stile, o, op_w, op_h, n_cols, rows, sash_h, cell_w, cell_h


# --------------------------------------------------------------------------- validation (5)

def _fail(text, field):
    raise WindowBuildError(INVALID_INPUT, text, field)


def clamp_percent(p, field):
    """Whole percent -> (value in 0..100, was_clamped). Non-integers are rejected."""
    if isinstance(p, float):
        if not (math.isfinite(p) and p == int(p)):
            _fail("%s must be a whole number (got %r)" % (field, p), field)
        p = int(p)
    if not isinstance(p, int):
        _fail("%s must be a whole number (got %r)" % (field, p), field)
    clamped = min(100, max(0, p))
    return clamped, clamped != p


def validate(w, s):
    """Steps 2-6 of section 5, in order; raises WindowBuildError(INVALID_INPUT) on the first failure.
    (Step 1, settings resolution, is resolve_settings().)"""
    # 2. finite. Every later rule is a negated positive so NaN could not slip past anyway.
    for name, v in (
        ("Scale", s.scale), ("MaterialThickness", s.thickness), ("Kerf", s.kerf),
        ("Width", w.width), ("Height", w.height), ("PanesWide", w.panes_wide), ("PanesHigh", w.panes_high),
        ("Mullion", w.mullion), ("CasingWidth", w.casing_width), ("CasingDepth", w.casing_depth),
        ("FooterHeight", w.footer_height), ("ExtraFooter", w.extra_footer),
    ):
        if not math.isfinite(v):
            _fail("%s must be a finite number (got %r)" % (name, v), name)

    # 3. positivity and lower bounds
    t = s.thickness
    for name, ok, need in (
        ("Scale", s.scale > 0, "> 0"), ("Width", w.width > 0, "> 0"), ("Height", w.height > 0, "> 0"),
        ("FooterHeight", w.footer_height > 0, "> 0"),
        ("MaterialThickness", _ge(t, EPSILON), ">= %g mm" % EPSILON),
        ("Kerf", s.kerf >= 0, ">= 0"), ("ExtraFooter", w.extra_footer >= 0, ">= 0"),
        ("PanesWide", w.panes_wide >= 1, ">= 1"), ("PanesHigh", w.panes_high >= 2, ">= 2"),
    ):
        if not ok:
            _fail("%s must be %s" % (name, need), name)
    if w.panes_high % 2:
        _fail("PanesHigh must be even for a standard window (got %d)" % w.panes_high, "PanesHigh")

    # 4. upper bounds
    if not (SCALE_MIN <= s.scale <= SCALE_MAX):
        _fail("Scale must be between %g and %g (got %g)" % (SCALE_MIN, SCALE_MAX, s.scale), "Scale")
    for name, full in (("Width", w.width), ("Height", w.height), ("FooterHeight", w.footer_height),
                       ("ExtraFooter", w.extra_footer), ("CasingWidth", w.casing_width),
                       ("CasingDepth", w.casing_depth)):
        if full / s.scale > MAX_SCALED_LENGTH:
            _fail("%s is %g mm at model scale; the limit is %g mm" % (name, full / s.scale, MAX_SCALED_LENGTH), name)

    # 5. relational
    _m, stile, _o, _op_w, _op_h, _n_cols, _rows, _sash_h, cell_w, cell_h = _raw_dims(w, s)
    if not (s.kerf < min(w.width, w.height) / s.scale):
        _fail("Kerf (%g mm) must be smaller than the smaller of Width and Height at model scale (%g mm)"
              % (s.kerf, min(w.width, w.height) / s.scale), "Kerf")
    if not _ge(w.casing_depth / s.scale, 2 * t):
        _fail("CasingDepth at model scale (%g mm) must be at least 2 x MaterialThickness (%g mm): two sash planes"
              % (w.casing_depth / s.scale, 2 * t), "CasingDepth")
    if not _ge(w.footer_height / s.scale, t):
        _fail("FooterHeight at model scale (%g mm) must be at least MaterialThickness (%g mm)"
              % (w.footer_height / s.scale, t), "FooterHeight")
    for name, value in (
        ("PaneWidth", cell_w), ("PaneHeight", cell_h),
        ("Mullion (visible stile and rail, 2 x Mullion - MaterialThickness)", stile - t),
        ("CasingWidth (casing beyond the opening, CasingWidth - MaterialThickness)", w.casing_width / s.scale - t),
    ):
        if not _ge(value, EPSILON):
            _fail("%s would be %g mm; the minimum feature size is %g mm" % (name, value, EPSILON),
                  name.split(" ")[0])

    # 6. pane-count cap: a freeze guard, not a performance promise
    if w.panes_wide > MAX_PANES_WIDE:
        _fail("PanesWide is limited to %d (got %d)" % (MAX_PANES_WIDE, w.panes_wide), "PanesWide")
    if w.panes_high > MAX_PANES_HIGH:
        _fail("PanesHigh is limited to %d (got %d)" % (MAX_PANES_HIGH, w.panes_high), "PanesHigh")


# --------------------------------------------------------------------------- layout

def build_layout(w, s):
    """Validate, then compute everything the shape builder needs. Raises WindowBuildError."""
    validate(w, s)
    up, up_clamped = clamp_percent(w.upper_open, "UpperSashOpen")
    lo, lo_clamped = clamp_percent(w.lower_open, "LowerSashOpen")
    m, stile, o, op_w, op_h, n_cols, rows, sash_h, cell_w, cell_h = _raw_dims(w, s)
    clamped = up_clamped or lo_clamped
    return Layout(
        code=CLAMPED if clamped else OK,
        text="sash opening clamped to 0-100%" if clamped else "ok",
        scale=s.scale, t=s.thickness, m=m, stile=stile, overlap=o,
        op_width=op_w, op_height=op_h,
        punchout_width=w.width / s.scale, punchout_height=w.height / s.scale,
        pane_width=cell_w, pane_height=cell_h, n_cols=n_cols, rows_per_sash=rows,
        sash_height=sash_h, travel=op_h / 2 - o / 2,
        casing_width=w.casing_width / s.scale, casing_depth=w.casing_depth / s.scale,
        footer_height=w.footer_height / s.scale, extra_footer=w.extra_footer / s.scale,
        upper_open=up, lower_open=lo,
    )


def frame_boxes(L):
    """Casing, sill and bridge boxes (spec section 2 construction, section 7 bridges), by name.
    The casing is the union of the six `casing_*` boxes; it is a 3-sided inverted U (no bottom)."""
    a, b, t, cw, d = L.op_width / 2, L.op_height / 2, L.t, L.casing_width, L.casing_depth
    fl = a - t + cw                      # flange outer half-extent in x
    return {
        "casing_jamb_lip_pos":    Box(a - t, a, 0, d, -b, b),
        "casing_jamb_lip_neg":    Box(-a, -(a - t), 0, d, -b, b),
        "casing_jamb_flange_pos": Box(a - t, fl, 0, t, -b, b + cw - t),
        "casing_jamb_flange_neg": Box(-fl, -(a - t), 0, t, -b, b + cw - t),
        "casing_head_lip":        Box(-a, a, 0, d, b - t, b),
        "casing_head_flange":     Box(-fl, fl, 0, t, b - t, b - t + cw),
        "sill": Box(-(a + L.extra_footer + cw - t), a + L.extra_footer + cw - t, 0, t,
                    -b - L.footer_height, -b),
        "bridge_pos": Box(a - t, a, 0, t, -b - t, -b + t),
        "bridge_neg": Box(-a, -(a - t), 0, t, -b - t, -b + t),
    }


CASING_BOX_NAMES = ("casing_jamb_lip_pos", "casing_jamb_lip_neg", "casing_jamb_flange_pos",
                    "casing_jamb_flange_neg", "casing_head_lip", "casing_head_flange")


def sash_specs(L):
    """Upper and lower sash: plate, cell cutters and travel offset (spec sections 5 and 6)."""
    a, t, d, h2 = L.op_width / 2, L.t, L.casing_depth, L.op_height / 2
    ov = CUTTER_OVERSHOOT_IN_T * t
    cell_cols = [(-a + L.stile + i * (L.pane_width + L.m),
                  -a + L.stile + i * (L.pane_width + L.m) + L.pane_width) for i in range(L.n_cols)]
    upper_rows = []                                       # (z0, z1) from the top rail downwards
    for j in range(L.rows_per_sash):
        z1 = h2 - L.stile - j * (L.pane_height + L.m)
        upper_rows.append((z1 - L.pane_height, z1))
    lower_rows = [(-z1, -z0) for (z0, z1) in upper_rows]  # z-mirror: same lattice, different Y plane

    def make(name, y0, y1, z0, z1, rows, dz):
        plate = Box(-a, a, y0, y1, z0, z1)
        cutters = tuple(Box(cx0, cx1, y0 - ov, y1 + ov, rz0, rz1) for (cx0, cx1) in cell_cols for (rz0, rz1) in rows)
        return SashSpec(name, plate, cutters, dz)

    return (
        make("upper", d - 2 * t, d - t, -L.overlap / 2, h2, upper_rows, -(L.upper_open / 100.0) * L.travel),
        make("lower", d - t, d, -h2, L.overlap / 2, lower_rows, +(L.lower_open / 100.0) * L.travel),
    )
