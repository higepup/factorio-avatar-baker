# Animations

**Status:** planned (scripted poses and Mixamo import work in the prototype)

## What the user wants to do

Have their character move well in Factorio: idle, run, shoot, mine, and with Space Age the
mech armor take-off, hover and landing. Use nice clips without animating by hand.

## How it should work (from the user's side)

1. Out of the box, every Factorio animation has a built-in version that works on any mapped
   avatar, so a first render needs no clips at all.
2. **Clips:** **Use bundled clips** picks the bundled CC0 clips (one button, no files).
   **Import clips** brings in Mixamo or other FBX clips from a folder. Each clip becomes an
   action on the avatar.
3. Per Factorio animation, a dropdown picks the clip. Empty = built-in.
4. **Preview pose** shows a frame through the sprite camera. Space plays the clip in a loop.
5. Tail, ears, hair keep the avatar's own pose (optionally with a gentle procedural sway).

## Rules / edge cases

- Clips are squeezed into the fixed frame count, so changing clips never changes the mod's Lua.
- Forward travel in a clip is removed (works even without Mixamo's "In Place").
- Loops: the last frame should equal the first. Take-off and landing play once.
- Mining: the tool hits the ground at a fixed point in the loop (Factorio spawns dirt then).
  The UI should show where, and allow shifting the clip's phase.
- The gun and pickaxe stay in the right hand whatever the clip does.
- The repo never contains Mixamo files ([docs/avatar-sources.md](../../docs/avatar-sources.md)).

## Decided

- Frame counts match vanilla: 22 frames for idle, idle with gun, running and running with
  gun; 26 for mining.
- Running with a gun on the ground tiers uses vanilla's 18 directions + flipped shadow; the
  mech tier keeps 40.
- Bundled clips come from Quaternius's Universal Animation Library (CC0, credited with a link
  to the pack): `Jog_Fwd_Loop` for running, a one-handed pistol hold for the gun animations,
  `Jump_Start`/`Jump_Land` for mech take-off/landing and a short slice of the jump idle loop
  for hover. Only the chosen clips ship, as actions in one small .blend.
- Running with a gun is a layered blend: legs from the run clip, spine and arms from the
  pistol pose. The same gun arms go on mech take-off, landing and hover.
- Mining is a procedural clip generated in code; no mining clip is bundled or bought.
- The gun hold is a panel choice, Pistol or Rifle. The one-handed pistol stays the default.
  The built-in two-handed rifle pose applies to all gun animations (idle with gun, running
  with gun and the mech gun animations). Mixamo rifle clips also work through Import clips.
