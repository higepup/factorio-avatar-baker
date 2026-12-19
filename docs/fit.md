# Crop-box fit check

`render/fit.py`: does the posed avatar stay inside each animation's crop boxes
([contract.md](contract.md#crop-boxes))? Long parts (a tail, ears, hair) that stick out are
cut off the sprite without a word, so the check warns. **Warning only**: nothing here greys
or stops Render. Why this way: [decision 0032](decisions/0032-crop-fit-check.md). Panel side:
[ui.md](ui.md#crop-box-fit).

## API

| Function | Does |
|---|---|
| `check(scene, tier_ids=None)` | `FitIssue`s of every tier (or `tier_ids`), animation, layer and direction; empty = everything fits. Puts the scene back |
| `summary(issues)` | One line per animation and layer, worst first: `Tail sticks out of idle by up to 11 px (north)` |
| `scene_points(scene, depsgraph=None)` | `Points`: world positions of the evaluated vertices of the objects that render as the avatar, and which object/vertex each is |
| `current_overflow(scene, box, layer)` | `(Overflow, crossings)` of the avatar as posed now (the overlay) |
| `project_points`, `shadow_pixels`, `layer_pixels`, `ground_point`, `turned`, `overflow`, `worst_index`, `crossings`, `edge_segments`, `direction_label`, `sample_frames`, `worst_per_direction` | Pure maths, tested without Blender (`tests/test_fit.py`) |

`FitIssue(tier, animation, layer, direction, directions, frame, pixels, side, part)`: the
worst overflow of one tier, animation, layer and direction over the sample frames; `part` is
the vertex group with the largest weight on the vertex farthest out (named after its bone,
e.g. `Tail`), else the object's name.

## How `check` works

1. For each tier and animation: the action (`motion.actions.action_for`) and
   `SAMPLE_FRAMES` (6) sprite frames spread over it, first and last included.
2. Each sample is posed with `render.passes.posed(scene, tier, animation, 0, frame)` (the
   tier's look, the prop, the action at the frame's sample time, facing north) and the
   evaluated meshes are read (`to_mesh`, after armature deformation and shape keys) from
   `passes.avatar_objects` of the outfit types (props included).
3. A heading is a turn of the whole armature about the anchor, so the direction-0 points
   are turned in numpy (`turned`, the same angle as `passes.turn_z`) for every direction.
   The flipped shadow is the mirror image: its points are cached unmirrored and mirrored
   again after the turn. One evaluation per (look, action, prop, time) serves every tier,
   direction and the flipped shadow.
4. Colour layer: `contract.camera.project`; shadow layer: `contract.camera.shadow_point`
   then `project`. Both are linear, so `fit.py` builds their matrices by calling them on unit
   vectors (no second copy of the camera maths) and projects whole arrays.
5. Overflow = pixels past each edge; under `TOLERANCE_PX` (0.5) is ignored.

Speed: objects over `MAX_POINTS` (50 000) vertices are read with a stride. The test rig
checks in about 0.3 s; a real avatar costs one depsgraph evaluation per unique sample
(roughly 60–70 for all tiers when the tiers share a look), so a few seconds (`needs-local`).

Put back afterwards: hide flags (viewport, render, eye) and shape key values of outfit
objects and props, the armature's action and slot, every pose bone's transform (a pose set
by hand in Pose mode included), the scene frame; `posed` puts the heading
back. Built-in actions that posing had to make are removed again: Render runs the check
after taking the source token, and a newly made built-in would change the token and
re-render that animation next time ([fingerprint.md](fingerprint.md)). So the check leaves
the token as it found it. Unmapped bones are never keyed, so their pose is never touched.

Check: `tests/blender/fit_check.py` (headless: the poses_check rig with a skinned tail
weighted to the unmapped `Tail` bone; a long tail is reported for idle, north, all ground
tiers, by the overflow Blender's own camera measures; a short tail reports nothing; state,
actions and source token put back; Check Fit fills the panel; Render's poll stays true; the overlay handler
registers and unregisters), `tests/test_fit.py` (no Blender).
