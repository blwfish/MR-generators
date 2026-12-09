"""Loud failure for generated objects whose proxy did not load (spec O1).

When a saved FeaturePython's proxy module cannot be imported at restore (workbench
not installed under a Mod dir, renamed module, ...), FreeCAD keeps the shape and
properties but sets ``Proxy = None``: recompute silently does nothing and a re-save
discards the proxy for good. None of OUR code runs in that state, so the only
thing we can do is notice after restore. Objects are identified by the typed
``GeneratorKind`` property, never by parsing text.

FreeCAD's Python document observer has no finish-restore slot. ``slotActivateDocument``
fires after restore completes with properties loaded (verified on 27.1), so the
scan runs there. It must never raise: it reports its own failure instead.
"""

GENERATOR_KIND_PROPERTY = "GeneratorKind"


def find_dead_proxy_objects(objects):
    """Names of objects that carry GeneratorKind but have no live Proxy."""
    dead = []
    for obj in objects:
        if GENERATOR_KIND_PROPERTY not in obj.PropertiesList:
            continue
        if getattr(obj, "Proxy", None) is None:
            dead.append(obj.Name)
    return dead


def _console_error(message):
    import FreeCAD

    FreeCAD.Console.PrintError(message + "\n")


class DeadProxyWatcher:
    """Reports each dead-proxy object once per (document, object)."""

    def __init__(self, report=None):
        self._report = report or _console_error
        self._seen = set()
        self.scan_errors = 0

    def slotActivateDocument(self, doc):
        try:
            for name in find_dead_proxy_objects(doc.Objects):
                key = (doc.Name, name)
                if key in self._seen:
                    continue
                self._seen.add(key)
                self._report(
                    "MR-generators: %s#%s has no generator proxy (module not loadable). "
                    "Recompute will do nothing and saving will discard the generator; "
                    "install or repair the MR-generators workbench before saving." % key
                )
        except (AttributeError, TypeError, RuntimeError) as exc:
            self.scan_errors += 1
            self._report("MR-generators: dead-proxy scan failed: %s: %s" % (type(exc).__name__, exc))


_watcher = None


def register():
    """Install the watcher once (idempotent). Returns the live watcher."""
    global _watcher
    if _watcher is None:
        import FreeCAD

        _watcher = DeadProxyWatcher()
        FreeCAD.addDocumentObserver(_watcher)
    return _watcher
