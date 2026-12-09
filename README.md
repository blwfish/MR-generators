# MR-generators

A FreeCAD workbench of parametric model-railroad generators. The sash window is the first;
the older macro generators in `freecad-mr-generators` will be moved here later.

Status: the sash window generator works end to end (geometry, shapes, FeaturePython proxy, presets, commands,
toolbar). Design spec: `design-docs/freecad/window-generator-spec.md`.

## Using it

Pick the **MR generators** workbench. **Add sash window** asks for a preset and creates a window in the active document,
creating the document's `ModelSettings` (Scale 87, thickness 0.2 mm, kerf 0.2 mm) if it has none; it is one undo step.
Edit a window's properties (sizes, panes, `UpperSashOpen` / `LowerSashOpen` percentages) and it rebuilds as ONE fused
solid. **Verify sash windows** recomputes every window and reports failures, ambiguous settings and windows whose
generator is not loaded.

## Install

- Development: `git clone` this repo into your FreeCAD user `Mod/` directory.
- Others: Addon Manager, custom repository `https://github.com/blwfish/MR-generators`.

Restart FreeCAD, then pick the **MR generators** workbench.

## Hazard: documents need the workbench installed

Generated objects are FeaturePython. A file saved with them opened on a machine WITHOUT this
workbench in `Mod/` keeps its shape but loses its proxy: recompute does nothing, and saving
discards the generator for good. With the workbench installed but broken, a startup watcher
prints an error in the Report View naming each affected object; each object also carries a
read-only `GeneratorNote` property.

## Tests

`python3 -m pytest`. FreeCAD-backed tests need
`FREECADCMD=/path/to/FreeCADCmd` and skip otherwise.
