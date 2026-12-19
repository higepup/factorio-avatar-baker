# 0029 Workers render from a stripped render copy, made by one more child Blender
Status: accepted
Context: #40. Real avatar files carry meshes no outfit shows (Quest LODs, duplicate
armatures); every worker loaded the whole file (~1.6 GB RAM each with 10 workers). The owner
decided: strip in a separate render copy; the setup file is never changed, the user sees
nothing.
Options for making the copy: (a) strip in the open session and save a copy, then restore;
(b) `bpy.data.libraries.write` of a chosen set of IDs; (c) a child Blender opens the saved
setup file, strips, saves the copy.
Decision: (c). (a) changes the user's session (undo, depsgraph of the full scene, exact
restore of collections); (b) can't leave out objects, as the scene reaches them all. The
copy maker starts with the workers; workers start with no file, wait for it and open it, so
a render still outlives a closed Blender. Kept: what some tier's look shows, the armature,
own objects, lights, and all they reference (`bpy.data.user_map`); then orphans purged.
The copy is reused while a key over every unit's source token (0027) matches.
Consequences: one extra full load per render that changes a token, in a background process;
the UI doesn't wait. Stamps still key on the setup file's tokens, so stripping never
re-renders. Whatever the token misses, the copy misses too (same rule as the stamps).
User lights are kept, which the "no look shows it" rule alone would delete.
