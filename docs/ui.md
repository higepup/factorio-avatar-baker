# Panel (N panel → Factorio)

`ui/panel.py` (drawing only), `ui/operators.py`, `ui/props.py`, `ui/preview.py` (pure, no
bpy). Intent: `design/features/import-and-map.md`, `outfits.md`, `animations.md`. Why this
way: [decision 0021](decisions/0021-panel-preview-timeline.md).

## Layout

3D view sidebar, tab **Factorio** (`bl_category`), a parent panel and sub-panels:

| Panel | Shows | Operators |
|---|---|---|
| Factorio Avatar Baker | working copy or original | `make_factorio_copy` (rig) |
| Avatar | armature field (`Scene.factorio_avatar_baker_armature`), missing required bones | `find_textures`, `map_bones` (rig) |
| Outfits | one row per contract tier, a tick when saved | `save_outfit`, `load_outfit` (ui); Load is greyed when neither the tier nor No armor is saved |
| Animations | one Action dropdown per `motion.poses.ACTION_ANIMATIONS` (`Scene.factorio_avatar_baker_actions`; empty = built-in) | `make_builtin_poses`, `import_clips` (motion) |
| Preview | tier, animation, facing, frame | `preview_pose` (ui) |

All ids are under `factorio_avatar_baker.`. The panel draws the rig and motion operators;
it never re-implements them.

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

## Settings (`ui/props.py`)

`Scene.factorio_avatar_baker_preview`: `tier` (contract tiers), `animation` (the tier's
animations without the flipped shadow; dynamic enum, numbered by
`preview.all_preview_animations()` so a pick survives a tier switch when both tiers have
it; `props.animation_of` falls back to the tier's first), `facing` (8 compass points,
default south = towards the camera), `frame` (0-based).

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

Check: `tests/blender/panel_check.py` (headless: draws each panel into a recording layout,
checks every button's operator and field exist, runs Map Bones, built-in poses, Save/Load
and Preview, plays the timeline frame by frame), `tests/test_ui_preview.py` (no Blender).

*Unverified (`needs-local`):* drawing in a real sidebar, file dialogs of Find Textures and
Import Clips, camera view and Space playback on 4.5 and 5.1 with a real avatar.
