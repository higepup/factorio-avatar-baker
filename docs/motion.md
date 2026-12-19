# Motion: built-in poses, clips and the action per animation

`motion/poses.py` (no bpy), `motion/actions.py`, `motion/retarget.py`, `motion/bundle.py`
(no bpy), `motion/bundled.py`, `motion/props.py`, `motion/operators.py`. Intent: `design/features/animations.md`. Approach:
[decision 0013](decisions/0013-builtin-poses-and-action-setting.md) (poses),
[0006](decisions/0006-world-space-retarget.md) and [0017](decisions/0017-clip-import.md) (clips),
[0031](decisions/0031-gun-hold-builtin-actions.md) (gun hold),
[0039](decisions/0039-bundled-clips.md) (bundled clips).
Sampling: [contract.md](contract.md) (`motion/sample.py`).

## Poses in humanoid terms (`poses.py`)

- Character axes: `x` right, `y` forward, `z` up. A pose gives each humanoid bone a local
  rotation about those axes, in its parent's posed frame; `world_rotations(pose)` composes
  them down the spec tree (`humanoid.PARENT`), so a rotation on a bone the rig lacks
  (e.g. `chest`) still reaches its children.
- Zero pose = **reference pose**: upright, arms and legs straight down, the rest as rested.
- `rot(bone, pitch, out, yaw)`: `out` first, then `pitch`, then `yaw` (degrees). Positive
  `pitch` swings a hanging limb forward (leans the spine back); `out` moves a limb away from
  the body (sign per side); positive `yaw` turns the front to the left.
- `Pose.offset`: hips offset in character axes, in leg lengths (hip to knee + knee to ankle).
- Helpers: `pose(offset=..., bone=dict(pitch=...))`, `merge` (stack), `blend` (slerp),
  `keyed(t, [(t0, pose0), ...])` (smoothstep between key poses).

| Built-in | Loop | What it does |
|---|---|---|
| `idle` | yes | soft knees, arms hanging slightly out, breathing (chest, head, hips) |
| `idle_with_gun` | yes | gun arms (see Gun hold), breathing |
| `running` | yes | jog in place: left leg forward at t = 0.25, arms against legs, hips bob twice per loop |
| `running_with_gun` | yes | `running` legs + gun arms; also plays the flipped shadow |
| `mining_with_tool` | yes | two-handed overhead swing; hits exactly at the particle frames |
| `mining_with_tool@mech` | yes | same, two hits in 27 frames (mech particle frames 10, 25) |
| `take_off` | once | gun idle → crouch → push → hover |
| `landing` | once | hover → touch down → crouch → gun idle |
| `idle_with_gun_in_air` | yes | hover: hips `HOVER_LIFT` = 0.6 leg lengths up, legs hanging, toes down, bob |

- `builtin_key(tier, animation, hold=PISTOL)`: the animation's name, or `<name>@<tier>` when
  an earlier tier has the same animation with other frames/loop/particle frames; a gun
  animation with the rifle hold adds `+rifle`. The flipped shadow maps to
  `running_with_gun` (`SHARED`).
- `builtins(hold=PISTOL)` → `{key: Builtin}` for one hold; `all_builtins()` over both. A `Builtin`'s range is `(1, 1 + frames)` for a loop (end
  = start pose) and `(1, frames)` once; one key per whole frame, so
  `animation_sample_times` lands on keys. Mining hit phase = `(particle frame − 1) / frames`.

## Gun hold

`GUN_ANIMATIONS`: the animations whose contract prop is the gun (`idle_with_gun`,
`running_with_gun` and its flipped shadow, `take_off`, `landing`, `idle_with_gun_in_air`).
Their arms come from `_gun_arms(hold)`, merged onto the legs and body of each pose:

| Hold | Arms |
|---|---|
| `pistol` (default, design) | one-handed: right upper arm pitched 55°, forearm level and forward (gun hand); left arm hanging relaxed |
| `rifle` | two-handed (`RIFLE_ARMS`): right forearm forward and in, hand turned so the gun points forward at chest height; left arm reaching forward, palm under the front of the barrel |

The angles of `RIFLE_ARMS` were tuned on the headless test rig (a 1.7 m Mixamo-named T-pose
rig) so the left palm lands under the gun prop's barrel (`render/scene.py`); the hands keep
that relation whatever the body does (both arms hang off the chest). The choice is
`gun_hold` on `Scene.factorio_avatar_baker_actions`, read with `actions.gun_hold(scene)`.
Each hold has its own built-in actions (pistol: plain keys, so older files keep theirs), so
switching re-renders only the gun animations ([fingerprint.md](fingerprint.md)). A picked
clip plays as it is whatever the hold (a Mixamo rifle clip goes through Import Clips).

## Pose → action (`actions.py`, Blender only)

`Rig(armature, mapping=None)` reads the stored bone map (or takes `mapping`, as for a clip's
source armature) (`rig/bone_map.valid_map`; `PoseError` if a
required bone is missing) and the rest pose:

- `C` (character frame in armature space): up = hips → head, right = right upper leg −
  left upper leg (made orthogonal), forward = up × right. Facing is detected, never assumed.
- `align`: upper/lower arm and leg turned from their rest direction (head → next joint's
  head) to straight down; hand, fingers, foot, toes inherit the segment's turn.
- Target rotation in armature space `C·W·C⁻¹ · align · rest`; position from the parent
  chain (+ `C·offset·leg length` on hips). Walking from the roots,
  `basis = (posed parent · parent rest⁻¹ · rest)⁻¹ · target`: no depsgraph updates.
  `bases(pose, own_pose)` for a built-in; `bases_world(world, offset, own_pose)` takes the
  world rotations (character axes, every humanoid bone) and hips offset (leg lengths) directly.
- Unmapped bones (tail, ears, hair, twist) are **not keyed**: they keep the file's own pose
  (`matrix_basis` when the action is made), and mapped bones below them follow it. So a
  pose the user gives them carries into every animation: the fix for a tail that sticks out
  of a crop box ([ui.md](ui.md#crop-box-fit)).
- Keys: rotation in the bone's own `rotation_mode` (quaternion with sign continuity,
  axis-angle, or Euler made compatible); location only on bones that aren't connected.
  Linear interpolation.
- `curves_from_bases(pose_bones, [(frame, bases)])` → `write_curves(action, slot, curves)`;
  shared by built-ins and clips.
- Written through the layered API, never `action.fcurves`: `action.slots.new('OBJECT', …)`,
  `action.layers.new` → `strips.new(type='KEYFRAME')` → `strip.channelbag(slot, ensure=True)`
  → `fcurves.new(path, index=)`, groups via `channelbag.groups.new` (works on 4.5 and 5.x).
- The action: name `FAB <key> (<armature>)`, custom properties `fab_builtin` (key) and
  `fab_armature` (armature data name) for lookup, fake user, manual frame range, cyclic flag
  for loops. Not assigned; `assign_action(armature, action)` assigns and picks a slot.
- `make_builtin_actions(armature, hold=PISTOL)` (re)makes all of one hold; old ones are
  removed, not duplicated. The other hold's gun actions are left alone.

## Clips → actions (`retarget.py`)

Operator `factorio_avatar_baker.import_clips` (`directory`; a folder picker when invoked):
every `*.fbx` directly in the folder, sorted by name, onto the scene's armature. Any
humanoid source rig: Mixamo, Quaternius UAL, any other named scheme, or unknown names
([0022](decisions/0022-clip-source-mapped-like-avatar.md)). Reports
skipped files as warnings and the slowest import time; cancelled when nothing imported.

Per file (`import_clip(armature, path)`):

1. `bpy.ops.import_scene.fbx`; the source armature = `bone_map.pick_armature` of the new
   objects, its action and slot from `animation_data`. Mapped like an avatar with
   `detect.armature_map`: by name in every scheme of [bone-mapping.md](bone-mapping.md)
   (`mixamorig:`, Quaternius UAL = `unreal`, VRoid, MMD, Rigify, ...), else by skeleton
   shape (topology fallback); `Source.scheme` says which. `Rig(source, mapping)`;
   `ClipError` if a required bone is missing, there is no armature or no animation.
   Bones above the hips (Quaternius `root`) and leaf tips (`*_leaf_*`) stay unmapped: root
   motion reaches the hips through the parent walk and is removed as travel (step 4). MMD's
   下半身/上半身 being siblings doesn't matter: each `W` comes from its own posed matrix.
2. `Source`: the clip's F-curves from its channelbag
   (`anim_utils.action_get_channelbag_for_slot`). Key times = every whole frame from the
   first key to the last (both ends exact). Pose per time evaluated from the curves
   (location, rotation in the bone's `rotation_mode`, scale), walked down the parents in the
   source armature's space: no `frame_set`.
3. Per humanoid bone, `W = C_s⁻¹ · posed · (align_s · rest_s)⁻¹ · C_s` (character axes,
   relative to the reference pose; A/T-pose differences cancel through `align`). Humanoid
   bones the clip lacks take their humanoid parent's `W` (fingers follow the hand).
4. Hips offset = posed − rest hips position, in source character axes and **source leg
   lengths**; `remove_travel` subtracts the horizontal drift from the first key to the last,
   linearly (vertical bob stays). The target plays it in its own leg lengths, so feet move
   as far relative to the body as in the clip.
5. `Rig.bases_world` on the target, then the shared writer: quaternion signs continuous,
   linear keys, unmapped target bones not keyed.
6. Everything the importer added (objects, armatures, meshes, materials, images, textures,
   actions, ...) is removed, then `view_layer.update()` (without it the view layer still
   lists the removed objects, as `None`); scene fps, frame range, selection and active
   object restored.

The action: `mx_<file stem>`, custom properties `fab_clip` (stem) and `fab_armature`, fake
user, manual frame range = the clip's key range in the **clip's own frame numbers** (the
importer reads the file's fps; sampling only uses the range). Not cyclic, not assigned.
Re-importing a file for the same armature clears and rewrites that action
(`find_clip_action`), so a pick in `Scene.factorio_avatar_baker_actions` survives.

Measured in `tests/blender/retarget_check.py` (synthetic 25-frame Mixamo-named run with
forward travel, exported to FBX in the test): ~0.05 s per clip; in place within 5 mm;
a planted foot moves 0.01 mm with the clip's thigh/shin ratio and 14 mm (1.6 % of the leg)
with a different one. `tests/blender/retarget_sources_check.py` runs the same clips from a
Quaternius-named rig (`root` carrying the travel, A-pose arms, leaf bones, facing +X, 15 %
larger) and from a rig with unknown names (topology map): same results.

## Bundled clips (`bundle.py`, `bundled.py`)

[Decision 0039](decisions/0039-bundled-clips.md); which clips and why:
[cc0-clips.md](cc0-clips.md#decided).

- **The file:** `motion/bundled/ual_clips.blend` (shipped in the extension zip, credit in
  `motion/bundled/CREDITS.txt`): one source armature `UAL_Rig` (no mesh, no animation) and
  one action per clip of `bundle.CLIPS` (`Idle_Loop`, `Pistol_Idle_Loop`,
  `Pistol_Aim_Neutral`, `Jog_Fwd_Loop`, `Jump_Start`, `Jump_Land`, `Jump_Loop`), each with
  `fab_bundle_clip` = its clip name. **Not in the repo yet**: the pack downloads from itch.io,
  so the owner builds it (`needs-local`, [dev.md](dev.md#bundled-clips)). Without it
  `bundled.available()` is false and the panel says "This build has no bundled clips".
- **Recipes** (`bundle.RECIPES`, one per animation but mining, which stays the built-in
  swing):

  | Animation | Base clip | Layer |
  |---|---|---|
  | idle | `Idle_Loop` | |
  | idle_with_gun | `Pistol_Idle_Loop` | |
  | running | `Jog_Fwd_Loop` | |
  | running_with_gun | `Jog_Fwd_Loop` | upper body from `Pistol_Aim_Neutral` |
  | take_off / landing | `Jump_Start` / `Jump_Land` | arms from `Pistol_Aim_Neutral` |
  | idle_with_gun_in_air | `Jump_Loop`, 6-frame slice forward and back (12 frames) | arms from `Pistol_Aim_Neutral` |

- **Layer** (`bundled.layered`): the upper clip's pose at its first key, held. Masks
  (`bundle.mask_bones`): `upper_body` = spine and every spec descendant (head, arms,
  fingers), `arms` = both shoulders down. Each masked bone's world rotation becomes
  `W_base[anchor] · W_upper[anchor]⁻¹ · W_upper[bone]`, anchor = the spec parent of the mask
  (hips, upperChest): the clip's local rotations below the anchor, so the arms stay on a
  chest that crouches or leans. Hips offset and travel removal from the base only.
- **Slice** (`bundle.sample_plan`): base key times up to `HOVER_SLICE` frames after the
  first, then back down; action frames run on from the first key, so the action ends on its
  first pose and loops.
- **Retarget**: `retarget.Source` per clip on the appended `UAL_Rig` (mapped like any source,
  the `unreal` scheme), `Rig.bases_world` on the avatar, the shared writer. Action
  `UAL <animation> (<armature>)`, custom properties `fab_bundled` (animation) and
  `fab_armature`; fake user, manual frame range, not cyclic, not assigned. Made again in
  place (`find_bundled_action`), so picks survive.
- **Operator** `factorio_avatar_baker.use_bundled_clips` (greyed without the file or an
  armature): `use_bundled_clips(scene, armature)` appends the bundle
  (`bpy.data.libraries.load`, append), makes every recipe's action, removes what it appended
  (objects, armature, actions, the library record), then picks each action where the pick is
  empty or already a bundled action; a clip of the user's own stays (reported). Undoable.
- **Building it** (`write_bundle(path, armature, {clip: action})`): copies of the armature
  (no animation, parent or constraints) and the actions, written with
  `bpy.data.libraries.write(compress=True)`. `scripts/build_bundled_clips.py` imports the
  pack (FBX or glTF files or folders), finds the rig with `bone_map.pick_armature` and each
  clip by name (`bundle.match_clips`: case, `_`, `-`, spaces and `Armature|` prefixes
  ignored; `_RM` root-motion twins never match; a file with one clip goes by its file name),
  checks every clip retargets, and writes the file.

Checked in `tests/blender/bundled_clips_check.py` (synthetic Quaternius-named pack, one
FBX per clip, through the build script; 361 KB; onto a VRoid-named and an MMD-named avatar:
picks, the user's own idle kept, nothing left behind, gun-run legs equal the run's and its
right arm forward, jump and hover arms forward, the hover loops, a second use rewrites in
place, Preview Pose plays a pick) and `tests/test_bundle.py` (no Blender). *Unverified until
the real pack is built (`needs-local`):* the pack's file and action names, its size, how the
layered clips look on a real avatar.

## The action per animation (`props.py`)

`Scene.factorio_avatar_baker_actions`: a property group with one `Action` pointer per name
in `poses.ACTION_ANIMATIONS` (idle, idle_with_gun, running, running_with_gun,
mining_with_tool, take_off, landing, idle_with_gun_in_air). Empty = built-in. One setting
per animation name for all tiers; the flipped shadow follows `running_with_gun`.
`action_for(scene, armature, tier, animation)` → the pick, else the built-in for the scene's
gun hold (made if missing). The group also holds `gun_hold` (`pistol` | `rifle`). Read by attribute (5.0+ hides registered properties from `id["…"]`).

Operators `make_builtin_poses`, `import_clips` and `use_bundled_clips` (above) make actions;
the last also picks them. `factorio_avatar_baker.make_builtin_poses`: makes every built-in action for the
scene's armature (`Scene.factorio_avatar_baker_armature`) with the scene's gun hold. The panel shows one dropdown per
setting and previews it with the timeline set to the action's range ([ui.md](ui.md)).

## The file's own pose

Any action can be picked, and it may key fewer or other channels than the built-ins (a tail,
a scale). So every animation starts from the file's own pose ([decision 0029](decisions/0029-remembered-file-pose.md)):

- `POSE_CHANNELS`: `location`, `rotation_quaternion`, `rotation_euler`,
  `rotation_axis_angle`, `scale` of every pose bone.
- `keyed_channels(action)` → `{(bone, channel, index)}` it keys (`action_fcurves` walks
  layers → strips → channelbags; `bone_channel(data_path)` parses a pose-bone path).
- `file_pose(armature)` → `{bone: {channel: [values]}}`: the current values, except where
  the armature's assigned action (left by Preview Pose or a render) keys a channel and the
  channel still shows the action's value: there the value remembered in the armature
  object's custom property `fab_file_pose` (the current one if none). "The action's value"
  = its F-curves evaluated at the frame (with subframe) of any scene using the
  armature (each may have posed it last), within `HAND_EDIT_TOLERANCE`, all indices of the channel together (a quaternion
  is never half remembered). A keyed channel that differs was set by hand: its current value
  counts ([decision 0034](decisions/0034-hand-edits-beat-remembered-pose.md)). Reads only.
- `remember_file_pose(armature)` stores `file_pose` in `fab_file_pose` without moving a
  bone. A `save_pre` handler (`ui/operators.py`) calls it on each scene's armature with an
  action assigned: loading a file plays that action over the saved values, so a hand edit
  must be in the remembered pose before the file is written.
- `restore_file_pose(armature)` sets every channel to `file_pose` and remembers it in
  `fab_file_pose` (saved with the file, so render workers that load the file Preview Pose
  saved get the same pose). `render/passes.posed` calls it before each frame.

Edits made in Pose mode count at once, also on a channel the assigned action keys (the
owner turns the tail Preview Pose's tail clip keys): posing another animation, the
fingerprint and Ctrl+S then reopening all use the edit. Playing the preview to another frame
is not an edit. An edit that is scrubbed over before anything poses or saves is lost, as
Blender overwrites it. A file saved before the remembered pose existed with an action
assigned has none: the values saved for that action's channels count.

## Limits

- Bones with `use_inherit_rotation` off or non-default inherit-scale aren't handled
  (the basis maths assumes full inheritance).
- No foot planting or IK: feet slide a little in the built-in run; built-ins are a first
  render, clips are the better look. Clips copy rotations, not lengths: a thigh/shin ratio
  far from the clip's slides a planted foot a little.
- The FBX importer takes the source rest pose from the file's bind pose (a skinned mesh).
  A file without one may import with its first frame as rest; the retarget then treats that
  frame as T-pose. Mixamo "With Skin" downloads are safe; "Without Skin" is unchecked.
- Animation on the source armature *object* (not its bones) is ignored.
- A source mapped by shape has the topology fallback's limits
  ([0018](decisions/0018-topology-fallback.md)); a clip has no mapping UI, so a wrong shape
  map shows only in the result.
- Gun and pickaxe placement in the hand is render's job (M1-12).
- The rifle hold uses the same gun prop as the pistol (a short gun); the left hand is on
  its barrel. On an avatar with other arm/shoulder proportions the left palm may miss the
  barrel by a few centimetres (*unverified, needs-local*). Checked in
  `tests/blender/rifle_hold_check.py`: rifle palm within 5 cm of the barrel box and ahead
  of the right fist at every sample of every gun animation; pistol palm over 20 cm away.
