# Blender extension platform and API notes

## Extension format

- `blender_manifest.toml`: `schema_version = "1.0.0"`, `id`, `version`, `name`, `tagline`
  (≤ 64 chars, no final punctuation), `maintainer`, `type = "add-on"`, `blender_version_min`,
  `license = ["SPDX:GPL-3.0-or-later"]`. Leave out optional fields rather than leaving them empty.
- Permissions: only `files = "Write Factorio mod folders and sprite sheets"`.
- extensions.blender.org: GPL-3.0-or-later code, CC0 bundled assets.
- No wheels: numpy ships with Blender; PNGs are written by our own small writer or `bpy`
  image saving. Python is 3.11 in 4.5–5.0 and 3.13 in 5.1, so binary wheels would need both.
- Build: `blender --command extension build`. The repo root is the package, so the manifest's
  `[build] paths_exclude_pattern` keeps docs, tests and tooling out of the zip; setting it
  replaces Blender's default excludes (`__pycache__/`, `/.*`, `/*.zip`), which are repeated there.
- Docs: https://docs.blender.org/manual/en/latest/advanced/extensions/getting_started.html

## Review rules that affect us

https://developer.blender.org/docs/handbook/extensions/moderation/guidelines/

- Never write into the extension's own folder; use `bpy.utils.extension_path_user(__package__, create=True)`
  or a folder the user picks (we use the output folder next to the working .blend).
- Relative imports only; no `sys.path` edits; don't hard-code `bl_ext.*`.
- No `eval`/`exec`, no bytecode, no auto-updater, nothing downloaded at runtime.
- Subprocesses are allowed (moderators recommend them over threads), as long as we only start Blender itself.
- Avoid ctypes; track workers with `Popen.poll()`.

## Background workers

Implemented in `render/workers.py`; lock, stamps, resume and progress are in
[workers.md](workers.md). The launch was verified on the official Linux builds of 4.5 LTS,
5.0 and 5.1 with the extension installed from a built zip.

- Binary: `bpy.app.binary_path`. Package: `__package__` of the extension root
  (`bl_ext.<repo>.factorio_avatar_baker`), passed to the child after `--`.
- Child command:
  ```
  <binary> -b <copy>.blend --addons <pkg> --python-exit-code 1 \
    --python-expr "import importlib, sys; importlib.import_module(sys.argv[sys.argv.index('--') + 1] + '.render.workers').main()" \
    -- <pkg> <worker args...>
  ```
- `--addons` is **not** needed for the import: an installed extension's `bl_ext.<repo>`
  package is importable in the child whether it is enabled in the preferences or not, and
  even with `--factory-startup`. It *is* needed for `register()` to run when the extension
  isn't enabled in the *saved* preferences (enabled this session, preferences not saved).
  We always pass it; it is cheap and harmless when already enabled. It registers the
  extension but doesn't add it to `preferences.addons`: check registration with
  `addon_utils.check(pkg)[1]`.
- No `--factory-startup`: the child should keep the user's preferences (Cycles compute device).
- `--python-exit-code 1`: a failed import or an exception in `main()` exits with 1, so the
  parent sees it through `Popen.poll()`.
- `main()` prints one line, `FAB_WORKER_READY {json}` (package, Blender and Python
  version, registered); with `<job.json> <index>` after the package it then renders that
  worker's share ([workers.md](workers.md)).
- `Popen`: stdout/stderr to a log file (a pipe would block once the parent is gone),
  `start_new_session` on POSIX, `CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP` on Windows.
- `--python <file>` breaks relative imports; don't use it.
- RAM (Linux, rough): an idle child with the default scene is ~250 MB RSS; a Cycles CPU render
  of the default scene at 512 px is ~550 MB. Real avatars add their meshes and textures on top,
  so budget per worker from the avatar size, not from these numbers.

## Version support: 4.5 LTS to 5.1

See [decision 0002](decisions/0002-blender-4-5-minimum.md).

- **Slotted actions (4.4+):** after `ad.action = act`, set `ad.action_slot` if None
  (`ad.action_suitable_slots[0]` or `act.slots[0]`). F-curves through
  `bpy_extras.anim_utils.action_get_channelbag_for_slot(act, slot).fcurves`
  (`action.fcurves` is gone in 5.0). To write keys on both 4.5 and 5.x:
  `act.slots.new(id_type='OBJECT', name=…)`, `act.layers.new(…).strips.new(type='KEYFRAME')`,
  `strip.channelbag(slot, ensure=True).fcurves.new(path, index=i)`. 4.5 lacks
  `anim_utils.action_ensure_channelbag_for_slot` and `fcurves.new(group_name=)`; add groups
  with `channelbag.groups.new(name)` and `fcurve.group = group` ([motion.md](motion.md)).
- **5.0: registered properties** (`bpy.props` on ID types) can't be read with `id["name"]`
  any more. Use attribute access. (The prototype hit this bug.)
- **5.0: EEVEE id** `BLENDER_EEVEE_NEXT` → `BLENDER_EEVEE`: `passes.eevee_blender_id(version)`
  picks it, `Eevee.setup` tries the other if that fails. The enum lists only the version's own id.
- **5.0:** `scene.node_tree` → `scene.compositing_node_group`; File Output node fields changed;
  some render passes renamed; mathutils gives float32 buffers to numpy.
- Render border (`use_border`, `border_min_x`…) works on both; used for fixed crop boxes.

## EEVEE vs Cycles

- Both are `Engine`s in `render/passes.py` ([passes.md](passes.md#engines)); Cycles is the
  default (design/features/render.md), EEVEE a panel option. Numbers: [prototype-lessons.md](prototype-lessons.md#eevee-vs-cycles-this-repo).
- EEVEE needs a GPU context even in `blender -b`. Windows: the GPU driver. **Linux headless:
  EGL**, tested with 4.5 and 5.1 (PyPI `bpy`) on Mesa llvmpipe (software GL, no GPU): it
  needs `libEGL.so.1` (Ubuntu `libegl1 libegl-mesa0 libgl1-mesa-dri`); without it the render
  fails. It logs harmless `EGL_BAD_MATCH` lines. Not tested on a Linux GPU.
- `gpu.platform.renderer_get()` works only once a render has made the context.
- EEVEE respects `Object.visible_camera` (avatar hidden, still casts), but has no shadow
  catcher: the shadow pass uses a white diffuse ground instead ([passes.md](passes.md#passes-eevee)).
- A white diffuse plane under a sun of strength S at elevation e renders at linear
  S·sin(e)/π in both engines (measured), so S = π / sin(e) makes it exactly white.
- `scene.eevee` props on 4.5 and 5.1: `taa_render_samples`, `use_raytracing`, `use_shadows`,
  `shadow_ray_count`… `use_gtao` is gone in 5.x.
