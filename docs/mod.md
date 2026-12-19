# Mod folder and zip (`output/mod.py`, `export.py`)

Writes the text files of a one-skin skins-factored mod ([factorio.md](factorio.md#skins-factored)).
No bpy. Sheets are written separately by `output/sheets.py` ([sheets.md](sheets.md)) into the
mod's `graphics/` folder; the Lua names exactly the files `sheet_paths` gives.

## Inputs

`ModSpec(name, skin_id, title, character_name, version="1.0.0", author="", description="",
resolution=1)`,
validated on creation (`ModError`):

- `name`: mod name, 4–49 of `A-Z a-z 0-9 - _` (portal rule).
- `skin_id`: 1–64 of `a-z 0-9 - _`, not starting with `-`/`_`; not `engineer` (skins-factored's own).
- `version`: `major.minor.patch`. `title`, `character_name`: not blank.
- `resolution`: 1 or 2 (`contract.camera.RESOLUTIONS`); the render resolution of the frames
  ([decision 0038](decisions/0038-quality-presets-and-resolution.md)).

The panel derives them from one character name ([ui.md](ui.md#render)); `version` is only the
start value of a new folder ([below](#version)).

## Files

| Path | Content |
|---|---|
| `info.json` | name, version, title, author, description, `factorio_version` `2.1`, dependencies `base`, `skins-factored >= 1.4.0`, `? space-age` |
| `settings.lua` | schema check, `skins_factored.register_skin_id(id)` |
| `data.lua` | schema check, `skins_factored.create_skin(id, {icon, armor_animations = require("animations")})` |
| `animations.lua` | list of CharacterArmorAnimation, lowest tier first; the mech tier inside `if mods["space-age"]`, with [vanilla smoke](#vanilla-smoke) |
| `locale/en/locale.cfg` | the keys below |
| `graphics/icon.png` | 64 × 64 grey placeholder, written only if missing (a rendered icon is kept) |
| `graphics/<tier>/<animation>-<layer>[-n].png` | sheets, by `sheets.build_sheets(frames, sheet_dir(mod_dir))` |

Each layer table: `filename` (or `filenames` + `lines_per_file` when the layout splits),
`width`, `height`, `frame_count`, `direction_count`, `line_length`, `animation_speed`,
`shift` (crop-box centre / 64, from the 1× box), `scale` (`sprite_scale(resolution)`: 0.5 at
1×, 0.25 at 2×), and `draw_as_shadow = true` on shadow layers. At 2× `width`, `height` and the
layout come from the box scaled by 2 (more files where a layer no longer fits 8192 px).
Every field comes from `contract/` ([contract.md](contract.md)). The schema check errors
unless `skins_factored.schema_version == 2`.

Locale (`[section] key`): `[entity-name]` and `[entity-description]` for `character-<id>` and
`character-<id>-corpse`; `[string-mod-setting]` and `[string-mod-setting-description]` for
`skins-factored-selected-skin-<id>`. Values are one line; line breaks become `\n`.
The corpse's name and description are both `<character name>'s remains` (e.g. `Nova's remains`).
Locale is not Lua, so changing its wording never bumps the [version](#version).

## Vanilla smoke

skins-factored uses our list as given ([factorio.md](factorio.md#skins-factored)), so the mech
tier copies vanilla's smoke itself. `animations.lua` defines `copy_vanilla_smoke(tier)` and
wraps the mech table in it: at data stage it finds the entry in
`data.raw.character.character.animations` whose `armors` holds the tier's first armor
(`mech-armor`) and copies every string key containing `smoke` (`smoke_in_air`,
`smoke_cycles_per_tick`, `extra_smoke_cycles_per_tile`, ...) with `table.deepcopy`. Nothing is
hard-coded, so the values follow the game version; no matching entry means no smoke, not an
error. The tiers that do this are `_VANILLA_SMOKE_TIERS` in `output/mod.py`. The Lua text
stays fixed: the values are read in Factorio, not written by us.

Load order: Space Age inserts its mech entry into vanilla's list in its own `data.lua`, and
our `? space-age` dependency makes our `data.lua` run after it. skins-factored 1.4.0 never
changes vanilla's list: in `data-updates` it deep-copies the vanilla character into
`character-<id>` and sets the copy's `animations` to our list. So the vanilla mech entry is
still there when our `data.lua` runs.

## Byte-stable Lua

[Decision 0020](decisions/0020-generated-lua-text.md). The Lua depends only on the contract
plus `name`, `skin_id` and `resolution`; titles, version, author, description and the PNGs on disk never
change it. Fixed key order, `repr` floats, UTF-8 with `\n` on every platform, atomic writes.
`tests/fixtures/mod_lua/` is the snapshot: `tests/test_mod.py` fails on any Lua change. After a
deliberate contract change (which bumps the mod version, decision 0003) refresh it with
`FAB_UPDATE_SNAPSHOTS=1 python -m pytest tests/test_mod.py` and review the diff.

## Version

`release_version(spec, mod_dir) -> (version, previous)` picks the version written into an
existing folder ([decision 0003](decisions/0003-fixed-lua-contract.md), [0024](decisions/0024-panel-render-session.md)):

- no readable `info.json` with the same `name` → `spec.version` (`1.0.0`), `previous = None`;
- every Lua file on disk byte-identical to what the spec gives → the folder's version is
  kept: re-renders, titles, author and description never change it;
- any Lua file differs or is missing (a contract change, a new skin id, another resolution,
  a hand edit) → the
  minor version goes up (`1.4.2` → `1.5.0`) and `previous` is the old one, so the panel can
  say every player needs the new version.

## Export (`output/export.py`)

`export_mod(frame_dir, mod_dir, spec, progress=None) -> Export(mod_dir, spec, tiers,
previous_version)`: picks the version, packs every tier (`sheets.build_sheets`, which raises
`SheetError` on a partly rendered tier before writing anything, or on frames of another
resolution than `spec.resolution`), then `write_mod`. Packing
first means the Lua is only written once every sheet passed `check_sheets`. `progress(path)`
is called per sheet. No bpy: the panel runs it in a thread.

## Zip (`output/export.py`)

[Decision 0028](decisions/0028-deterministic-mod-zip.md). `export_zip(mod_dir, zip_path,
name=None) -> ZipExport(zip_path, folder, names)` zips a written mod folder:

- one top folder `<name>_<version>` (`mod.written_folder_name`, read from the folder's
  `info.json`; `ModError` when it is missing, invalid, or names another mod than `name`);
- entry names with `/` only, a folder entry before its contents, sorted by path parts;
- every entry dated 1980-01-01 00:00 with Unix permissions 0644 / 0755, PNGs stored, the rest
  deflated (level 6), so the same files give a byte-identical zip;
- hidden names, `*.tmp` (atomic-write leftovers) and `*.zip` are left out, as are symlinks;
- written to `<zip>.tmp` and moved into place; a `zip_path` inside the mod folder is refused.

It zips what is on disk: run `export_mod` / `write_mod` first. `tests/test_export_zip.py`
checks the folder name, the paths and the bytes.

## Not done here

Install to Factorio (later).
`tests/test_mod.py` runs the Lua against a stub skins-factored and a stand-in `data.raw` when
`lupa` is installed; loading the mod (folder or zip) in Factorio is `needs-local`.
