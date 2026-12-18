# 0007 Working copy: save-as next to the original, recognised by a marker in the file
Status: accepted
Context: "Make Factorio copy" must never write the avatar's own .blend, and running it on a copy must not copy the copy.
Decision: `wm.save_as_mainfile(copy=False)` to `<name>_factorio.blend` (then `_2`, `_3`, … — existing files are never replaced) in the original's folder, which switches the session to the copy. A copy is recognised only by a plain ID custom property `factorio_avatar_baker_copy_of` (original's file name) set on every scene before the save — never by its file name, so a user's own file that happens to end in `_factorio` is still treated as an original. Unsaved files are refused.
Consequences: Relative texture paths keep working; unsaved changes in the original go into the copy. A "Save As" of a copy is still a copy. The marker is a plain custom property, not a registered `bpy.props` one, so `scene[...]` access stays valid on 5.0+.
