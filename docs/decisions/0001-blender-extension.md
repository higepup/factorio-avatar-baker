# 0001 A Blender extension, not a standalone app
Status: accepted
Context: Users bring FBX, glTF/VRM, PMX and ripped models with shape keys and varied rigs. A standalone (e.g. Rust + wgpu) app would need its own FBX importer, skinning, shape keys, retargeting and renderer. The slow part (rendering) is already optimised in Blender; the parts a compiled app would speed up (packing, Lua) take seconds.
Decision: Ship a Blender extension (extensions.blender.org format). It builds the Factorio scene in the user's working copy by code; no base .blend to append into.
Consequences: Free importers and add-ons for every format; users need Blender. A Unity front end for VRChat users stays possible later, writing the same output.
