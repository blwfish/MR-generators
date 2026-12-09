"""Icon paths. Import-safe (no FreeCAD): FreeCAD imports parent packages when it restores a document."""
import os

_ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "icons")


def icon_path(name):
    """Absolute path of a bundled icon (the file is not checked here; tests check every name that is used)."""
    return os.path.join(_ICON_DIR, name)
