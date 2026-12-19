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
| `render_frame(scene, frame_dir, tier, animation, direction, frame, engine_id="CYCLES", quality="FAST", resolution=1)` | `setup`, `posed`, then `render_layer` for each of the animation's layers; returns `{layer: path}` |
| `setup(scene, engine_id, resolution=1)` | Engine, material look (`toon.sync`, [toon.md](toon.md)), transparent film, 8-bit RGBA PNG, no file extension added, `Standard` view (no look, exposure 0, gamma 1, no curves), no dither, camera framed on `full_box()` at `resolution`. Idempotent; stays set |
| `posed(scene, tier, animation, direction, frame)` | Context manager: look, prop, file's pose, action, time, heading (below); the armature's transform is put back on exit |
| `render_layer(scene, layer, box, path, engine_id, quality="FAST", resolution=1)` | `box` is the contract's 1× box; border = `box.scaled(resolution)`, cropped to the border; the engine's `quality` preset; renders to `<path>.tmp`, checks the size is exactly the scaled box, then renames. Call `setup` with the same resolution first |
| `avatar_objects(scene)` | What renders as the avatar: every render-visible object but the scene's own camera, sun and catcher (props included); the shadow pass and the fit check ([fit.md](fit.md)) use it |
| `Preset`, `FAST`, `BEST`, `QUALITIES`, `DEFAULT_QUALITY`, `check_quality` | Quality presets (below) |
| `heading_deg`, `turn_z`, `frame_time`, `shadow_frame`, `engine`, `engine_choices`, `eevee_blender_id`, `srgb_to_linear`, `ground_sun_strength` | Pure helpers, tested without Blender |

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
| `main` (colour) | preset's colour samples (Fast 16, Best 64), denoise (OpenImageDenoise when the build has it), the scene's own bounces; shadow catcher `hide_render` | RGBA as Blender writes it (straight alpha) |
| `shadow` | preset's shadow samples (Fast 4, Best 16), 0 bounces, no denoise; catcher shown; every rendered avatar object (props included) `visible_camera = False`, so it still casts shadows | Read back, written black with alpha = catcher alpha |

Shadow frames are not cleaned here (`output/sheets.clean_shadow` does that when packing,
[sheets.md](sheets.md#shadow-frames)). Each pass restores the values it changed (samples,
denoise, bounces, catcher visibility, camera visibility).

## Passes (EEVEE)

`engine_id="EEVEE"`. Engine id from `eevee_blender_id(bpy.app.version)`:
`BLENDER_EEVEE_NEXT` on 4.x, `BLENDER_EEVEE` on 5.x.

| Layer | Settings | Output |
|---|---|---|
| `main` | preset's colour samples (`taa_render_samples`; Fast 16, Best 64); catcher `hide_render` | RGBA as written |
| `shadow` | preset's shadow samples (Fast 4, Best 16), no raytracing; `scene.world = None` (sun only); catcher shown with the own material "Factorio Shadow Ground" (white Diffuse BSDF, no specular) in place of its own; sun strength `ground_sun_strength(sin elevation)` = π / sin(e), so open ground is linear 1.0; avatar objects `visible_camera = False` | alpha = (1 − linear brightness) × film alpha, written black like Cycles |

The brightness is sRGB-decoded first (the `Standard` view encodes it), so alpha is linear like
the Cycles catcher's: a ground at half light gives alpha 128 in both. Pixels off the plane
(film alpha 0) give alpha 0. World light is left out, so a scene world that lights the
avatar does not soften the EEVEE shadow; in Cycles it does. On the test rig the two shadows
overlap with IoU 0.88 (`tests/blender/eevee_check.py`). Everything changed is put back.

## Engines

`Engine` subclasses in `ENGINES` (`CYCLES`, `EEVEE`) give `setup`, a `colour` and a `shadow`
context manager, `shadow_alpha(rgba)`, and a `label` and `description` for the panel.
`DEFAULT_ENGINE` is Cycles (design/features/render.md: equal speed on the owner's machine,
Cycles keeps the look and needs no GPU); EEVEE is an option. `engine_choices()` gives the
panel's dropdown items `(id, label, description, number)`, numbered by place in `ENGINES`, so
a pick saved in a .blend keeps its engine: add new engines at the end.

The engine reaches the frames as `start_render(..., engine_id=)` → `job.json` `engine` →
each worker's `passes.setup` / `render_layer` ([workers.md](workers.md)). It is in every
unit's stamp key (`unit_key`), so switching engine renders the units again, and switching
back does too (the stamp keeps one key per direction). It is not in the source token or the
render copy's key: the copy is reused. The panel's setting: [ui.md](ui.md#render).
Timings: [prototype-lessons.md](prototype-lessons.md#eevee-vs-cycles-this-repo).

## Quality presets

`Engine.PRESETS` maps a quality to a `Preset(colour_samples, shadow_samples)`; `colour(scene,
quality)` and `shadow(scene, quality)` apply it. Why these values: [decision 0038](decisions/0038-quality-presets-and-resolution.md).

| Quality | Cycles colour / shadow | EEVEE colour / shadow |
|---|---|---|
| `FAST` (default) | 16 / 4 | 16 / 4 |
| `BEST` | 64 / 16 | 64 / 16 |

Fast is exactly what every render used before presets, so its stamps are unchanged
([workers.md](workers.md#stamps-stale-frames)). Nothing but samples differs: bounces, denoise
and raytracing are the same at both qualities.

## Resolution

`resolution` (`contract.camera.RESOLUTIONS`, 1 or 2) multiplies every pixel size: `setup`
frames the camera on `full_box().scaled(resolution)` with `pixels_per_metre(resolution)`
(same ortho scale and shifts, twice the render size), and `render_layer` renders
`box.scaled(resolution)`. The border fractions are the same at both resolutions. A 2× frame,
averaged over 2×2 blocks, matches the 1× frame's alpha (`passes_check.py`: mean difference
under 2 of 255 on the test rig).

## Size

The camera stays framed on `full_box()`; `set_border` + `use_crop_to_border = True` gives
exactly the crop-box size on 4.5, 5.0 and 5.1 (box edges are whole pixels of the full
frame), and the crop lines up with the full frame. `render_layer` still checks the size.

Speed and look of both engines on a real avatar and a desktop GPU:
[prototype-lessons.md](prototype-lessons.md#on-a-gpu-desktop-the-owners-test-avatar). On it
the EEVEE umbra is fully opaque where the Cycles one is ~64 % (world fill light).
*Unverified:* the flipped shadow and heading in Factorio, EEVEE on a Linux GPU.

Checks: `tests/blender/passes_check.py` (Cycles, renders frames, and one at 2× Best), `eevee_check.py` (EEVEE,
prints SKIPPED without libEGL on Linux; also compares with a Cycles shadow),
`engine_check.py` (real worker children render mech idle_with_gun_in_air with each engine:
every frame at its box size, the packed sheets of both engines the same files and sizes,
the other engine's frames discarded; SKIPPED without libEGL; EEVEE on llvmpipe takes about
5 min there), `tests/test_passes.py` and `tests/test_workers.py` (no Blender: dropdown
items, engine in `job.json` and the stamp, an unknown engine refused before the lock),
`tests/blender/pose_reset_check.py` (a tail keyed by one animation's action, not by the
next: file's pose in either order and after save and reopen), `tests/test_passes.py` (no Blender).
Benchmark: `scripts/bench_engines.py` ([dev.md](dev.md#benchmark)).
