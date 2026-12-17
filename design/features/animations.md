# Animations

**Status:** planned (scripted poses and Mixamo import work in the prototype)

## What the user wants to do

Have their character move well in Factorio: idle, run, shoot, mine, and with Space Age the
mech armor take-off, hover and landing. Use nice clips without animating by hand.

## How it should work (from the user's side)

1. Out of the box, every Factorio animation has a built-in version that works on any mapped
   avatar, so a first render needs no clips at all.
2. **Import clips:** the user drops FBX files (Mixamo, or the bundled CC0 library) into a
   folder and presses **Import clips**. Each becomes an action on their avatar.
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

## Open questions

- Frame counts: keep the prototype's 16 frames, or match vanilla (22 frames, mining 26)?
  Vanilla's footstep sounds and footprints assume 22-frame runs. More frames = slower renders.
- Which bundled clips: Quaternius Universal Animation Library (CC0) has idle/run; mining needs
  an authored clip.
- 18 or 40 directions for running with a gun on the ground tiers? (40 now; vanilla uses 18 +
  flipped shadow.)
