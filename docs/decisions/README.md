# Decisions

Short records of technical choices, so they aren't re-argued or silently reversed.
File name: `NNNN-short-title.md`. Keep each under ~20 lines:

```
# NNNN Title
Status: accepted | superseded by NNNN
Context: what forced a choice
Decision: what we chose
Consequences: what this makes easy / hard
```

| # | Decision |
|---|---|
| [0001](0001-blender-extension.md) | A Blender extension, not a standalone app |
| [0002](0002-blender-4-5-minimum.md) | Minimum Blender 4.5 LTS |
| [0003](0003-fixed-lua-contract.md) | Generated Lua depends only on the contract (stable mod version) |
| [0004](0004-pure-python-no-wheels.md) | Pure Python, no bundled wheels |
| [0005](0005-licence-gpl.md) | GPL-3.0-or-later code, CC0 assets only |
| [0006](0006-world-space-retarget.md) | Own world-space retargeting |
| [0007](0007-working-copy-marker.md) | Working copy: save-as next to the original, marker in the file |
| [0008](0008-sprite-camera-and-crop-boxes.md) | Fixed sprite camera, own crop boxes, main + shadow layers only |
| [0009](0009-outfits-json-on-scene.md) | Outfits: one JSON string on the scene, visible-list semantics |
| [0010](0010-bone-map-storage.md) | Bone map: one registered string per humanoid bone on the armature data |
| [0011](0011-unrendered-tier-sheets.md) | Unrendered tiers: copied or transparent sheets, never different Lua |
| [0012](0012-render-scene-objects.md) | Render scene: role-marked own objects, stretch by pixel aspect, props solved at rest |
| [0013](0013-builtin-poses-and-action-setting.md) | Built-in poses over a reference pose; the action per animation as Action pointers on the scene |
| [0014](0014-name-detection-schemes.md) | Name detection: normalised `(side, key)` per name, a candidate list per scheme, exact names first |
| [0015](0015-vrm-addon-map-first.md) | VRM add-on map first, read from its stored data (with or without the add-on) |
| [0016](0016-render-passes.md) | Render passes: border crop on a fixed frame, catcher shadow read back, engine objects |
| [0017](0017-clip-import.md) | Clip import: Blender's FBX importer, the clip evaluated from its curves, legs as the scale, re-import in place |
| [0018](0018-topology-fallback.md) | Topology fallback: mirrored limb pairs, facing from the feet, last resort after names |
| [0019](0019-texture-finder-by-name.md) | Texture finder: exact names in four steps, a tie is reported, working copy only |
| [0020](0020-generated-lua-text.md) | Generated Lua: explicit tables from our own serializer, pinned by a snapshot |
| [0021](0021-panel-preview-timeline.md) | Panel: one sidebar tab over the existing operators; preview owns the timeline and the facing |
| [0022](0022-clip-source-mapped-like-avatar.md) | Clip source rig mapped like an avatar: names in any scheme, then skeleton shape |
| [0023](0023-render-workers.md) | Render workers: per-folder lock with heartbeats, per-direction stamps (source token: 0027) |
| [0024](0024-panel-render-session.md) | Panel render: session in Python state on a timer, packing in a thread, version kept while the Lua on disk is identical |
| [0025](0025-bone-fix-operator.md) | Bone fixes: one `set_bone` operator with a search dropdown, a bone used elsewhere moves, Render greyed by poll |
| [0026](0026-clean-toon-slot-swap.md) | Clean toon: own copies swapped into slots, originals held by ID properties, emission bands against the fixed sun, Solidify outline |
| [0027](0027-content-source-token.md) | Stamp source token: a content hash of what the frames show, per tier and animation |
| [0028](0028-deterministic-mod-zip.md) | Mod zip: deterministic entries (fixed time, order, permissions), PNGs stored, saved through a file dialog |
| [0029](0029-remembered-file-pose.md) | Each animation starts from the file's own pose, remembered on the armature |
| [0030](0030-stripped-render-copy.md) | Workers render from a stripped render copy made by a child Blender, reused by key |
| [0031](0031-gun-hold-builtin-actions.md) | Gun hold: one built-in action per hold (`+rifle` keys), the choice next to the action picks |
| [0032](0032-crop-fit-check.md) | Crop-box fit: evaluated vertices turned in numpy, a warning before render, a live overlay |
| [0033](0033-copy-maker-heartbeat.md) | Copy maker heartbeat: a background thread plus beats between steps |
| [0034](0034-hand-edits-beat-remembered-pose.md) | A hand edit of a channel the assigned action keys counts as the file's pose; the pose is remembered on save |
| [0035](0035-fit-check-off-the-ui-thread.md) | Fit check off the UI thread: Render's in a background Blender on the render copy, Check Fit in modal slices |
| [0036](0036-eevee-shadow-white-ground.md) | EEVEE shadow: white diffuse ground lit by the sun alone, alpha = 1 − linear brightness |
| [0037](0037-engine-in-stamp-key.md) | Engine option: a scene setting in the stamp key, not the source token; one worker default for both engines |
| [0038](0038-quality-presets-and-resolution.md) | Quality presets per engine (Fast default); 2× a resolution factor with its own frame folder, in the Lua and the stamp key |
| [0039](0039-bundled-clips.md) | Bundled clips: source actions in one .blend, retargeted and picked on a button press |
