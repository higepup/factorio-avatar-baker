# Render

**Status:** planned (works in the prototype)

## What the user wants to do

Turn the posed avatar into Factorio sprites quickly, see how far along it is, and
re-render only what they changed.

## How it should work (from the user's side)

1. **Render everything**, or **Render** on one tier. It runs in the background; Blender stays usable.
2. The panel shows a progress bar with frames done and minutes left. Closing Blender
   doesn't stop it; a stopped render resumes where it left off.
3. Only one render runs at a time; the button says so if one is running.
4. A quality setting: **Fast** (default) and **Best**.
5. **Look:** "Original materials" or "Clean toon" (normalises any source materials to base
   colour + simple shading, optional thin outline), so models with lost shaders still read well.

## Rules / edge cases

- Fixed camera, light and crop boxes; see [docs/decisions/0003-fixed-lua-contract.md](../../docs/decisions/0003-fixed-lua-contract.md).
- Parts that stick out of the crop box are reported after the render, not silently cut.
- A full render should take well under an hour on a mid-range PC; a tier a few minutes
  where possible.
- Missing textures are reported, never "fixed" by guessing.

## Open questions

- EEVEE (likely much faster, needs a GPU) as default, Cycles as fallback? Needs a benchmark.
- Higher resolution option (2× costs about 3× render time in the prototype).
