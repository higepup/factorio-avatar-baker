# Import and bone mapping

**Status:** planned

## What the user wants to do

Get their avatar into the tool without knowing anything about rigs, and without risking
their original .blend.

## How it should work (from the user's side)

1. The user opens or imports their avatar in Blender (FBX, glTF/GLB, VRM, PMX).
   The tool tells them which add-on to install for VRM (VRM Add-on) or PMX (MMD Tools)
   if it's missing.
2. In the sidebar (N panel → Factorio), they press **Make Factorio copy**. The tool saves a
   separate .blend next to the original and switches to it. The original is never changed.
3. The tool picks the armature (the one with the most skinned meshes) and auto-maps its bones
   to a standard humanoid set. The panel shows the result as a list: green = found,
   red = missing required bone, with a dropdown to fix each one.
4. If textures are missing (common for VRChat FBX), **Find textures** asks for a folder
   and links base-colour textures by name.
5. The mapping is saved in the file, so they only do this once per avatar.

## Rules / edge cases

- Required bones: hips, spine, head, both upper arms, lower arms, hands, upper legs,
  lower legs, feet. Render is disabled until all are mapped.
- Optional bones (chest, neck, shoulders, toes, fingers) just improve the result.
- Extra bones (tail, ears, hair, breasts, twist bones) are left in the file's own pose.
- Models facing either way, in A-pose or T-pose, at any scale must work.
- Digitigrade legs: show a warning; mapping still works, results may need tweaks.

## Decided

- **Stripping happens in a render copy, not the setup file.** Make Factorio copy keeps
  everything, and the setup file the user edits is never changed by stripping. When a
  render starts, the tool saves a separate render copy for the background workers. In that
  copy it deletes every object that no saved tier look shows, apart from the armature, the
  tool's own objects and other render-scene objects, and purges orphan data. Workers open
  the smaller file and use less RAM each. The user sees none of this.

## Open questions

- Ship a "texture folder" picker in v1, or rely on the user's own fixes?
