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
| `animations.lua` | list of CharacterArmorAnimation, lowest tier first; the mech tier inside `if mods["space-age"]`, with [vanilla smoke](#vanilla-smoke) |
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
plus `name` and `skin_id`; titles, version, author, description and the PNGs on disk never
change it. Fixed key order, `repr` floats, UTF-8 with `\n` on every platform, atomic writes.
`tests/fixtures/mod_lua/` is the snapshot: `tests/test_mod.py` fails on any Lua change. After a
deliberate contract change (which bumps the mod version, decision 0003) refresh it with
`FAB_UPDATE_SNAPSHOTS=1 python -m pytest tests/test_mod.py` and review the diff.

## Not done here

Zip export, install to Factorio, version bump on contract change, deriving names (M1-19 / later).
`tests/test_mod.py` runs the Lua against a stub skins-factored and a stand-in `data.raw` when
`lupa` is installed; loading the mod in Factorio is `needs-local`.
