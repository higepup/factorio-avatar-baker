# Vision

> First draft, written from the planning conversation. Rewrite freely.

factorio-avatar-baker is a Blender extension that turns any humanoid 3D avatar (VRChat,
Resonite, VRM, MMD or a downloaded model) into a Factorio character skin mod built on
[skins-factored](https://mods.factorio.com/mod/skins-factored).

Today, putting your own character into Factorio means hand-building a render pipeline:
camera angles, 8 or 40 directions, shadow sprites, sprite sheet limits, Lua prototypes.
This tool does all of that from inside Blender. You bring an avatar, pick outfits and
animations, press Render, and get a mod folder ready to drop into Factorio.

## Who it's for

- VR players (VRChat, Resonite) who want to see their avatar in Factorio and share it with friends.
- People with a VRM, MMD or downloaded model that wasn't made for VR.
- People who know a little Blender. They should not need to know Factorio modding.

## Core flows

1. **Import and map.** Open or import the avatar, let the tool make a separate working copy,
   auto-detect the skeleton, fix the mapping if needed ([features/import-and-map.md](features/import-and-map.md)).
2. **Outfits.** Choose which clothes and shape keys show for each armor tier
   ([features/outfits.md](features/outfits.md)).
3. **Animations.** Use the built-in animations, or your own clips (e.g. from Mixamo)
   ([features/animations.md](features/animations.md)).
4. **Render.** Render all or some tiers in the background with visible progress
   ([features/render.md](features/render.md)).
5. **Mod.** Get a ready mod folder or zip, and share it ([features/mod-output.md](features/mod-output.md)).

## Principles

- **Never touch the user's original file.** All work happens in a separate copy.
- **Works on any humanoid,** not just one naming scheme. Auto-detect first; let the user fix it.
- **Fast enough to iterate.** Re-render only what changed (one tier, one animation).
- **Stable for multiplayer.** Re-rendering sprites never forces friends to update the mod
  (the Lua stays the same, see [docs/decisions/0003-fixed-lua-contract.md](../docs/decisions/0003-fixed-lua-contract.md)).
- **Readable at sprite size** whatever the source materials are.
- **Nothing we can't share.** The public repo ships only GPL code and CC0 assets.
  Users bring their own models and Mixamo clips.

## Not in scope (for now)

- A standalone app (Rust or otherwise): Blender already imports, rigs and renders
  ([decision 0001](../docs/decisions/0001-blender-extension.md)).
- A Unity editor front end for VRChat users (possible later, same output format).
- Non-humanoid characters (spiders, vehicles).
- Uploading mods to the Factorio mod portal for the user.
- A player-colour mask layer (maybe later).
