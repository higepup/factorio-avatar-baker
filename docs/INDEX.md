# Technical docs index

Agent-maintained. One line per doc; open only what the task needs.
Product intent lives in `design/` (owner-owned).

| Doc | Read when |
|---|---|
| [workflow.md](workflow.md) | Picking up an issue, branching, opening and merging a PR, using subagents, working in a cloud session |
| [account-move.md](account-move.md) | Committing, naming things, merging PRs (identity rules), or moving the repo to another account |
| [dev.md](dev.md) | Building, running, testing, toolchain setup, building the bundled clips file |
| [architecture.md](architecture.md) | Before any code change: planned modules, the contract, which areas block which |
| [roadmap.md](roadmap.md) | Picking the next work; milestones and issue drafts |
| [contract.md](contract.md) | Tiers, animation table, crop boxes, camera/sun, render resolution (1×/2×), frame-file names, sheet layout (`contract/animations.py`, `camera.py`, `layout.py`) |
| [factorio.md](factorio.md) | Writing Lua, info.json, locale, sheet layout; skins-factored API; vanilla frame counts |
| [blender-platform.md](blender-platform.md) | Manifest, review rules, background workers, API differences 4.5–5.1, EEVEE vs Cycles |
| [bone-mapping.md](bone-mapping.md) | Bone detection, naming schemes, VRM add-on humanoid data (0.x and 1.0), topology fallback, facing, digitigrade legs, retargeting maths |
| [textures.md](textures.md) | Missing textures: the texture finder, its matching steps and report (`rig/textures.py`) |
| [avatar-sources.md](avatar-sources.md) | Importing avatars, materials/look, clip licences |
| [cc0-clips.md](cc0-clips.md) | Choosing or bundling default clips; which CC0 clip covers which Factorio animation |
| [render-scene.md](render-scene.md) | Camera, sun, shadow catcher, props on the hand; framing a crop box (`render/scene.py`) |
| [motion.md](motion.md) | Built-in poses and the gun hold (pistol/rifle), clip import and retarget, writing actions (slotted, no `action.fcurves`), the action per animation, the file's own pose between animations, the bundled CC0 clips and their layered blends (`motion/poses.py`, `actions.py`, `retarget.py`, `bundle.py`, `bundled.py`, `props.py`) |
| [outfits.md](outfits.md) | Outfits per tier: what a saved look holds, the JSON on the scene, applying it (`render/look.py`) |
| [toon.md](toon.md) | Material look: "Original materials" or "Clean toon", the outline, switching back (`render/toon.py`) |
| [passes.md](passes.md) | Rendering a frame: posing for a direction, colour and shadow passes, engines, Fast/Best presets, 2× resolution (`render/passes.py`) |
| [fit.md](fit.md) | The crop-box fit check: parts that stick out of a crop box, how it samples and projects, speed, Check Fit in slices, Render's check in a background Blender (`render/fit.py`, `fit_job.py`) |
| [workers.md](workers.md) | Background render: units and subsets, lock and liveness, stamps, resume, progress JSON (`render/workers.py`) |
| [fingerprint.md](fingerprint.md) | The stamp's source token: what counts as a visible change, what a save or Preview Pose leaves alone (`render/fingerprint.py`) |
| [render-copy.md](render-copy.md) | The stripped copy the workers open: what is kept, reuse key, waiting and failure (`render/render_copy.py`) |
| [sheets.md](sheets.md) | Packing frames into sheets, shadow cleaning, stand-ins for unrendered tiers, the sheet checker (`output/sheets.py`) |
| [mod.md](mod.md) | The mod folder: info.json, settings/data/animations Lua, locale, icon; byte-stable Lua and its snapshot; version kept or bumped; frames → mod; the deterministic zip (`output/mod.py`, `export.py`) |
| [ui.md](ui.md) | The N-panel tab "Factorio": layout, bone list and fixes, add-on hints, outfit Save/Load, Preview Pose and its timeline range, Check Fit and the crop-box overlay, Render / progress / mod output and Export Zip, Look and Outline, Use Bundled Clips, mod names (`ui/`) |
| [png.md](png.md) | Reading or writing PNGs (frames, sheets): API, supported formats, speed |
| [prototype-lessons.md](prototype-lessons.md) | Render speed numbers (engines, presets, 2×) and mistakes the prototype already made |
| [decisions/](decisions/README.md) | Before changing a library or approach; when making a new technical choice |
