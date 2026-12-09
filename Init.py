# MR-generators: non-GUI init (runs in FreeCAD and FreeCADCmd). Keep it light, no Qt.
import FreeCAD as App

try:
    from mr_generators import deadproxy

    deadproxy.register()
except ImportError as _exc:
    App.Console.PrintError("MR-generators: cannot start dead-proxy watcher: %s\n" % _exc)
