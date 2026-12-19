# Panel (N panel → Factorio)

`ui/panel.py` (drawing only), `ui/operators.py`, `ui/props.py`, `ui/preview.py`,
`ui/mapping.py` and `ui/render.py` (pure, no bpy), `ui/overlay.py` (the crop-box overlay). Intent: `design/features/import-and-map.md`,
`outfits.md`, `animations.md`. Why this way: [decision 0021](decisions/0021-panel-preview-timeline.md).

## Layout

3D view sidebar, tab **Factorio** (`bl_category`), a parent panel and sub-panels:

| Panel | Shows | Operators |
|---|---|---|
| Factorio Avatar Baker | working copy or original | `make_factorio_copy` (rig) |
| Avatar | add-on hints (only while the scene has no armature), armature field (`Scene.factorio_avatar_baker_armature`), missing-bones summary, digitigrade warning | `wm.url_open` (hint links), `find_textures`, `map_bones` (rig) |
| Bones | one row per required bone: green found, red missing, a dropdown each | `set_bone(humanoid_bone)` (ui) |
| Optional Bones (in Bones, closed) | the same rows for the optional bones (plain when unmapped) | `set_bone` |
| Outfits | one row per contract tier, a tick when saved | `save_outfit`, `load_outfit` (ui); Load is greyed when neither the tier nor No armor is saved |
| Animations | Use Bundled Clips with a link to the pack and the credit line, or "This build has no bundled clips" ([motion.md](motion.md#bundled-clips-bundlepy-bundledpy)); "Built-in gun hold" Pistol / Rifle buttons (`gun_hold` on `Scene.factorio_avatar_baker_actions`, default Pistol; [motion.md](motion.md#gun-hold)), then one Action dropdown per `motion.poses.ACTION_ANIMATIONS` (empty = built-in) | `make_builtin_poses`, `import_clips`, `use_bundled_clips` (motion), `wm.url_open` |
| Preview | tier, animation, facing, frame; Crop Boxes toggle, the fit hint, the last fit check (red box, one line per animation) | `preview_pose`, `check_fit` (ui) |
| Render | three groups split by separators. The mod: character, mod name, skin id, title, the resulting mod and skin id (or the name error), output folder. The sprites: Look (Original materials / Clean toon, expanded) and Outline (greyed unless Clean toon), engine (Cycles / EEVEE; greyed while a render runs), workers, Quality (Fast / Best) and Resolution (1× / 2×) as expanded rows, a red box when the resolution differs from the written mod's ("…the mod version goes up…") or a note that 2× takes about 3× as long; "N crop-box warning(s): see Preview" after a check that found some. The output: Render Everything, Render per tier, Write Mod and Export Zip (or a progress bar and Stop while busy), the last result | `render(tier)`, `stop_render`, `write_mod`, `export_zip` (ui) |

All ids are under `factorio_avatar_baker.`. The panel draws the rig and motion operators;
it never re-implements them.

## Bone mapping ([decision 0025](decisions/0025-bone-fix-operator.md))

`ui/mapping.py` (no bpy): `bone_rows(stored, armature bone names)` → `BoneRow(bone, label,
stored, state, required)`; state `found` (name stored and the bone exists), `missing`
(required: unmapped, or a stored name the armature no longer has, still shown as
"<name> (not in armature)"), `unmapped` (optional, same rule). Labels: `leftUpperArm` →
"Left upper arm". Icons: `COLORSET_03_VEC` (green), `COLORSET_01_VEC` (red, row `alert`),
`BLANK1`.

`set_bone(humanoid_bone, armature_bone)`: the row's button shows the stored name or "(none)";
clicking opens `invoke_search_popup` over the armature's bones plus "(none)" (`UNMAPPED`
identifier `__unmapped__`). `mapping.assign` builds the new map: "(none)" clears the entry; a
bone already used by another humanoid bone moves (that entry is cleared, the report says
"moved from ..."); stale entries elsewhere are kept. Stored with `bone_map.write_map`;
undoable; reports what is still missing. Greyed without a picked armature. Map Bones replaces
every fix.

Avatar panel extras:

- **Add-on hints**: while the scene has no armature, `mapping.importer_hints` lists the
  importers whose operator is missing (`import_scene.vrm` → VRM Add-on,
  `mmd_tools.import_model` → MMD Tools), each with a link to its extensions.blender.org page.
- **Missing summary**: "N required bone(s) missing: fix them below" (red box) or "All
  required bones mapped".
- **Digitigrade warning**: `detect.digitigrade_legs(armature, valid_map)`, cached for the
  last (armature data, bone count, map) so a redraw doesn't walk the skeleton again.

**Render disabled**: `render.poll` is false without a picked armature or while
`missing_required` lists a bone (`poll_message_set` names them), so every Render button is
greyed; `execute` still checks the same.

## Operators (`ui/operators.py`)

- `save_outfit(tier)` / `load_outfit(tier)`: `render.look.save` / `render.look.apply`.
  Load reports which tier's look it used (falls back to No armor); cancelled when nothing
  is saved. A stored look of another version is reported, not overwritten.
- `preview_pose`: reads `Scene.factorio_avatar_baker_preview` and
  1. refuses without an armature or with missing required bones;
  2. `render.scene.build` (camera, sun, catcher, props; idempotent);
  3. `render.passes.posed(scene, tier, animation, 0, frame)`: the tier's outfit, the
     animation's prop, its action (the pick, else the built-in, made if missing) at the
     sprite frame's sample time (frame past the end → last frame);
  4. turns the armature about the anchor to the facing's nearest sprite direction and
     **leaves it turned** (`face`);
  5. `set_timeline`: scene `frame_start`/`frame_end` = `preview_range(action.frame_range,
     loop)`, `use_preview_range` off, current frame kept inside;
  6. switches the 3D view it was pressed in to camera view (nothing headless).

  The action stays assigned (Space plays it). Turning a bone it keys (a tail) by hand still
  counts as the file's pose, and a `save_pre` handler registered with the operators stores
  that pose on the armature before each save ([motion.md](motion.md#the-files-own-pose)).

## Render

[Decision 0024](decisions/0024-panel-render-session.md). Intent:
`design/features/render.md`, `mod-output.md`.

`render(tier)` (`ALL` = every tier, else one tier; no undo push, which would mark the file
changed):

1. refuses while a session is busy, with invalid names (below), outside the working copy
   (decision 0007), without an armature or with missing required bones;
2. **saves when needed** (the render copy is made from the saved file): `file_changed()`
   (`bpy.data.is_dirty`) or no render scene yet → `render.scene.build`, then `save_mainfile`;
3. `fingerprint.unit_sources(scene)`: a content hash per tier and animation, not the file, so
   a save that changes nothing visible (Ctrl+S, Preview Pose, names) keeps every frame and
   only missing ones render (resume); a changed mesh, material, texture file, rig or render
   setting discards the selected units' frames, a changed outfit or action only its tier's
   or animation's ([fingerprint.md](fingerprint.md));
4. `start_render(frames_dir(copy, resolution), select_units(tiers), workers, ...,
   engine_id=engine, copy=True, quality=, resolution=)` with the panel's engine, quality
   and resolution (a switched engine or quality discards the units' frames: the stamp
   keys on them, [passes.md](passes.md#engines)): the workers
   open a stripped render copy, never the setup file, which stripping never changes
   ([render-copy.md](render-copy.md)). On `RenderBusy` it
   attaches to a render an earlier Blender session left running and follows it (no fit
   check then);
5. the crop-box fit check for the selected tiers, **in the background**
   ([decision 0035](decisions/0035-fit-check-off-the-ui-thread.md)):
   `render.fit_job.start` starts the fit checker on the render copy and returns at once
   (a result with the same key is reused without a child; `previous=ui.render.fit_job`: a
   check still running with the same key is followed, one with another key is ended first);
   `ui.render.follow_fit` clears the old lines. A failure to start is a warning; the render goes ahead either way;
6. hands the job to a `RenderSession` (`ui/render.py`) and registers the `_tick` timer
   (every 0.5 s, persistent across file loads; redraws the 3D views). The timer also polls
   the fit check (`ui.render.poll_fit`) and keeps going until both the session and the
   check have ended.

`RenderSession.tick()`: RENDERING polls the job (`progress.json`); `done` → PACKING runs
`output.export.export_mod(frames, <output>/<mod name>, spec)` in a thread (no Blender data
touched), so Blender stays usable; it ends DONE (message names the folder and version, and
says loudly when the Lua changed and the version went up), STOPPED (Render resumes) or
FAILED (the worker's error and its log file, or "making the render copy failed" and
`render-copy.log`, or the export error, e.g. a partly rendered
tier). The session lives in Python only, never in scene properties, so following a render
never marks the file changed. One session at a time (`render.busy()`).

`stop_render`: `job.stop()` (children stop after their current frame). `write_mod`: packs the
frames already there and writes the mod without rendering (a title change needs no render).

`export_zip` ([decision 0028](decisions/0028-deterministic-mod-zip.md)): Blender's export file
dialog (`ExportHelper`, `.zip`), defaulting to `<name>_<version>.zip` next to the working copy
(not in the output folder, which may be Factorio's mods folder, where a zip and a folder of
the same mod clash). Refused while a render or packing runs, with invalid names, or when the
mod folder has no `info.json` of that mod ("write the mod first"). Runs
`output.export.export_zip` on the mod folder as last written, in the main thread (a few MB of
sheets), and reports the zip and its `<name>_<version>` folder.

Rendering one tier repacks every tier from the frame folder (unrendered tiers get copies or
stand-ins, [sheets.md](sheets.md#unrendered-tiers)) and writes the mod at the version
`mod.release_version` keeps: same Lua, same version ([mod.md](mod.md#version)).

**Names** (`ui/render.py`): `derived_names("Nova")` → mod `nova-character`, skin id `nova`,
title `Nova character skin` (slug: ASCII lower-case letters and digits joined by `-`, accents
dropped, at most 39 characters). `mod_spec(character, mod_name, skin_id, title,
resolution=1)`: a blank
field takes the derived value; a name without Latin letters needs its own mod name and skin
id. `ModSpec` validates the rest; the panel shows the error or the resulting mod and skin id.

**Resolution warning** (`resolution_warning(mod_dir, resolution)`): the Lua `scale` of the
written `animations.lua` (`written_resolution`, cached by mtime and size, as the panel
redraws often) gives the resolution the mod was written at; when it differs from the picked
one, the panel shows lines saying the Lua changes and the version goes up. No mod written
yet (or a hand-edited file): no warning, as the first version is no bump. The done message
of the session says it again when it happens ([decision 0038](decisions/0038-quality-presets-and-resolution.md)).

**Folders**: frames in `<folder of the copy>/<copy stem>_frames/` (`frames_dir`), at 2× in
`<copy stem>_frames_2x/`, so 1× and 2× frames never mix and switching back finds the old
frames (each folder has its own lock, stamps and render copy); the mod in
`<output folder>/<mod name>/` (default output `//factorio_mods`, i.e. next to the copy).
Factorio accepts an unversioned mod folder name, so the folder survives version bumps.

**Progress text**: `312 / 1528 frames · 4 min left`; `format_eta`: estimating until the
first frame, seconds under a minute, minutes rounded up, then hours.

## Crop-box fit

[fit.md](fit.md), [decision 0032](decisions/0032-crop-fit-check.md). A warning only: Render's
poll never looks at it.

- **Check Fit** (`check_fit`, no undo push): builds the render scene if it isn't there (the
  props are part of the sprite), checks every tier and stores `fit.summary` in
  `ui.render.fit_lines` (Python state, cleared when a file loads with the rest below). The
  button (`invoke`) is modal: a window timer runs `render.fit.steps` in slices of
  `FIT_SLICE` (0.1 s, at least one depsgraph evaluation), so Blender keeps drawing;
  `ui.render.fit_progress` = `(done, total)` and the Preview panel says "Checking the fit:
  12 / 53 poses (Esc stops)", the status bar too. Esc closes the generator (the scene is put
  back) and cancels; so does `cancel` when Blender ends the modal itself (file load,
  window closed). Only view navigation events pass through (`_FIT_PASS`), and `TIMER`
  (every window timer has that type, so another operator's isn't swallowed); every other
  event is swallowed until it ends, since the scene is posed between slices and put back
  at the end, so an edit would be lost. Greyed while one runs. Starting it ends Render's
  background check (`ui.render.forget_fit`, also on file load). `execute` (scripts,
  headless, no window) runs the check in one go.
- Results: the Preview panel shows a red box with one line per animation, e.g. "Tail
  sticks out of idle by up to 11 px (north)", or "Fits every crop box"; the Render panel one
  line pointing to Preview. While Render's background check runs (step 5 above,
  `ui.render.fit_job`), Preview says "Checking the fit in the background..."; a failed one
  shows "Crop-box check failed: <error>" (`ui.render.fit_error`). A Check Fit drops a
  background check still running.
- **Crop Boxes** toggle (`WindowManager.factorio_avatar_baker_crop_overlay`, not saved, so
  it never marks the file changed): `ui/overlay.py`'s `POST_PIXEL` draw handler, added at
  register and removed at unregister, draws the preview animation's boxes (colour white,
  shadow grey) on the image plane of the 3D view, only while it looks through the Factorio
  camera. Edges turn red where the evaluated meshes, as posed now, cross them
  (`fit.crossings`, `fit.edge_segments`). Points on the box map to the view through
  `fit.ground_point` and `location_3d_to_region_2d`.
- **Fixing it: pose the unmapped bones.** Bones the humanoid map doesn't cover (tail, ears,
  hair) are never keyed by clips or built-in poses (motion only writes mapped bones), so a
  pose the user gives them in Pose mode carries into every animation and every render.
  Preview Pose, turn the overlay on, pose the tail until no edge is red, Check Fit. The
  panel says this in three lines under the buttons.

## Settings (`ui/props.py`)

`Scene.factorio_avatar_baker_preview`: `tier` (contract tiers), `animation` (the tier's
animations without the flipped shadow; dynamic enum, numbered by
`preview.all_preview_animations()` so a pick survives a tier switch when both tiers have
it; `props.animation_of` falls back to the tier's first), `facing` (8 compass points,
default south = towards the camera), `frame` (0-based).

`Scene.factorio_avatar_baker_output`: `character_name`, `mod_name`, `skin_id`, `title` (blank
= derived), `output_dir` (`DIR_PATH`, default `//factorio_mods`), `look` (`original`
default, `clean_toon`) and `outline` (bool), `engine` (enum from
`passes.engine_choices()`, default Cycles), `workers` (default 2 for either engine: #32
measured the same scaling for both, [prototype-lessons.md](prototype-lessons.md#on-a-gpu-desktop-the-owners-test-avatar)),
`quality` (`FAST` default, `BEST`; [passes.md](passes.md#quality-presets), applies to
either engine), `resolution` (`"1"` default, `"2"`; `props.resolution_of` gives the int).
`look` and `outline` store nothing of their own: get/set read and write the scene's
`fab_material_look` / `fab_outline` ([toon.md](toon.md#setting)), which the workers read, and
the setter calls `toon.set_look`, so the materials switch at once. The outline choice is kept
while the look is Original. A switched look changes the source token and every frame with
it; back to Original gives the old token again, and setting Original again or the outline
under Original keeps it ([fingerprint.md](fingerprint.md)). The other fields: editing them marks
the file changed, so the next Render saves it, but they aren't in the
source token: the frames are kept. The engine is the exception through the stamp key, not
the token: switching it renders the units again. Write Mod rewrites the mod without starting a render.

## Timeline (`ui/preview.py`)

`preview_range(frame_range, loop)` → whole frames:

- start = floor of the range start (clamped to ≥ 0);
- once-only: end = ceil of the range end, so the last pose shows;
- loop: the frames before the end (the end repeats the start pose), so the wrap doesn't
  show the seam twice. Built-in 22-frame loop (1, 23) → 1–22; take-off (1, 16) → 1–16; a
  clip in its own frame numbers (0, 24) → 0–23.

Every sample time of every built-in falls inside its range, and the range has as many
frames as the animation (`tests/test_ui_preview.py`). Blender wraps playback from
`frame_end` to `frame_start`; a stale preview range would cut it short, so it is switched off.
`direction_for(heading, directions)` picks the nearest Factorio direction.

Checks: `tests/blender/render_panel_check.py` (headless end to end: the test rig as a
working copy with every mech frame but hover already rendered and stamped; Render on mech
resumes with two real child Blenders from the render copy (the setup file's bytes stay the
same, the copy is reused next time), the timer callback is run by hand, the mod's sheets
pass `check_sheets`; a second Render is refused, Stop stops; rendering the tier again keeps
info.json's version and every Lua byte; Write Mod after a title change too; Export Zip
gives a `<name>_<version>/` zip with the hover sheet, twice byte-identical; a file
with unsaved but invisible changes is saved and keeps its frames; a material change starts
them over). Headless `bpy.data.is_dirty` doesn't follow edits as the UI
does (Python writes push no undo step), so the check replaces `operators.file_changed`. `tests/test_ui_render.py` (no Blender: names, time
left, the session with fake workers and a fake export), `tests/test_export.py` (version kept
on re-export, bumped on a Lua change; a partly rendered tier writes nothing).
`tests/blender/fit_check.py` (headless: Check Fit's lines, `fit.steps` slices and cancel, Render enabled with a warning, the overlay handler; [fit.md](fit.md)). `tests/test_fit_job.py` (`poll_fit`, `follow_fit`: lines reach the panel only through the timer). `tests/blender/panel_check.py` (headless: draws each panel into a recording layout,
checks every button's operator and field exist, the "no bundled clips" note, the Look
default and switching it (toon materials on, outline, the scene properties, originals
back), the Quality / Resolution defaults and the
2× warning after a mod written at 1×, runs Map Bones, built-in poses, Save/Load
and Preview, plays the timeline frame by frame), `tests/test_ui_preview.py` (no Blender).
`tests/blender/mapping_ui_check.py` (headless: VRoid-named and MMD-named digitigrade rigs
mapped by Map Bones, then a cleared, a moved and a renamed (stale) bone fixed through
`set_bone`; row colours, add-on hints, the digitigrade warning, Render's poll at every step,
fixes kept after save and reopen; passes with `bpy` 4.5 and 5.1), `tests/test_ui_mapping.py`
(no Blender).

`tests/blender/bundled_clips_check.py` (headless: Use Bundled Clips, [motion.md](motion.md#bundled-clips-bundlepy-bundledpy)).

*Unverified (`needs-local`):* the Look row switching a real avatar's materials in the
viewport; Use Bundled Clips with the real bundle on a VRM and a PMX avatar, rendered and
exported to a zip that plays in Factorio; drawing in a real sidebar (row colours, the bone search
dropdown, greyed Render with its tooltip, hint links opening the browser), a real VRM and
PMX avatar mapped and fixed, file dialogs of Find Textures and Import Clips, camera view and Space playback on 4.5 and 5.1 with a real avatar; the progress
bar updating and Blender staying usable during a render and while packing; Export Zip's file
dialog; the crop-box overlay's lines and red stretches in a real camera view, and Check
Fit's time on a real avatar; a real avatar's mod, as a folder and as the exported zip,
loading and playing in Factorio 2.1 with skins-factored 1.4.0.
