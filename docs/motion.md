# Motion: built-in poses, clips and the action per animation

`motion/poses.py` (no bpy), `motion/actions.py`, `motion/retarget.py`, `motion/props.py`,
`motion/operators.py`. Intent: `design/features/animations.md`. Approach:
[decision 0013](decisions/0013-builtin-poses-and-action-setting.md) (poses),
[0006](decisions/0006-world-space-retarget.md) and [0017](decisions/0017-clip-import.md) (clips).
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
| `idle_with_gun` | yes | one-handed pistol hold (design): right forearm level and forward (gun hand), left arm hanging relaxed, breathing |
| `running` | yes | jog in place: left leg forward at t = 0.25, arms against legs, hips bob twice per loop |
| `running_with_gun` | yes | `running` legs + gun arms; also plays the flipped shadow |
| `mining_with_tool` | yes | two-handed overhead swing; hits exactly at the particle frames |
| `mining_with_tool@mech` | yes | same, two hits in 27 frames (mech particle frames 10, 25) |
| `take_off` | once | gun idle → crouch → push → hover |
| `landing` | once | hover → touch down → crouch → gun idle |
| `idle_with_gun_in_air` | yes | hover: hips `HOVER_LIFT` = 0.6 leg lengths up, legs hanging, toes down, bob |

- `builtin_key(tier, animation)`: the animation's name, or `<name>@<tier>` when an earlier
  tier has the same animation with other frames/loop/particle frames. The flipped shadow
  maps to `running_with_gun` (`SHARED`).
- `builtins()` → `{key: Builtin}`. A `Builtin`'s range is `(1, 1 + frames)` for a loop (end
  = start pose) and `(1, frames)` once; one key per whole frame, so
  `animation_sample_times` lands on keys. Mining hit phase = `(particle frame − 1) / frames`.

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
  (`matrix_basis` when the action is made), and mapped bones below them follow it.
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
- `make_builtin_actions(armature)` (re)makes all; old ones are removed, not duplicated.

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

## The action per animation (`props.py`)

`Scene.factorio_avatar_baker_actions`: a property group with one `Action` pointer per name
in `poses.ACTION_ANIMATIONS` (idle, idle_with_gun, running, running_with_gun,
mining_with_tool, take_off, landing, idle_with_gun_in_air). Empty = built-in. One setting
per animation name for all tiers; the flipped shadow follows `running_with_gun`.
`action_for(scene, armature, tier, animation)` → the pick, else the built-in (made if
missing). Read by attribute (5.0+ hides registered properties from `id["…"]`).

Operator `factorio_avatar_baker.make_builtin_poses`: makes every built-in action for the
scene's armature (`Scene.factorio_avatar_baker_armature`). The panel shows one dropdown per
setting and previews it with the timeline set to the action's range ([ui.md](ui.md)).

## The file's own pose

Any action can be picked, and it may key fewer or other channels than the built-ins (a tail,
a scale). So every animation starts from the file's own pose ([decision 0028](decisions/0028-remembered-file-pose.md)):

- `POSE_CHANNELS`: `location`, `rotation_quaternion`, `rotation_euler`,
  `rotation_axis_angle`, `scale` of every pose bone.
- `keyed_channels(action)` → `{(bone, channel, index)}` it keys (`action_fcurves` walks
  layers → strips → channelbags; `bone_channel(data_path)` parses a pose-bone path).
- `file_pose(armature)` → `{bone: {channel: [values]}}`: the current values, except where
  the armature's assigned action (left by Preview Pose or a render) keys a channel: there
  the value remembered in the armature object's custom property `fab_file_pose` (the
  current one if none). Reads only.
- `restore_file_pose(armature)` sets every channel to `file_pose` and remembers it in
  `fab_file_pose` (saved with the file, so render workers that load the file Preview Pose
  saved get the same pose). `render/passes.posed` calls it before each frame.

Edits made in Pose mode on a channel the assigned action doesn't key (the tail) count at
once; one the assigned action keys is overwritten by it anyway and doesn't change the
remembered pose. A file saved before this existed with an action assigned has no remembered
pose: the values saved for that action's channels count.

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
