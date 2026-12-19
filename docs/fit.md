# Crop-box fit check

`render/fit.py`: does the posed avatar stay inside each animation's crop boxes
([contract.md](contract.md#crop-boxes))? Long parts (a tail, ears, hair) that stick out are
cut off the sprite without a word, so the check warns. **Warning only**: nothing here greys
or stops Render. Why this way: [decision 0032](decisions/0032-crop-fit-check.md); off the UI
thread: [decision 0033](decisions/0033-fit-check-off-the-ui-thread.md). Panel side:
[ui.md](ui.md#crop-box-fit).

## API

| Function | Does |
|---|---|
| `check(scene, tier_ids=None)` | `FitIssue`s of every tier (or `tier_ids`), animation, layer and direction; empty = everything fits. Puts the scene back |
| `steps(scene, tier_ids=None)` | The same check as a generator: yields `(done, total)` after each depsgraph evaluation, returns the issues (`StopIteration.value`). Puts the scene back when it ends, fails or is closed (`close()` = cancel). `check` runs it to the end |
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
checks in about 0.3 s (53 evaluations); a real avatar costs one depsgraph evaluation per
unique sample (roughly 60–70 for all tiers when the tiers share a look): 25–29 s on a
~150 MB avatar with 50 objects. So the check never runs in one go on the UI thread:

- **Check Fit** runs `steps` in 0.1 s slices of a modal timer ([ui.md](ui.md#crop-box-fit)).
- **Render** starts a background Blender, the fit checker (below).

## Render's check in the background (`render/fit_job.py`)

The panel's Render calls `fit_job.start(frame_dir, job, source, tiers, blend=, scene=)` right
after `workers.start_render` and returns. The child, `child_command(binary, package, opens,
[fit.json, "fit"])` (`workers.main` dispatches on `"fit"`), waits for the render copy like a
worker (`workers.wait_for_copy`: heartbeat, `stop` honoured), opens it and runs
`fit.steps(scene, tiers)` to the end (`blender_checker`), looking at the render's `stop` file
after each step. Without a render copy in the job (nothing left to
render) it opens the saved setup file instead. So Render checks what the workers render.

`fit.json` in the frame folder is request and result: the parent writes `running` with
`key`, `tiers`, `scene`, `render_copy`; the child adds `pid` and `beat`, then `done` with
`lines`, `failed` with `error`, or `stopped`. Its log is `fit.log`. The key
(`fit_key`) hashes `FIT_VERSION`, the render copy's key (`workers.copy_tokens`, every unit's
source token) and the sorted tiers: a `done` result with the same key is reused and no child
starts. Bump `FIT_VERSION` when the check reports differently for the same avatar. A child
that finds another key in the file (a newer check took it over) stops writing.

`FitJob.poll()` reads the file: `done` → `lines`; `failed`/`stopped` → `error`; a child that
exited without a final state is `failed`. The panel's timer polls it (`ui.render.poll_fit`).
The checker is not part of the render's lock or progress: it never fails or holds a render.
It doesn't outlive a stopped render: Stop (and Stop with kill) writes the `stop` file, and
the checker ends `stopped` while it waits for the copy or within one step of the check.
`start(..., previous=)` takes the check the panel follows: same key and child alive → that
one is followed (no second child); otherwise its child is terminated first, so two checkers
never write `fit.json` at once. `ui.render.forget_fit` (file load, Check Fit) ends it too.

Put back afterwards: hide flags (viewport, render, eye) and shape key values of outfit
objects and props, the armature's action and slot, every pose bone's transform (a pose set
by hand in Pose mode included), the scene frame; `posed` puts the heading
back. Built-in actions that posing had to make are removed again: a newly made built-in
would change the source token, and the next Render would re-render that animation
([fingerprint.md](fingerprint.md)). So the check leaves the token as it found it. Unmapped bones are never keyed, so their pose is never touched.

Check: `tests/test_fit_job.py` (fake children, no Blender: `start` returns while the result
doesn't exist yet and the panel shows it only via `poll_fit`; reuse by key, a new key for
other tiers or token; setup file without a copy; failure, failed copy, killed checker, stop
before the copy and during the check; a running check followed or ended by the next start;
a newer check taking the file over; default command lines).
`tests/blender/fit_check.py` (headless: `steps` gives the same issues as `check`, one step
per evaluation, and closing it halfway puts the scene back; the poses_check rig with a
skinned tail weighted to the unmapped `Tail` bone; a long tail is reported for idle, north,
all ground tiers, by the overflow Blender's own camera measures; a short tail reports
nothing; state, actions and source token put back; Check Fit fills the panel; Render's poll
stays true; the overlay handler registers and unregisters),
`tests/blender/render_panel_check.py` (Render returns in about 0.1 s while the fit checker
still waits behind a gate the test opens afterwards; the timer then shows the lines
`fit.check` gives in the session; the next Render reuses them), `tests/test_fit.py` (no
Blender).

*Unverified (needs-local):* the modal Check Fit in Blender's UI (progress line, Esc, the
viewport while it runs); Render's start time and the background check's duration and RAM on
a real avatar.
