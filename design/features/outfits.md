# Outfits per armor tier

**Status:** planned (works in the prototype)

## What the user wants to do

Show different clothes for each armor tier, e.g. casual with no armor, jacket with heavy
armor, full suit with power armor, and set this up again later without starting over.

## How it should work (from the user's side)

1. The panel lists the tiers: No armor, Heavy/Modular, Power, Mech. All four always show, whether or not Space Age is installed.
2. The user shows/hides clothing objects (eye icon) and sets shape keys (e.g. "top off"),
   then presses **Save** on a tier. **Load** puts that look back.
3. A tier with nothing saved uses the No armor look.
4. Each tier has its own **Render** button, so changing one outfit re-renders only that tier.

## Rules / edge cases

- A saved look = which objects are visible + every shape key value. Nothing else.
- Objects added after saving stay hidden in older looks until saved again.
- Hidden objects cost nothing at render time (measured), so users don't need to delete clothes.

## Decided

- M1 ships the vanilla 4 tiers (No armor, Heavy/Modular, Power, Mech). Configurable tiers
  (e.g. a separate look for modular armor) move to M2.
- The panel always shows all four tiers, including Mech, whether or not Space Age is installed.
  The generated mod adds the mech tier to its Lua only when Space Age is present.
- Armor tiers stay the vanilla 4 by default. Later (M2) the user can split a vanilla group
  into its own tier (e.g. modular armor separate from heavy) and add tiers for modded
  armors. Each extra tier costs a full extra render.
