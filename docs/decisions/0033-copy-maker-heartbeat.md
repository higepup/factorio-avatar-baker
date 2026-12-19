# 0033 Copy maker heartbeat: a background thread plus beats between steps
Status: accepted
Context: #92. Waiting workers, and a later Blender session, take the copy maker for dead when
its heartbeat in `render-copy.json` is older than `STALE_AFTER` (300 s). It wrote one beat
at start, then nothing while stripping and saving. Workers beat after each frame and unit,
but making the copy is a few long Blender calls, not a loop.
Options: (a) `beat()` between the steps only; (b) a background thread that beats on a timer;
(c) a separate watcher process; (d) a longer timeout for the copy maker.
Decision: (a) and (b). The thread (`COPY_BEAT`, 10 s) beats whenever Python runs, e.g. while
`keep_objects` walks `user_map`; the step beats come right after each long call. A lock
keeps the two from writing the state file at once; the thread stops before the final state.
(c) needs pid probing, which the workers avoid (no ctypes, no `os.kill`); (d) delays seeing
a really dead copy maker.
Consequences: a Blender call that holds Python's lock (a very long save or purge) pauses the
thread, so one such step over 300 s still fails the render. Opening the setup file runs
before Python and relies on the parent's pre-written beat, as before.
