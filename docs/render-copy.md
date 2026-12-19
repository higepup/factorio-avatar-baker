# Render copy: what the workers open

`render/render_copy.py`; started by `workers.start_render(..., copy=True)`
([workers.md](workers.md)). Intent: `design/features/import-and-map.md` (Decided). Why this
way: [decision 0030](decisions/0030-stripped-render-copy.md).

The setup file (the working copy the user edits) is never changed by stripping. The panel's
Render saves it when it has changes, as before; then one more child Blender, the **copy
maker**, opens it, strips the data and saves `<frames>/render-copy.blend`. The render
workers start with no file, wait for the copy and open it, so each one loads only what the
frames show. The user sees none of this.

## What is kept

Seeds, all from the render scene:

- outfit objects (`look.outfit_objects`) that some tier's look shows: per tier its look,
  else No armor's (`look.resolve`); with no look saved at all, those not hidden from
  renders (`hide_render`), as the render leaves them. Unreadable looks keep every outfit;
- the mapped armature (`scene.armature_of`), the scene camera;
- every object with `fab_own` (camera, sun, shadow catcher, props);
- lights and light probes (no look lists them, but they light the image);
- every object of the scene's background sets.

Then every object the seeds reach through ID references (`bpy.data.user_map()`, inverted):
parents, modifier objects (armature, mirror, ...), constraint and driver targets, objects a
material or node group points at, instanced collections and their objects. References are
not followed into scenes, workspaces or screens (else one driver on a scene property would
keep everything). Every other object in the file is deleted (`bpy.data.batch_remove`), then
`bpy.data.orphans_purge(do_local_ids, do_linked_ids, do_recursive)` drops the meshes,
armatures, materials, images and actions nothing uses any more. Data with a fake user stays
(built-in actions, picked clips).

Examples deleted: hidden Quest LOD meshes, a duplicate armature and the meshes it deforms
(unless a shown mesh's modifier points at it), stray empties.

## Saving

`save_as_mainfile(copy=True, relative_remap=True)` to `render-copy.tmp.blend`, then renamed:
the copy maker's open file stays the setup file, and relative paths (textures, libraries)
are rewritten for the frame folder, so they still find the same files.

## Reuse (key)

`render-copy.json` holds the state: `running` with a heartbeat (`beat`), then `done` with the
key, removed object count and size, or `failed` with the error. The key
(`copy_key`, via `workers.copy_tokens`) hashes `COPY_VERSION`, the scene name and the source
token of every unit of every tier ([fingerprint.md](fingerprint.md)). A render whose key
matches a `done` state and an existing copy starts no copy maker. So the copy is made again
exactly when some frame's token changes, and a save that changes nothing visible reuses it.
Bump `COPY_VERSION` when what is kept changes.

The panel's crop-box fit check runs on the copy too, in its own child Blender that waits for
it like a worker ([fit.md](fit.md#renders-check-in-the-background-renderfit_jobpy)).

Frames don't depend on the copy: stamps key on the tokens of the open setup file, computed in
the parent before the copy is made, so stripping can't cause re-renders.

## Waiting and failure

- The copy maker (`workers.make_copy`) keeps its heartbeat like a worker: a background
  thread rewrites `beat` every `COPY_BEAT` (10 s), and `render_copy.make` calls `beat()`
  between its steps (after finding what to keep, deleting, purging, saving). The two share
  a lock, a beat that can't be written (file held open past the retries) is skipped rather
  than failing the copy, and the thread is stopped before the final state is written. A single Blender call
  that holds Python's lock (a very long save or purge) pauses the thread; only such one
  step taking longer than `STALE_AFTER` still fails the workers. Opening the setup file
  happens before any Python runs and is covered by the state the parent pre-writes. Why:
  [decision 0033](decisions/0033-copy-maker-heartbeat.md).

- Workers (`workers.wait_for_copy`) look at the state every 0.5 s and keep their heartbeat;
  a `stop` file stops them. A failed copy, a copy maker without heartbeat for
  `STALE_AFTER`, or a state with another key fails them with `RenderCopyError`.
- The parent (`RenderJob.poll`) marks the state failed when the copy maker it started exited
  without saying so, so waiting workers fail at once; `progress.json` has `render_copy`
  (`state`, `error`, `removed`, `size`, `reused`). The panel shows "making the render copy
  failed" with `render-copy.log`.
- Stop terminates a copy maker this session started (a half-made copy is useless; the
  leftover `.tmp.blend` is removed next time). The lock counts a running copy maker as a
  live render, also for a later Blender session (`"copy": true` in `render.lock`).

## Checks

- `tests/test_workers.py` (fake children): render from the copy, reuse, a new key makes it
  again, the copy maker's heartbeat (thread and `beat()`, stopped on done and on failure), copy failure and a killed copy maker fail the render, stop while making it, lock
  across sessions, command lines (only the copy maker opens the setup file),
  `wait_for_copy`, `shown_names`, `copy_key`.
- `tests/blender/render_copy_check.py` (`bpy` module or binary): the setup file's bytes and
  the open session are unchanged; the copy lacks the LOD mesh, duplicate armature and its
  mesh and a stray empty, keeps the hat's parent and mirror target, the armor only the mech
  look shows, a light and a material's texture-space empty; no orphans; the texture's
  relative path still finds the file; every frame equals the one rendered from the setup
  file; tokens unchanged after reopening, frames kept and the copy reused; a visible change
  makes a new copy.
- `tests/blender/render_panel_check.py`: Render from the panel renders from the copy, the
  setup file's bytes stay the same, the copy is reused on the next Render.

*Unverified (needs-local):* RAM saved per worker and time to make the copy on a real avatar
(~150 MB file), and whether one of its steps alone gets near `STALE_AFTER`; Windows (renaming the copy while nothing has it open).
