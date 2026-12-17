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

## Open questions

- Should Make Factorio copy also strip things that will never be visible (e.g. Quest LOD
  meshes, duplicate armatures)? Or only hide them?
- Ship a "texture folder" picker in v1, or rely on the user's own fixes?
