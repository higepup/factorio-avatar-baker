# Mod output and sharing

**Status:** planned (works in the prototype)

## What the user wants to do

Get a Factorio mod that works right away, play with friends, and update the look later
without breaking multiplayer.

## How it should work (from the user's side)

1. The user types a character name once (e.g. "Nova"). The tool makes the mod name
   (`nova-character`), the skins-factored skin id and the in-game names from it.
2. Output: a mod folder, plus **Export zip** for friends (correct `name_version` folder inside).
3. Optionally **Install to Factorio**: links or copies the folder into the Factorio mods folder.
4. Re-rendering keeps the mod at the same version, so friends can update sprites whenever
   they like; nobody gets a mod mismatch.
5. If a change does alter the Lua (e.g. a bigger crop box), the tool says so clearly and
   bumps the version.

## Rules / edge cases

- Mod names: letters, digits, `-` and `_`, 4–49 characters (portal rule).
- One skin per mod, so players load only the skins they want.
- Locale entries skins-factored requires are always written.
- The README of the generated mod reminds users not to upload models they don't have
  rights to.

## Open questions

- Generate a `thumbnail.png` for the mod list from the icon render?
- Offer a "server copy" (Lua and info only, tiny), since the server never loads sprites?
