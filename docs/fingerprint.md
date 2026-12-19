# Source token: what a frame's stamp hashes

`render/fingerprint.py` (needs bpy). The stamp of a unit ([workers.md](workers.md#stamps-stale-frames))
keys on a source token. `unit_sources(scene)` returns `source(unit) -> str`: a content hash
of what that unit's frames show, so a save that changes nothing visible keeps the frames.
Why this way: [decision 0027](decisions/0027-content-source-token.md). The same tokens, over
every unit, key the reuse of the workers' render copy ([render-copy.md](render-copy.md)); the
tokens are computed from the open setup file, never from the copy.

## Three parts

| Part | Hashes | A change re-renders |
|---|---|---|
| shared | every ID reachable from the render scene, plus the files it reads | every unit |
| tier | what the outfit objects look like under the tier's look (`tier_part`) | that tier |
| animation | the action `action_for` plays for (tier, animation), and the file's pose of the pose channels it leaves unkeyed | that animation |

`source(unit)` = sha256 of `FINGERPRINT_VERSION`, the three parts (32 hex digits).

The render settings of the panel (engine, quality preset, resolution) are not in the source
token: they live in `factorio_avatar_baker_output`, which the walk skips, and go into the
stamp key next to it (`workers.unit_key`, [workers.md](workers.md#stamps-stale-frames)). So
switching Fast/Best re-renders what is rendered next, and 2× renders into its own frame
folder with its own stamps ([ui.md](ui.md)); neither changes a token or the render copy's key.

**Shared.** A `Walker` starts at the scene and hashes each reached ID once, generically: every
RNA property of the ID and of the structs it owns (arrays, enums, nested structs,
collections). A pointer to another ID queues that ID (so only what the scene reaches counts:
an imported clip nobody picked, another scene, brushes don't); a struct of another ID or one
seen before is written as its path; embedded IDs (material node trees, the master collection)
are walked in place. Plain custom properties count; property groups (add-on storage) don't.
Bulk data is read with `foreach_get`: mesh, curves and point-cloud attributes (but not the
editor-only `.select*` / `.hide*` ones), face offsets, vertex-group weights, shape-key points,
F-curve keys. Images: the packed bytes, else size and mtime of the file (missing counts);
linked libraries: their file's size and mtime. Then the material look
([toon.md](toon.md#setting)): `look_part` adds `toon.setting(scene)` to the shared hash
unless it is the default (Original materials), so a default scene keeps the token it had
before the look had a panel control, and a look set by script but not applied yet still
counts (the render applies it).

**Paths.** A path string (a `FILE_PATH` or `DIR_PATH` property such as `Image.filepath`, and
a linked library's path in ID keys) is hashed as `normalise_path` spells it: `\` becomes `/`,
the blend-relative `//` stays with extra slashes and `./` after it dropped, `a//b`, `a/./b`
and `a/x/../b` collapse, and on Windows it is lowercased. Blender on Windows saves
`//textures/skin.png` as `//textures\skin.png`; both give the same token. Relative paths (the
default) don't change when the project folder moves, so neither do the frames.

**Tier.** Per outfit object (`look.outfit_objects`): shown or not and each shape-key value,
as `look.apply` would leave them for the tier (its look, else No armor's). With no look
saved at all, the objects as they are: `hide_render` and current values. So saving a look
equal to what is there changes nothing.

**Animation.** The user's pick for the animation, else the built-in action; walked like the
shared part. A built-in action not made yet hashes as "not made yet" (the child makes it):
making it (Preview Pose, Make Built-in Poses) re-renders that animation once. The built-in
follows the gun hold (`gun_hold`, [motion.md](motion.md#gun-hold)): each hold has its own
gun actions, so switching it changes exactly the gun animations' parts; a rifle action not
made yet hashes with its key (`built-in idle_with_gun+rifle, not made yet`), a pistol one
keeps the plain text. Switching back finds the old actions, and so the old stamps.

The render puts every pose channel back to the file's own pose before playing the action
([passes.md](passes.md#posing-posed)), so the animation part also hashes
`motion.actions.file_pose(armature)` (`pose_part`), per channel and array index, of the
channels that action doesn't key (`keyed_channels`; a built-in not made yet: all of them).
Changing the file's tail pose re-renders exactly the animations whose action doesn't key the
tail. The file's pose of a channel the armature's assigned action keys is the remembered one
(`fab_file_pose`) while it shows the action's value, so what Preview Pose left there (at any
frame) changes nothing; a hand edit of it counts like any pose change
([motion.md](motion.md#the-files-own-pose)).

## Left out (set by the render, or not in the image)

- the armature's action and animation-data slot; its playback settings, NLA and drivers count
  (no animation data = the defaults it gets);
- on the armature's pose bones, the transform channels (location, rotations, scale) and the
  remembered pose `fab_file_pose`: the animation part hashes the file's pose instead;
  other pose-bone properties count;
- the armature's heading: its location and rotation are replaced by its world matrix turned
  back to north (rounded to 5 decimals). The render turns it about world Z to each direction,
  so Preview Pose's facing changes nothing;
- `hide_viewport` / `hide_render` of outfit objects and props, shape-key values (tier part);
- the scene's frame, frame range, preview range, tool settings, cursor, keying sets, its
  `factorio_avatar_baker_output` (its engine is in the stamp key instead,
  [workers.md](workers.md#stamps-stale-frames)), `_preview` and `_actions` (`SCENE_SETTINGS`), the outfit
  store `fab_outfits`, and the raw look keys `fab_material_look`, `fab_outline`,
  `fab_material_applied` (`_OWN_KEYS`; the look counts through `look_part`, so setting
  Original again, or the outline under Original, changes nothing);
- RNA bookkeeping and derived values: use counts, `session_uid`, selection (`select*`),
  world/local/basis matrices, bounds, dimensions, evaluated pose matrices, mesh element
  collections and normals (hashed in bulk instead), image buffer state (`pixels`, `size`,
  `has_data`, ...), node-editor layout (location, width, collapsed), render output path.

The lists are `SKIP`, `SKIP_PREFIXES` and `SKIP_BY_TYPE`. A property that only the viewport
uses but isn't listed costs a re-render when changed, never a stale frame; a property the
render sets that isn't listed would make every Render start over, which the headless check
catches. Bump `FINGERPRINT_VERSION` when the walk changes.

## Cost

Run by the Render button after saving, before the children start. The test rig takes about
0.3 s; with an extra 100 k-vertex mesh, two vertex groups and 50 shape keys, 0.7 s (bpy 4.5).
The checks below pass with `bpy` 4.5 and 5.1.

## Checks

`tests/blender/fingerprint_check.py`: the same token after recomputing, Ctrl+S, reopening,
Preview Pose (two tiers, a facing), and name/title/worker changes; new tokens for exactly
the affected units after a shape key's points, a shape-key value with no look, a saved
outfit (its tier only), a look's value, a picked action and one of its keys (that animation
only), the gun hold (gun animations only, before and after their actions are made; back
to pistol gives the old tokens), the file's tail pose (the animations whose action doesn't
key it; not a value Preview Pose's action left on a channel it keys, even at another frame;
a hand edit of such a channel: the animations whose action leaves it unkeyed), a re-saved texture
file, a material value and the bone map; the same tokens for `//skin.png`, `//./skin.png`
and `//.\skin.png` (backslash resolved as Windows does), another for `//other.png`.
`tests/test_fingerprint.py` (no Blender): `normalise_path` spellings, and the walk of a path
property with `/` and `\`.
`tests/blender/preview_edit_check.py`: a tail edit made while Preview Pose's tail action is
assigned changes exactly the tokens of the animations that don't key the tail, and the
tokens stay equal across Ctrl+S and reopening; a second scene holding the armature at
another frame doesn't make the preview's value an edit.
`tests/blender/render_panel_check.py`: Render on a file with unsaved but invisible changes
saves it and keeps every frame; a material change discards them.

*Unverified (needs-local):* a texture path Blender on Windows rewrote with `\` keeping the
frames; tokens staying equal across save and reopen with real avatars
(VRM add-on data, many materials, linked libraries); the time it takes on them.
