# Background render workers

`render/workers.py`: N child Blenders render their share of the units into one frame
folder; the parent polls them and writes a progress file. Launch flags:
[blender-platform.md](blender-platform.md#background-workers). Rendering one frame:
[passes.md](passes.md). Why this way: [decision 0023](decisions/0023-render-workers.md), source token
[decision 0027](decisions/0027-content-source-token.md), render copy
[decision 0030](decisions/0030-stripped-render-copy.md).

## Units and subsets

A unit is `Unit(tier, animation, direction)`; its frames are rendered in order by one
worker. `select_units(tiers=None, animations=None, directions=None)` gives a render's units
(`tiers=["heavy"]` = one tier, `animations=["running"]` = one animation on every tier that
has it). `split_units(units, n, weights)` shares them, heaviest first to the least loaded
worker, by frames still missing; units with nothing missing get no worker, so fewer than
`n` children start when little is left (none when nothing is).

## Files in the frame folder

| File | Written by | Holds |
|---|---|---|
| `render.lock` | parent | job id, created time, worker count, pids. Exclusive create (`O_EXCL`) |
| `<tier>/<animation>/stamp.json` | parent, at start | `{"version", "directions": {"<d>": key}}` |
| `job.json` | parent | frame folder, engine, quality, resolution, scene, source token per unit, units, each worker's share |
| `workers/worker-<i>.json` | child | state, heartbeat (`beat`), pid, frames to do, rendered, skipped, current unit, error |
| `workers/worker-<i>.log` | child's stdout + stderr | Blender's output, tracebacks |
| `progress.json` | parent (`RenderJob.poll`) | below |
| `stop` | `request_stop` | asks children to stop after their current frame; removed at the next start |
| `fit.json`, `fit.log` | fit checker (panel's Render) | the crop-box fit check of the render: request, then its lines ([fit.md](fit.md#renders-check-in-the-background-renderfit_jobpy)); not part of the lock or progress |
| `render-copy.blend`, `.json`, `.log` | copy maker | with `copy=True`: the stripped setup file the workers open, its state and key, the copy maker's output ([render-copy.md](render-copy.md)) |

All JSON is written to `<name>.tmp` and renamed.

## Starting (`start_render(frame_dir, units, workers, source, ...)`)

1. Refused (`RenderBusy`) if a render this session started is still running (any folder:
   one render at a time), or the folder's lock belongs to a live render.
2. Lock taken. Stale frames discarded (below), leftover `.tmp` files removed.
3. Missing frames counted per unit; shares written to `job.json`; each worker's state file
   pre-written with `beat = now` (covers the child loading the .blend).
4. Children started with `Popen`: stdout/stderr to the log file, stdin closed,
   `start_new_session` on POSIX, `CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP` on Windows,
   so they outlive the parent (closing Blender doesn't stop a render, design/features/render.md).
   Command: `child_command(bpy.app.binary_path, package, blend, [job.json, index])`;
   `command=` replaces it (tests).
5. With `copy=True` (the panel): unless a render copy with the same key is there
   (`copy_ready`), the copy maker starts first, `child_command(..., blend, [job.json,
   "copy"])`, and its state is pre-written as running; workers get no `blend` and open the
   copy once it is made ([render-copy.md](render-copy.md)). `job.json` records
   `render_copy` (`path`, `key`, `reused`); the lock `"copy": true`. No units to render: no
   copy maker.

Any error before the children start releases the lock.

## Liveness (no ctypes, no pid probing)

- Children this session started: `Popen.poll()`.
- A render started by an earlier Blender session (`attach(frame_dir)`): a worker is live
  while its state is not final and its `beat` is younger than `STALE_AFTER` (300 s). The
  child updates `beat` at each unit and after every frame.
- A copy maker counts like a worker: `Popen.poll()`, else its heartbeat in
  `render-copy.json` while the lock says `"copy": true`. It beats from a background thread
  every `COPY_BEAT` (10 s) and between its steps ([render-copy.md](render-copy.md#waiting-and-failure)),
  so a copy that takes longer than `STALE_AFTER` doesn't fail the waiting workers.
- A lock without a worker list (`"starting"`, or unreadable) is live while younger than
  `STALE_AFTER`. A dead lock is deleted and taken over.

## Stamps (stale frames)

`unit_key(unit, engine, source, quality="FAST", resolution=1)` hashes `STAMP_VERSION`, the
engine (`start_render`'s `engine_id`, a key of `passes.ENGINES`, checked before the lock;
the panel's Engine setting, [passes.md](passes.md#engines)), the source token, the unit and
its animation's contract values (frames, directions, loop, prop, crop boxes), plus the
quality preset and resolution when they are not Fast / 1× (the settings every render used
before presets, so those frames keep their stamps;
[decision 0038](decisions/0038-quality-presets-and-resolution.md)). `start_render(...,
quality=, resolution=)` checks the quality before the lock and passes both to
`apply_stamps` and the children (`job.json`). At
start, a unit whose stamp entry differs (or is missing) has all its frame files deleted;
then the new key is recorded. Units outside the render keep their entries.

`source` is a string or a function `source(unit)`: the panel passes
`fingerprint.unit_sources(scene)`, a content hash of what the unit's frames show (shared
data, the tier's look, the animation's action), so a save that changes nothing visible keeps
every frame and a changed outfit or action discards only its units ([fingerprint.md](fingerprint.md)).
`job.json` records each unit's token under `sources`. Bump `STAMP_VERSION` when a code
change alters frame pixels.

## Windows file sharing

Windows refuses to replace or open a file that another process has open at that moment
(`PermissionError`), and the parent reads the state files the children rewrite. The JSON
helpers retry such a clash for up to about two seconds, so a child never fails on a
heartbeat write and the parent never misreads a live worker as dead. Deleting the last
render's worker files and render copy at start (`_unlink`) retries the same way: a render
ends once the state files are final, while its children may still be exiting with their
log files open.

## Child (`main` → `run_worker`)

`main()` prints `FAB_WORKER_READY {json}`; with `<job.json> <index>` after the package it
then runs `run_worker(job, index, blender_renderer(...))` on the job's scene (default: the
file's active scene), at the job's engine, quality and resolution (missing: Fast, 1×). With `<job.json> copy` it is the copy maker (`make_copy`); with
`<fit.json> fit` the fit checker (`fit_job.run_checker`, [fit.md](fit.md)). A job with a
render copy: `run_worker` first waits for it (`wait_for_copy`, heartbeat kept, `stop`
honoured), then `open_copy` opens it (`wm.open_mainfile`) and builds the renderer. Per frame of each unit in its share: stop if the `stop` file exists;
skip if every layer file exists (resume); else pose and render only the missing layers
(`passes.posed` + `passes.render_layer`, i.e. the action at the animation's sample time).
An exception writes `state = failed` with the error, then exits 1 (`--python-exit-code 1`).

## Progress (`RenderJob.poll`)

```
{"state": "running|done|stopped|failed", "frames_total", "frames_done",
 "frames_done_at_start", "fraction", "eta_seconds", "started", "updated", "job",
 "workers": [{"index", "state", "pid", "exit_code", "units", "frames", "rendered",
              "skipped", "unit", "error"}],
 "render_copy": null | {"state", "error", "removed", "size", "reused"}}
```

A frame = one (tier, animation, direction, frame) with all its layers. `frames_done` =
done at start + rendered by the workers. `eta_seconds` = (time since start / frames rendered
this run) × frames left; `null` until the first frame. A worker that exited without a final
state (killed, crashed) is `failed`. The render ends `done` (all frames), `stopped` (stop
file) or `failed`; a copy maker still making the copy keeps it `running`. The lock is
released when it ends. `stop()` also terminates a copy maker this session started. Call `poll` from a `bpy.app.timers`
callback (the panel, [ui.md](ui.md#render)); `wait()` polls in a loop (tests).

## Checks

- `tests/test_workers.py` with `tests/workers_fake_child.py` (no Blender): resume after a
  kill, refusal in the same and in another session, dead-lock takeover, stamps, subsets,
  failure, progress and ETA, the copy maker's heartbeat, quality and resolution in the key
  (Fast 1× hashing as before presets) and in `job.json`. The resume and render-copy tests
  don't race timers: the fake worker hangs at a set frame (`FAB_FAKE_HANG_AT`, half a frame
  written, then a `worker-<i>.hang` marker) and the fake copy maker waits for a gate file
  (`FAB_FAKE_COPY_GATE`); a test waits for that state, and for the children to exit
  before the next start.
- `tests/blender/render_copy_check.py`: workers rendering from the render copy
  ([render-copy.md](render-copy.md#checks)).
- `tests/blender/workers_check.py` with `workers_child.py`: two real child Blenders
  (`bpy` module or binary) render mech hover directions 0–1, are killed halfway and resume
  without touching finished frames; then one child renders a direction at 2× Best (frames
  twice the crop box each way).

*Unverified (needs-local):* `tests/test_workers.py` 10 runs in a row on Windows; Windows console windows and children outliving Blender, RAM
and GPU sharing with many workers, speed on real avatars.
