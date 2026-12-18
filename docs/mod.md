# Mod folder (`output/mod.py`)

Writes the text files of a one-skin skins-factored mod ([factorio.md](factorio.md#skins-factored)).
No bpy. Sheets are written separately by `output/sheets.py` ([sheets.md](sheets.md)) into the
mod's `graphics/` folder; the Lua names exactly the files `sheet_paths` gives.

## Inputs

`ModSpec(name, skin_id, title, character_name, version="1.0.0", author="", description="")`,
validated on creation (`ModError`):

- `name`: mod name, 4–49 of `A-Z a-z 0-9 - _` (portal rule).
- `skin_id`: 1–64 of `a-z 0-9 - _`, not starting with `-`/`_`; not `engineer` (skins-factored's own).
- `version`: `major.minor.patch`. `title`, `character_name`: not blank.

In M1 these are passed in directly; deriving them from one character name is the UI's job (M1-19).

## Files

| Path | Content |
|---|---|
| `info.json` | name, version, title, author, description, `factorio_version` `2.1`, dependencies `base`, `skins-factored >= 1.4.0`, `? space-age` |
| `settings.lua` | schema check, `skins_factored.register_skin_id(id)` |
| `data.lua` | schema check, `skins_factored.create_skin(id, {icon, armor_animations = require("animations")})` |
| `animations.lua` | list of CharacterArmorAnimation, lowest tier first; the mech tier inside `if mods["space-age"]` |
| `locale/en/locale.cfg` | the keys below |
| `graphics/icon.png` | 64 × 64 grey placeholder, written only if missing (a rendered icon is kept) |
| `graphics/<tier>/<animation>-<layer>[-n].png` | sheets, by `sheets.build_sheets(frames, sheet_dir(mod_dir))` |

Each layer table: `filename` (or `filenames` + `lines_per_file` when the layout splits),
`width`, `height`, `frame_count`, `direction_count`, `line_length`, `animation_speed`,
`shift` (crop-box centre / 64), `scale = 0.5`, and `draw_as_shadow = true` on shadow layers.
Every field comes from `contract/` ([contract.md](contract.md)). The schema check errors
unless `skins_factored.schema_version == 2`.

Locale (`[section] key`): `[entity-name]` and `[entity-description]` for `character-<id>` and
`character-<id>-corpse`; `[string-mod-setting]` and `[string-mod-setting-description]` for
`skins-factored-selected-skin-<id>`. Values are one line; line breaks become `\n`.

## Byte-stable Lua

[Decision 0020](decisions/0020-generated-lua-text.md). The Lua depends only on the contract
plus `name` and `skin_id`; titles, version, author, description and the PNGs on disk never
change it. Fixed key order, `repr` floats, UTF-8 with `\n` on every platform, atomic writes.
`tests/fixtures/mod_lua/` is the snapshot: `tests/test_mod.py` fails on any Lua change. After a
deliberate contract change (which bumps the mod version, decision 0003) refresh it with
`FAB_UPDATE_SNAPSHOTS=1 python -m pytest tests/test_mod.py` and review the diff.

## Not done here

Zip export, install to Factorio, version bump on contract change, deriving names (M1-19 / later).
The mech tier has no smoke settings (`smoke_in_air` and the like, which vanilla's mech tier has);
skins-factored doesn't copy them from vanilla.
`tests/test_mod.py` runs the Lua against a stub skins-factored when `lupa` is installed;
loading the mod in Factorio is `needs-local`.
