# Sprite sheets (`output/sheets.py`)

Turns the render's frame files into the sheet PNGs the mod's Lua names. numpy + `output/png.py`
only, no bpy. Sizes and positions come from `contract/layout.py` ([contract.md](contract.md#sheet-layout));
this module decides nothing about them.

## Names

Every function takes `resolution=1` (`contract.camera.RESOLUTIONS`): frames and sheets are
sized by `layer_layout(..., resolution)`, so frames pack only at the resolution they were
rendered at (a wrong size is a `SheetError`), and `check_sheets` checks one resolution.

`sheet_paths(tier, animation, layer)` → `<tier>/<animation>-<layer>.png`, or for a split
layer `<tier>/<animation>-<layer>-1.png`, `-2.png`, ... in `filenames` order. Relative to
the mod's sheet folder (`mod.sheet_dir(mod_dir)`, i.e. `graphics/`); the Lua writer
(`output/mod.py`, [mod.md](mod.md)) uses the same function.

## API

- `pack_frames(layout, read_frame, clean=None) -> [ndarray]`: the core; one RGBA array per
  file, frames placed by `layout.position`. Each frame must be exactly the frame size.
- `pack_layer(frame_dir, sheet_dir, tier, animation, layer)`: reads `frame_path` files,
  cleans shadow frames, writes the sheet files. `pack_tier(...)` does every layer.
- `missing_frames(frame_dir, tier)`: frame files not there yet.
- `fill_tier(sheet_dir, tier, source="none")`: sheets for an unrendered tier, see below.
- `build_sheets(frame_dir, sheet_dir, source="none", progress=None)`: all tiers; returns
  `{tier: "rendered" | "copied" | "stand-in"}` and ends with `verify_sheets`.
- `check_sheets(sheet_dir, tiers=None) -> [problem]` and `verify_sheets` (raises `SheetError`).

Sheets are written to `<name>.tmp` then renamed, so an interrupted pack never leaves a
half-written PNG under a real name.

## Shadow frames

Input: RGBA whose alpha is the shadow's strength; colour is ignored. `clean_shadow` sets
colour to black, drops alpha ≤ 8 (sampling noise) and drops lit pixels with fewer than 2
lit neighbours of 8 (specks). `render/passes.py` writes shadow frames that way, black with raw alpha ([passes.md](passes.md)).

## Unrendered tiers

[Decision 0011](decisions/0011-unrendered-tier-sheets.md). A tier with every frame file is
packed; one with none is unrendered; one with some is an error (interrupted render).
Unrendered tiers get byte copies of the source tier's sheets when every layer has the same
layout there (heavy and power from `none`), else transparent stand-ins for the whole tier
(mech). Stand-ins are `blank_png` (grey + alpha zeros, streamed through zlib): ~50 KB and
0.15 s at 3520 × 7680.

## Checker

`check_sheets` reads only PNG headers (`read_png_size`) and reports per file: missing,
unreadable, size ≠ `layout.file_size(i)`, side over 8192 px, and stray `.png` files in a
tier folder (e.g. `-3.png` left from a larger layout).
Before the check, `build_sheets` runs `remove_other_resolutions`: it deletes the files
another resolution names and this one doesn't (at 2× some layers split into `-1.png`, `-2.png`
where 1× writes one file, and back), so switching resolution on a written mod passes the check.

## Speed

Packing is dominated by `encode_png` (adaptive filters): for the largest sheet
(3520 × 7680, synthetic half-noise) ~7 s on one core and ~2.9 GB peak memory, mostly the
encoder's int16 filter candidates. Fine in the parent Blender after render; if memory gets
tight, encode in row bands. Not measured on a full render yet.
