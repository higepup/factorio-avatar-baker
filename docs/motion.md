# Motion: built-in poses and the action per animation

`motion/poses.py` (no bpy), `motion/actions.py`, `motion/props.py`, `motion/operators.py`.
Intent: `design/features/animations.md`. Approach: [decision 0013](decisions/0013-builtin-poses-and-action-setting.md).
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

`Rig(armature)` reads the stored bone map (`rig/bone_map.valid_map`; `PoseError` if a
required bone is missing) and the rest pose:

- `C` (character frame in armature space): up = hips → head, right = right upper leg −
  left upper leg (made orthogonal), forward = up × right. Facing is detected, never assumed.
- `align`: upper/lower arm and leg turned from their rest direction (head → next joint's
  head) to straight down; hand, fingers, foot, toes inherit the segment's turn.
- Target rotation in armature space `C·W·C⁻¹ · align · rest`; position from the parent
  chain (+ `C·offset·leg length` on hips). Walking from the roots,
  `basis = (posed parent · parent rest⁻¹ · rest)⁻¹ · target`: no depsgraph updates.
- Unmapped bones (tail, ears, hair, twist) are **not keyed**: they keep the file's own pose
  (`matrix_basis` when the action is made), and mapped bones below them follow it.
- Keys: rotation in the bone's own `rotation_mode` (quaternion with sign continuity,
  axis-angle, or Euler made compatible); location only on bones that aren't connected.
  Linear interpolation.
- Written through the layered API, never `action.fcurves`: `action.slots.new('OBJECT', …)`,
  `action.layers.new` → `strips.new(type='KEYFRAME')` → `strip.channelbag(slot, ensure=True)`
  → `fcurves.new(path, index=)`, groups via `channelbag.groups.new` (works on 4.5 and 5.x).
- The action: name `FAB <key> (<armature>)`, custom properties `fab_builtin` (key) and
  `fab_armature` (armature data name) for lookup, fake user, manual frame range, cyclic flag
  for loops. Not assigned; `assign_action(armature, action)` assigns and picks a slot.
- `make_builtin_actions(armature)` (re)makes all; old ones are removed, not duplicated.

## The action per animation (`props.py`)

`Scene.factorio_avatar_baker_actions`: a property group with one `Action` pointer per name
in `poses.ACTION_ANIMATIONS` (idle, idle_with_gun, running, running_with_gun,
mining_with_tool, take_off, landing, idle_with_gun_in_air). Empty = built-in. One setting
per animation name for all tiers; the flipped shadow follows `running_with_gun`.
`action_for(scene, armature, tier, animation)` → the pick, else the built-in (made if
missing). Read by attribute (5.0+ hides registered properties from `id["…"]`).

Operator `factorio_avatar_baker.make_builtin_poses`: makes every built-in action for the
scene's armature (`Scene.factorio_avatar_baker_armature`).

## Limits

- Bones with `use_inherit_rotation` off or non-default inherit-scale aren't handled
  (the basis maths assumes full inheritance).
- No foot planting or IK: feet slide a little in the run; built-ins are a first render,
  clips are the better look.
- Gun and pickaxe placement in the hand is render's job (M1-12).
