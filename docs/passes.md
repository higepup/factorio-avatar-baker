# Colour and shadow passes

`render/passes.py`: one (tier, animation, direction, frame) → its frame PNGs at
`contract.animations.frame_path` ([contract.md](contract.md#frame-files)). Uses the scene
of `render/scene.py` ([render-scene.md](render-scene.md)), the looks of `render/look.py`
([outfits.md](outfits.md)) and the actions of `motion/actions.py` ([motion.md](motion.md)).
Why this way: [decision 0016](decisions/0016-render-passes.md). Pure helpers have no bpy;
the rest imports `bpy` inside functions.

## API

| Function | Does |
|---|---|
| `render_frame(scene, frame_dir, tier, animation, direction, frame, engine_id="CYCLES")` | `setup`, `posed`, then `render_layer` for each of the animation's layers; returns `{layer: path}` |
| `setup(scene, engine_id)` | Engine, material look (`toon.sync`, [toon.md](toon.md)), transparent film, 8-bit RGBA PNG, no file extension added, `Standard` view (no look, exposure 0, gamma 1, no curves), no dither, camera framed on `full_box()`. Idempotent; stays set |
| `posed(scene, tier, animation, direction, frame)` | Context manager: look, prop, file's pose, action, time, heading (below); the armature's transform is put back on exit |
| `render_layer(scene, layer, box, path, engine_id)` | Border = `box`, cropped to the border; renders to `<path>.tmp`, checks the size is exactly the box, then renames |
| `avatar_objects(scene)` | What renders as the avatar: every render-visible object but the scene's own camera, sun and catcher (props included); the shadow pass and the fit check ([fit.md](fit.md)) use it |
| `heading_deg`, `turn_z`, `frame_time`, `shadow_frame`, `engine` | Pure helpers, tested without Blender |

Needs `render.scene.build(scene)` and the scene's armature with a bone map (`PassError`
otherwise).

## Posing (`posed`)

1. `look.apply(scene, tier)`: the tier's outfit (else No armor's; nothing saved: unchanged).
2. `scene.show_prop(scene, animation.prop)`.
3. `restore_file_pose(armature)` ([motion.md](motion.md#the-files-own-pose)): every pose
   channel goes back to the file's own pose, so a channel the action doesn't key (a tail, a
   scale) shows the file's pose, never what the animation posed before it left, whatever the
   render order or worker split. Before `action_for`, so a built-in made now reads the
   file's pose of the unmapped bones. A tail turned by hand after Preview Pose, while the
   preview's action (which keys the tail) is still assigned, counts as the file's pose
   (`tests/blender/preview_edit_check.py`).
4. `action_for(scene, armature, tier, animation)` assigned; the scene goes to
   `animation_sample_times(action.frame_range, animation)[frame]` (`frame_set` with subframe).
5. The armature object is turned about the world Z axis through the anchor so the
   character's forward (`Rig(armature).frame`, detected from the rest pose) faces
   `direction_angle` (clockwise from north = +Y). The avatar must stand on the anchor; meshes
   follow through parenting or the armature modifier, unparented static meshes don't.
6. `flipped_shadow_running_with_gun`: additionally mirrored left-right (world X), so the
   armature has a negative scale for that render.

Look, prop, action, pose and scene frame stay set afterwards (the next frame sets them
again).

## Passes (Cycles)

| Layer | Settings | Output |
|---|---|---|
| `main` (colour) | 16 samples, denoise (OpenImageDenoise when the build has it), the scene's own bounces; shadow catcher `hide_render` | RGBA as Blender writes it (straight alpha) |
| `shadow` | 4 samples, 0 bounces, no denoise; catcher shown; every rendered avatar object (props included) `visible_camera = False`, so it still casts shadows | Read back, written black with alpha = catcher alpha |

Shadow frames are not cleaned here (`output/sheets.clean_shadow` does that when packing,
[sheets.md](sheets.md#shadow-frames)). Each pass restores the values it changed (samples,
denoise, bounces, catcher visibility, camera visibility).

## Engines

`Engine` subclasses in `ENGINES` give `setup`, a `colour` and a `shadow` context manager,
and `shadow_alpha(rgba)`. Only `Cycles` exists. An EEVEE engine would try
`BLENDER_EEVEE` then `BLENDER_EEVEE_NEXT`, show the catcher as white ground in its shadow
pass and return `255 − brightness` as alpha ([blender-platform.md](blender-platform.md#eevee-vs-cycles)).

## Size

The camera stays framed on `full_box()`; `set_border` + `use_crop_to_border = True` gives
exactly the crop-box size on 4.5, 5.0 and 5.1 (box edges are whole pixels of the full
frame), and the crop lines up with the full frame. `render_layer` still checks the size.

*Unverified:* speed and look on real avatars, the flipped shadow and heading in Factorio,
GPU devices (`needs-local`).

Check: `tests/blender/passes_check.py` (headless, renders frames),
`tests/blender/pose_reset_check.py` (a tail keyed by one animation's action, not by the
next: file's pose in either order and after save and reopen), `tests/test_passes.py` (no Blender).
