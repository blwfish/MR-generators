"""Sash window actions (spec sections 4a and 10). FreeCAD-dependent but Qt-free, so they run under FreeCADCmd and
are tested there; gui.py only asks the user a question and calls these.

  add_window(doc, preset)   one undo step; creates the document's ModelSettings if it has none
  ensure_settings(doc)      the single ModelSettings, created if missing; refuses an ambiguous document
  verify_windows(doc)       touch + recompute every window and report; also lists windows whose proxy is dead
"""
from dataclasses import dataclass

import FreeCAD as App

from . import geometry as g
from . import presets, proxy


class SettingsAmbiguousError(RuntimeError):
    """The document holds more than one ModelSettings, so a new window could not know which to follow."""


def _settings_objects(doc):
    return [o for o in doc.Objects if "SettingsKind" in o.PropertiesList and o.SettingsKind == g.SETTINGS_KIND]


def _window_objects(doc):
    """Windows are found by their typed GeneratorKind property, never by proxy type: that breaks exactly when the
    proxy failed to restore, which is the case Verify exists to find."""
    return [o for o in doc.Objects if "GeneratorKind" in o.PropertiesList and o.GeneratorKind == proxy.GENERATOR_KIND]


def ensure_settings(doc):
    """Return (settings_object, created). Creates one (Scale 87, t 0.2, kerf 0.2) when the document has none."""
    found = _settings_objects(doc)
    if len(found) > 1:
        raise SettingsAmbiguousError("this document has %d ModelSettings (%s); remove all but one"
                                     % (len(found), ", ".join(o.Name for o in found)))
    if found:
        return found[0], False
    obj = doc.addObject("App::FeaturePython", "ModelSettings")
    proxy.ModelSettings(obj)
    return obj, True


def add_window(doc, preset=None):
    """Add one window, in ONE transaction (a single undo step), creating the ModelSettings if needed.
    Raises PresetError for an unknown preset and SettingsAmbiguousError for an ambiguous document; in either case
    the document is left exactly as it was."""
    name = presets.PRESET_NAMES[0] if preset is None else preset
    presets.get_preset(name)                                  # fail before touching the document
    doc.openTransaction("Add sash window")
    try:
        settings, _created = ensure_settings(doc)
        obj = doc.addObject("Part::FeaturePython", "SashWindow")
        proxy.SashWindow(obj)
        if name != presets.PRESET_NAMES[0]:
            proxy.apply_preset(obj, name)
        obj.Label = name
        obj.Settings = settings
        if App.GuiUp and obj.ViewObject is not None:
            proxy.SashWindowViewProxy(obj.ViewObject)
        doc.recompute()
    except BaseException:
        doc.abortTransaction()
        raise
    doc.commitTransaction()
    return obj


@dataclass(frozen=True)
class VerifyReport:
    windows: tuple            # names of every window found
    dead: tuple               # windows whose Proxy is None (the restore-gate hazard)
    failed: tuple             # (name, StatusCode, Status) for windows that did not build
    clamped: tuple            # names whose sash opening was clamped (geometry produced)
    settings_count: int

    @property
    def problems(self):
        return len(self.dead) + len(self.failed) + len(self.clamped) + (0 if self.settings_count == 1 or not self.windows else 1)

    @property
    def ok_count(self):
        return len(self.windows) - len(self.dead) - len(self.failed) - len(self.clamped)


def verify_windows(doc):
    """Touch every window whose proxy is alive, recompute, and report each one's typed StatusCode.
    A plain touch cannot detect a dead proxy (touching a proxy-less window is a silent no-op), so those are listed
    separately. Catches what a lazy recompute misses: a second ModelSettings added after the windows were built."""
    windows = _window_objects(doc)
    dead = [w.Name for w in windows if getattr(w, "Proxy", None) is None]
    for w in windows:
        if w.Name not in dead:
            w.touch()
    doc.recompute()
    failed, clamped = [], []
    for w in windows:
        if w.Name in dead:
            continue
        code = w.StatusCode
        if code == g.CLAMPED:
            clamped.append(w.Name)
        elif code != g.OK:
            failed.append((w.Name, code, w.Status))
        # a window that raised leaves StatusCode set by record_failure; an untouched-but-broken one is caught above
    return VerifyReport(tuple(w.Name for w in windows), tuple(dead), tuple(failed), tuple(clamped),
                        len(_settings_objects(doc)))


def format_report(report):
    """Human text for the console or a dialog."""
    if not report.windows:
        return "No sash windows in this document."
    lines = ["%d sash window(s): %d ok." % (len(report.windows), report.ok_count)]
    if report.settings_count != 1:
        lines.append("Settings: this document has %d ModelSettings (exactly one is required)." % report.settings_count)
    for name in report.dead:
        lines.append("%s: NO PROXY. The workbench is not loaded for this object; do not save the file "
                     "(saving discards the generator). Install or repair MR-generators and reopen." % name)
    for name, code, text in report.failed:
        lines.append("%s: %s - %s" % (name, code, text))
    for name in report.clamped:
        lines.append("%s: sash opening was clamped to 0-100%%." % name)
    return "\n".join(lines)
