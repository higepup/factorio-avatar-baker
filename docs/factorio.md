# Factorio side: skins-factored and character prototypes

Researched for Factorio 2.1 with Space Age. Marked *unverified* where sources disagree or are missing.

## skins-factored

- Portal: https://mods.factorio.com/mod/skins-factored, source: https://codeberg.org/Penguin_Spy/skins-factored (MPL-2.0).
- Check `skins_factored.schema_version == 2`.
- `settings.lua`: `skins_factored.register_skin_id(id)`; id must be a valid prototype name.
- `data.lua`: `skins_factored.create_skin(id, { icon, armor_animations, corpse_animation?, water_reflection?, footprint_particle?, light? })`.
  Missing optional fields default to the engineer's. Armors not listed fall to the highest tier.
- Creates the prototype `character-<id>`. Players pick a skin by per-player mod setting,
  the picker GUI or `/character`.
- Required locale: `[entity-name]` / `[entity-description]` for `character-<id>` and
  `character-<id>-corpse`; `[string-mod-setting]` / `[string-mod-setting-description]` for
  `skins-factored-selected-skin-<id>`.
- info.json: `factorio_version` `2.1`, dependency `skins-factored >= 1.4.0` (its first 2.1 release,
  July 2026; current skin mods on the portal use 2.1), plus `? space-age` for the mech tier.
  Checked against the skins-factored 1.4.0 release (its README, `settings.lua`, `data.lua`):
  `factorio_version` 2.1, `schema_version` 2, `icon` and `armor_animations` required, the
  locale keys above. Its skin-id check is `^[%w_-]+$`, at most 171 characters, not `engineer`.
- skins-factored replaces `character.animations` with the skin's list as given: per-tier
  vanilla extras (the mech tier's smoke settings) are not filled in for the skin. Our
  `animations.lua` copies the smoke fields from vanilla itself ([mod.md](mod.md#vanilla-smoke)).
- One mod may register several skins; we use one skin per mod. Our files: [mod.md](mod.md).

## CharacterArmorAnimation

https://lua-api.factorio.com/latest/types/CharacterArmorAnimation.html

- Required: `idle_with_gun`, `running_with_gun`, `mining_with_tool`. Optional: `idle`, `running`,
  `flipped_shadow_running_with_gun`, `idle_with_gun_in_air`, `take_off`, `landing`, flying ones, smoke settings,
  `mining_with_tool_particles_animation_positions`, `armors`.
- `running_with_gun`: 18 or 40 directions. `flipped_shadow_running_with_gun`: nil or exactly 18.
- Layers: main, optional `_mask` (`apply_runtime_tint`), shadow (`draw_as_shadow = true`). All `scale = 0.5`.
- Directions start at north, clockwise. Sheets: columns = frames, rows = directions.
  Over 8192 px → `filenames` + `lines_per_file`; frames run `direction × frames + frame`,
  `line_length` per line, continuing into the next file. Our layout: [contract.md](contract.md#sheet-layout).

### Vanilla values

| Animation | Frames | Dirs | Speed | Notes |
|---|---|---|---|---|
| idle | 22 | 8 | 0.15 | |
| idle_with_gun | 22 | 8 | 0.15 | |
| running | 22 | 8 | 0.6 | |
| running_with_gun | 22 | 18 | 0.6 | + flipped shadow |
| mining_with_tool | 26 | 8 | 0.9 | particles at frame 19 |
| mech idle_with_gun | 22 | 8 | 0.16 | |
| mech running_with_gun | 22 | 40 | 0.37 | 5 files, lines_per_file 16 |
| mech mining_with_tool | 27 | 8 | 0.45 | particles {10, 25} |
| mech take_off / landing | 16 | 8 | 0.6 | + light layer |
| mech idle_with_gun_in_air | 5 | 8 | 0.2 | + light layer |

Prototype-level frame indices assume 22-frame runs: footprints left {5,16} right {10,21},
running sounds {5,16}. With other frame counts, adjust them.

Tiers: none; heavy + modular; power + power mk2; Space Age mech. The mech tier has no `idle`/`running`.

### What this project uses

The contract follows the vanilla values above: 22 frames for idle / idle_with_gun / running /
running_with_gun, 26 for mining (mech tier: its vanilla values). Ground tiers render
running_with_gun in 18 directions + `flipped_shadow_running_with_gun`; the mech tier keeps 40.
M1 ships the vanilla 4 tiers; configurable tiers are an M2 question (#41). The vanilla
footprint and running-sound frame indices therefore apply unchanged. The full table, crop
boxes and camera are in [contract.md](contract.md).

## Multiplayer and versions

- The multiplayer mod check compares name, version and a checksum. A test on the prototype
  showed changing PNGs keeps the checksum and changing Lua changes it. Whether locale files
  count is *unverified*; treat them as fixed.
- Clients only auto-download mods from the portal. Unpublished mods must be copied by hand,
  same version.

## Mod portal

- Mod name: letters, digits, `-`, `_`; longer than 3, shorter than 50 characters.
- Upload size limit: undocumented, forum reports about 250 MiB; uploads must finish in ~30 s.
- No copyrighted material without permission (https://factorio.com/terms-of-service).
  Third-party character skins exist and are tolerated, not cleared.

## Performance

- Factorio's "low" sprite resolution halves scale-0.5 sprites automatically; no separate
  low-res mod needed.
- Vanilla character PNGs are about 35 MB (+59 MB mech). The prototype's output was 122 MB.
