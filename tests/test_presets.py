"""Presets: pure data tests (plain pytest) + optional comparison with the legacy sheet."""
import ast
import json
import os
from pathlib import Path

import pytest

from mr_generators.sash_window import geometry as g
from mr_generators.sash_window import presets as P
from tests.sash_fixtures import S87


def test_the_six_initial_presets_in_pinned_order():
    # order is persisted in the enum list: append only
    assert P.PRESET_NAMES == ("Gville-Station-main", "Gville-Station-upper", "Gville-Station-bathroom",
                              "G-cabin-main", "G-cabin-center", "G-cabin-bay-side")
    assert not any("transom" in n or "split" in n for n in P.PRESET_NAMES)       # deferred types excluded


def test_every_preset_is_complete_typed_and_rounded():
    for name, data in P.PRESETS.items():
        P.validate_preset(name, data)
        for key, v in data.items():
            if key in P.INTEGER_KEYS:
                assert type(v) is int and v >= 1, (name, key)
            else:
                assert v == round(v, 6) and v > 0, (name, key)


def test_cabin_center_is_numerically_identical_to_cabin_main():
    assert P.PRESETS["G-cabin-center"] == P.PRESETS["G-cabin-main"]


def test_key_to_property_covers_exactly_the_nine_fillable_properties():
    assert set(P.KEY_TO_PROPERTY) == P.REQUIRED_KEYS and len(P.KEY_TO_PROPERTY) == 9
    assert "UpperSashOpen" not in P.KEY_TO_PROPERTY.values()        # presets never touch the sash percentages


@pytest.mark.parametrize("name", P.PRESET_NAMES)
def test_every_preset_builds_a_valid_layout_at_the_document_defaults(name):
    L = g.build_layout(g.WindowInputs(**P.get_preset(name)), S87)
    assert L.code == g.OK


@pytest.mark.parametrize("bad", ["", "gville-station-main", "Gville-Station-transom", "Gville-Station-split", None])
def test_unknown_preset_is_an_error_not_a_default(bad):
    with pytest.raises(P.PresetError):
        P.get_preset(bad)


def test_malformed_entries_are_caught_at_use_time(monkeypatch):
    good = dict(P.PRESETS["G-cabin-main"])
    for label, entry in {
        "missing key": {k: v for k, v in good.items() if k != "mullion"},
        "extra key": {**good, "transom": 1.0},
        "float pane count": {**good, "panes_wide": 1.0},
        "string length": {**good, "width": "4 ft"},
        "bool length": {**good, "width": True},
    }.items():
        monkeypatch.setitem(P.PRESETS, "Broken", entry)
        with pytest.raises(P.PresetError):
            P.get_preset("Broken")
        assert label


def test_importing_the_module_runs_no_code_that_could_fail():
    # section 11: an import failure at document restore would demote every window, so the module body may only
    # define names; any bare call (e.g. a validation pass) at module level is rejected.
    tree = ast.parse(Path(P.__file__).read_text())
    for node in tree.body:
        assert not isinstance(node, ast.Expr) or isinstance(node.value, ast.Constant), ast.dump(node)[:80]


@pytest.mark.skipif(not os.environ.get("LEGACY_JSON"), reason="set LEGACY_JSON to the output of tools/export_presets.py")
def test_presets_match_the_legacy_sheet():
    text = Path(os.environ["LEGACY_JSON"]).read_text()
    legacy = json.loads(text.split("LEGACY_JSON ", 1)[1])
    for name in P.PRESET_NAMES:
        assert P.PRESETS[name] == legacy[name], name
    assert set(legacy) - set(P.PRESET_NAMES) == {"Gville-Station-transom", "Gville-Station-split"}
