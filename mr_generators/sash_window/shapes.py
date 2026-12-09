"""Sash window Part code (needs FreeCAD). The arithmetic lives in geometry.py; this turns it into solids.

Pipeline (spec section 7): build_parts() -> assemble() (fuse + refine) -> finalize() (one valid solid),
orchestrated by build_window(), which wraps Part's exceptions in WindowBuildError so the proxy only ever
deals with typed codes. record_failure() is the one place a failure is written onto an object.
"""
from dataclasses import dataclass

import FreeCAD as App
import Part

from . import geometry as g

# Part raises ValueError ("length of box too small", "Null shape") and OCCDomainError ("creation of box
# failed") for tiny or huge sizes. OCCError and FreeCADError are RuntimeError subclasses; the tuple is
# named for readability. TypeError / IndexError are bugs, NOT input errors, and are deliberately excluded.
BUILD_EXCEPTIONS = (Part.OCCError, ValueError, RuntimeError)


@dataclass(frozen=True)
class BuildResult:
    solid: object
    derived: dict
    code: str
    text: str


def _box(b):
    return Part.makeBox(b.x1 - b.x0, b.y1 - b.y0, b.z1 - b.z0, App.Vector(b.x0, b.y0, b.z0))


def _only_solid(shape, what):
    solids = shape.Solids
    if len(solids) != 1:
        raise g.WindowBuildError(g.BUILD_FAILED, "%s is not one solid (%d)" % (what, len(solids)))
    return solids[0]


def _build_sash(spec, layout):
    plate = _box(spec.plate)
    cutters = [_box(c) for c in spec.cutters]
    sash = _only_solid(plate.cut(cutters).removeSplitter(), "%s sash" % spec.name)
    return sash.translated(App.Vector(0, 0, spec.dz))


def build_parts(layout):
    """Pre-fuse parts, by name: casing (ONE fused, refined solid), sill, bridges (list), upper, lower."""
    boxes = g.frame_boxes(layout)
    casing_boxes = [_box(boxes[n]) for n in g.CASING_BOX_NAMES]
    casing = _only_solid(casing_boxes[0].fuse(casing_boxes[1:]).removeSplitter(), "casing")
    upper, lower = g.sash_specs(layout)
    return {
        "casing": casing,
        "sill": _box(boxes["sill"]),
        "bridges": [_box(boxes["bridge_pos"]), _box(boxes["bridge_neg"])],
        "upper": _build_sash(upper, layout),
        "lower": _build_sash(lower, layout),
    }


def assemble(parts):
    """Fuse every part and refine (D2). Shape.fuse returns a Compound; removeSplitter returns a NEW shape."""
    pieces = [parts["sill"], *parts["bridges"], parts["upper"], parts["lower"]]
    return parts["casing"].fuse(pieces).removeSplitter()


def finalize(shape):
    """Order is pinned: solid count, then validity, then the Solid itself (so ShapeType == 'Solid')."""
    solids = shape.Solids
    if len(solids) != 1:
        raise g.WindowBuildError(g.NOT_SINGLE_SOLID, "the fused window has %d solids, expected 1" % len(solids))
    try:
        valid = shape.isValid()
    except BUILD_EXCEPTIONS as exc:                   # isValid raises OCCError on a null shape
        raise g.WindowBuildError(g.INVALID_SHAPE, "validity check failed: %s: %s" % (type(exc).__name__, exc)) from exc
    if not valid:
        raise g.WindowBuildError(g.INVALID_SHAPE, "the fused window is not a valid solid")
    return solids[0]


def build_window(inputs, settings):
    """Validate, build, fuse, finalize. Returns BuildResult (code OK or CLAMPED) or raises WindowBuildError.
    Exceptions outside BUILD_EXCEPTIONS (TypeError, IndexError, ...) are bugs and propagate unchanged."""
    layout = g.build_layout(inputs, settings)         # pure; raises INVALID_INPUT before any Part call
    try:
        parts = build_parts(layout)
    except BUILD_EXCEPTIONS as exc:
        raise g.WindowBuildError(g.BUILD_FAILED, "building the casing, sill or sashes failed: %s: %s"
                                 % (type(exc).__name__, exc)) from exc
    try:
        fused = assemble(parts)
    except BUILD_EXCEPTIONS as exc:
        raise g.WindowBuildError(g.FUSE_FAILED, "fusing the window failed: %s: %s" % (type(exc).__name__, exc)) from exc
    return BuildResult(finalize(fused), layout.derived(), layout.code, layout.text)


def record_failure(obj, err):
    """Write a failure onto `obj`: null the shape FIRST (raising in execute() does not clear it), then
    StatusCode and Status. A code missing from an un-synced enum list is re-synced; failing that only Status
    is set. Returns True when StatusCode was recorded, False when only the text could be."""
    obj.Shape = Part.Shape()
    recorded = False
    if "StatusCode" in obj.PropertiesList:
        try:
            obj.StatusCode = err.code
            recorded = True
        except ValueError:                             # enum list persisted by an older version
            try:
                obj.StatusCode = list(g.STATUS_CODES)
                obj.StatusCode = err.code
                recorded = True
            except (ValueError, TypeError):
                recorded = False
    if "Status" in obj.PropertiesList:
        obj.Status = err.text if recorded else "%s: %s" % (err.code, err.text)
    return recorded
