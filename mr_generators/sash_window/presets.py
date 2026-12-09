"""Window presets (spec section 9, D1). Pure data; NO import-time validation (a failure here at document
restore would demote every window, spec section 11), so validate_preset() is called at use time and by tests.

Lengths are FULL-SCALE mm rounded to 1e-6 (the legacy sheet reads back e.g. 1219.1999999999998 for 4 ft).
The enum list built from PRESET_NAMES is persisted in saved documents: append new presets, never reorder or rename.
Excluded on purpose (deferred, spec section 8): the legacy transom and split rows.
"""

# preset key -> window property it fills. One definition; the proxy and the tests consume it.
KEY_TO_PROPERTY = {
    "width": "Width", "height": "Height", "panes_wide": "PanesWide", "panes_high": "PanesHigh",
    "mullion": "Mullion", "casing_width": "CasingWidth", "casing_depth": "CasingDepth",
    "footer_height": "FooterHeight", "extra_footer": "ExtraFooter",
}
REQUIRED_KEYS = frozenset(KEY_TO_PROPERTY)
INTEGER_KEYS = frozenset({"panes_wide", "panes_high"})

_FRAME = {"mullion": 25.4, "casing_width": 76.2, "casing_depth": 101.6, "footer_height": 76.2, "extra_footer": 2.54}

PRESETS = {
    "Gville-Station-main": {"width": 1219.2, "height": 1828.8, "panes_wide": 4, "panes_high": 4, **_FRAME},
    "Gville-Station-upper": {"width": 914.4, "height": 1219.2, "panes_wide": 3, "panes_high": 4, **_FRAME},
    "Gville-Station-bathroom": {"width": 609.6, "height": 1219.2, "panes_wide": 2, "panes_high": 2, **_FRAME},
    "G-cabin-main": {"width": 914.4, "height": 1828.8, "panes_wide": 1, "panes_high": 2, **_FRAME},
    "G-cabin-center": {"width": 914.4, "height": 1828.8, "panes_wide": 1, "panes_high": 2, **_FRAME},  # == cabin-main; both names kept
    "G-cabin-bay-side": {"width": 609.6, "height": 1828.8, "panes_wide": 1, "panes_high": 2, **_FRAME},
}
PRESET_NAMES = tuple(PRESETS)


class PresetError(ValueError):
    """An unknown preset or a malformed preset entry. Never a silent default."""


def validate_preset(name, data):
    """Raise PresetError unless `data` has exactly the required keys with the right number types."""
    keys = set(data)
    if keys != REQUIRED_KEYS:
        raise PresetError("preset %r: missing %s, unexpected %s" % (name, sorted(REQUIRED_KEYS - keys), sorted(keys - REQUIRED_KEYS)))
    for key, value in data.items():
        if isinstance(value, bool) or not isinstance(value, int if key in INTEGER_KEYS else (int, float)):
            raise PresetError("preset %r: %s must be %s, got %r" % (name, key, "an int" if key in INTEGER_KEYS else "a number", value))


def get_preset(name):
    """The validated preset dict for `name`."""
    try:
        data = PRESETS[name]
    except KeyError:
        raise PresetError("unknown preset %r (known: %s)" % (name, ", ".join(PRESET_NAMES))) from None
    validate_preset(name, data)
    return data
