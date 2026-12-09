"""GUI glue for the workbench: commands registered by InitGui.py. Qt is imported lazily inside the ask/show helpers;
the flows take callbacks so they run (and are tested) under FreeCADCmd with fakes."""
import FreeCAD as App

from ..icons import icon_path
from . import commands, presets


def add_window_flow(doc, choose, warn):
    """Ask for a preset (choose(names) -> name or None) and add a window. Returns the window or None."""
    if doc is None:
        warn("Open or create a document first.")
        return None
    name = choose(list(presets.PRESET_NAMES))
    if name is None:
        return None
    try:
        return commands.add_window(doc, name)
    except (presets.PresetError, commands.SettingsAmbiguousError) as exc:
        warn(str(exc))
        return None


def verify_flow(doc, show):
    """Verify every window in `doc` and show the report. Returns the VerifyReport (None without a document)."""
    if doc is None:
        show("Open a document first.")
        return None
    report = commands.verify_windows(doc)
    show(commands.format_report(report))
    return report


def _qt():
    from PySide import QtWidgets
    return QtWidgets


def _choose_preset(names):
    qt = _qt()
    name, accepted = qt.QInputDialog.getItem(None, "Add sash window", "Preset:", names, 0, False)
    return name if accepted else None


def _show(text, warning=False):
    qt = _qt()
    (qt.QMessageBox.warning if warning else qt.QMessageBox.information)(None, "Sash windows", text)
    App.Console.PrintMessage(text + "\n")


class AddWindowCommand:
    def GetResources(self):
        return {"Pixmap": icon_path("add_window.svg"), "MenuText": "Add sash window",
                "ToolTip": "Add a parametric double-hung window from a preset (creates the document's "
                           "ModelSettings if needed)"}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        add_window_flow(App.ActiveDocument, _choose_preset, lambda t: _show(t, warning=True))


class VerifyWindowsCommand:
    def GetResources(self):
        return {"Pixmap": icon_path("verify_windows.svg"), "MenuText": "Verify sash windows",
                "ToolTip": "Recompute every sash window and report failures, ambiguous settings and windows "
                           "whose generator is not loaded"}

    def IsActive(self):
        return App.ActiveDocument is not None

    def Activated(self):
        verify_flow(App.ActiveDocument, _show)


COMMANDS = {"MRGen_AddSashWindow": AddWindowCommand(), "MRGen_VerifySashWindows": VerifyWindowsCommand()}
