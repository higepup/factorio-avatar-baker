# Architecture (planned)

The skeleton exists (manifest, `__init__.py`, subpackages, smoke tests), plus
`contract/` (`animations.py`, `camera.py`, `humanoid.py`, `layout.py`; [contract.md](contract.md)), `output/png.py` ([png.md](png.md)), `output/sheets.py` ([sheets.md](sheets.md)), the mod writer `output/mod.py` ([mod.md](mod.md)), the working copy
(`rig/working_copy.py`, `rig/operators.py`), the armature pick and stored bone map with the
known Mixamo/CATS/prototype names (`rig/bone_map.py`, `rig/props.py`), name detection by
normalised naming schemes, the VRM add-on's map first and the topology fallback (`rig/detect.py`,
`rig/vrm_addon.py`, `rig/topology.py`;
[bone-mapping.md](bone-mapping.md)), the texture finder (`rig/textures.py`; [textures.md](textures.md)),
outfits per tier in `render/look.py` ([outfits.md](outfits.md)), the render scene in
`render/scene.py` ([render-scene.md](render-scene.md)), the colour and shadow passes in
`render/passes.py` ([passes.md](passes.md)), the crop-box fit check in `render/fit.py`
([fit.md](fit.md)), the material look in `render/toon.py`
([toon.md](toon.md)), the background workers in
`render/workers.py` ([workers.md](workers.md)), the stripped render copy they open in
`render/render_copy.py` ([render-copy.md](render-copy.md)), `motion/sample.py` (sample times) and the built-in
poses with the action per animation (`motion/poses.py`, `actions.py`, `props.py`,
`operators.py`) and clip import with the world-space retarget (`motion/retarget.py`;
[motion.md](motion.md)), and the sidebar tab "Factorio" with outfit Save/Load and Preview
Pose (`ui/`; [ui.md](ui.md)); the other
modules listed below are planned. This is the target layout,
derived from a working single-file prototype ([prototype-lessons.md](prototype-lessons.md)).

## Pipeline

```
avatar in Blender
  → rig:     pick armature, map bones to the humanoid set, find textures
  → motion:  per Factorio animation, an action (built-in poses or retargeted clip)
  → render:  for tier × animation × direction × frame: apply outfit, pose, render colour + shadow
  → output:  pack frames into sheets, write Lua / info.json / locale, zip
  → ui:      panel, presets, progress
```

## Areas and what blocks what

Issues carry one `area:` label. Different areas can be built in parallel; the same area
touches the same files, so it goes one issue at a time.

```
contract ──► rig ──► motion ─┐
   │                         ├──► ui
   ├──────► render ──────────┤
   └──────► output ──────────┘
```

| Area | Package (planned) | Needs Blender? | Blocked by |
|---|---|---|---|
| contract | `contract/` | no | nothing |
| rig | `rig/` | yes | contract (humanoid bone list) |
| motion | `motion/` | yes | contract; rig's mapping *format* only |
| render | `render/` | yes | contract (camera, crop, frame table) |
| output | `output/` | no (numpy only) | contract (sheet layout) |
| ui | `ui/` | yes | the features it shows |

## Planned layout

```
blender_manifest.toml
__init__.py            register/unregister only; imports the modules in _MODULES lazily
                       (they need bpy), so plain pytest can import the package
contract/              pure data: animations, tiers, crop boxes, humanoid bones, constants
  animations.py        tiers; frames, directions, speed, prop, loop/once, crop boxes per animation;
                       the one frame-file path function (see docs/contract.md)
  camera.py            sprite scale, camera, sun, projection
  humanoid.py          VRM 1.0 humanoid bone set: required/optional, parents, L/R pairs
  layout.py            sheet layout maths (files, lines_per_file, ≤ 8192 px)
rig/
  working_copy.py      "Make Factorio copy": copy path naming, marker, make_working_copy()
                       (decision 0007)
  operators.py         Blender operators of the rig area (make_factorio_copy, map_bones,
                       find_textures)
  props.py             registered properties: bone map on Armature data, armature on Scene
  bone_map.py          armature pick, known name tables (Mixamo, CATS, prototype), stored-map read/write
                       by attribute, missing_required() (decision 0010)
  detect.py            name normalisation + naming-scheme tables (Mixamo, CATS, prototype/
                       Unity, VRM names, VRoid, MMD, Rigify, Biped/Valve, Unreal, Daz), detect_map();
                       armature_map(): VRM add-on data first, else names (decision 0015),
                       else topology; digitigrade_legs()
  topology.py          map by skeleton shape: limb pairs, hips, chains, hand fan-out; facing
                       and left/right by X; digitigrade legs; no bpy (decision 0018)
  vrm_addon.py         read the VRM add-on's stored humanoid map (0.x and 1.0), with or
                       without the add-on; no bpy
  textures.py          link missing base-colour textures from a folder by exact name; ties
                       and misses are reported, never guessed (decision 0019)
motion/
  poses.py             built-in procedural poses in humanoid terms (not bone names), no bpy
  actions.py           pose → slotted action on a mapped armature; action_for() picks the
                       user's action or the built-in (decision 0013)
  props.py             Scene.factorio_avatar_baker_actions: an Action pointer per animation
  operators.py         make_builtin_poses, import_clips, use_bundled_clips
  bundle.py            bundled CC0 clips as data: which clip plays which animation, layer
                       masks, the hover slice, clip names; no bpy (decision 0039)
  bundled.py           the bundle file → UAL actions on the avatar, picked; writes the
                       bundle (motion.md, decision 0039)
  bundled/             ual_clips.blend (built locally, not yet committed) and CREDITS.txt
  retarget.py          FBX clips (any mapped rig) → mx_<file> actions via world-space rest-relative rotations
                       (decisions 0006, 0017, 0022)
  sample.py            action frame range → N evenly spaced sample times (plain floats);
                       loops leave out the end frame, once-only ends on it (contract.md)
render/
  scene.py             camera, sun, shadow catcher, props on the hand; crop-box framing
                       (done, render-scene.md)
  look.py              outfits per tier: save/apply (done, outfits.md)
  toon.py              material look: original or clean toon, optional outline; exact
                       restore (done, toon.md, decision 0026)
  passes.py            pose one frame, colour + shadow pass, engine objects (Cycles default,
                       EEVEE option) (done, passes.md, decisions 0036, 0037)
  workers.py           background Blender processes: units and subsets, lock, stamps,
                       resume, progress file (done, workers.md, decision 0023)
  fingerprint.py       stamp source token: content hash per tier and animation (done,
                       fingerprint.md, decision 0027)
  render_copy.py       the stripped copy of the setup file the workers open (done,
                       render-copy.md, decision 0030)
  fit.py               crop-box fit check: posed meshes projected against the boxes, a
                       warning only (done, fit.md, decision 0032)
  fit_job.py           Render's fit check in a background Blender on the render copy,
                       fit.json (done, fit.md, decision 0035)
output/
  sheets.py            pack frames, shadow cleaning, copies/stand-ins for unrendered tiers,
                       sheet size checker (sheets.md, decision 0011)
  png.py               minimal PNG read/write (zlib + numpy), no Pillow
  mod.py               info.json, settings.lua, data.lua, generated animations Lua, locale,
                       placeholder icon, version kept or bumped (done, mod.md); install
                       planned
  export.py            frames → sheets → mod folder in one call; the written folder → a
                       deterministic zip (done, mod.md, decision 0028)
ui/
  panel.py             sidebar tab "Factorio": draws the rig/motion/ui operators (done, ui.md)
  operators.py         set_bone (decision 0025); save_outfit, load_outfit, preview_pose
                       (decision 0021); check_fit, render, stop_render, write_mod
                       (decisions 0024, 0032, 0035); export_zip (decision 0028)
  overlay.py           crop-box overlay: gpu draw handler in the camera view (decision 0032)
  props.py             Scene.factorio_avatar_baker_preview (tier, animation, facing, frame),
                       Scene.factorio_avatar_baker_output (mod names, output folder, look,
                       engine, workers, quality, resolution)
  preview.py           timeline range for a clip, facing → direction; no bpy
  mapping.py           bone list rows (found/missing/unmapped), a bone fix, import add-on
                       hints; no bpy
  render.py            mod names from the character name, the render session (poll, pack
                       in a thread); no bpy
tests/                 pytest without Blender (conftest loads the root as the package)
  blender/*_check.py   headless Blender scripts, run by tests/test_blender.py when Blender is found
pyproject.toml         ruff + pytest config only
```

## The contract

Everything that ends up in the generated Lua comes only from `contract/` (frame counts,
directions, crop boxes, scale, shifts, file layout). Rendering and clips never change it.
That's what keeps the mod version stable across re-renders
([decision 0003](decisions/0003-fixed-lua-contract.md)).

## Worker model

The UI saves the working copy, then starts N background Blenders
(`bpy.app.binary_path -b <copy>.blend --addons <__package__> --python-expr ...`; the exact
command and why each flag is there are in [blender-platform.md](blender-platform.md#background-workers)). Each worker
renders its share of (tier, animation, direction) units and writes frames to
`<copy>_frames/` next to the working copy; the parent polls from a timer, writes a progress
file, then packs sheets and writes the mod folder in a thread ([ui.md](ui.md#render)).
Liveness is tracked with `Popen.poll()` (no ctypes), and by heartbeat files for a render an
earlier Blender session started. See [workers.md](workers.md).
