# 0033 Fit check off the UI thread: Render's in a background Blender, Check Fit in slices
Status: accepted
Context: #89. Render ran `render.fit.check` on the main thread (decision 0032): 25–29 s of
frozen Blender on a ~150 MB avatar with 50 objects, at every Render start.
Options for Render: (a) the copy maker checks after saving the render copy; (b) a modal or
timer on the main thread, in slices; (c) one more child Blender, the fit checker, that waits
for the render copy like a worker and checks it. For Check Fit: (d) a child on the saved file;
(e) slices on a timer; (f) a cheaper check (fewer vertices, cached meshes).
Decision: (c) for Render, (e) for Check Fit. (a) runs only when a new copy is made and would
need a second path for a reused copy; (b) still holds the UI for the whole check (the scene is
posed between slices, so edits must wait). (c) shares the worker machinery
(`wait_for_copy`, `child_command`, `stop`), writes `fit.json` in the frame folder and the panel
timer shows its lines. Its key hashes the render copy's key and the tiers, so an unchanged
avatar reuses the last result and starts nothing. (d) would miss unsaved edits, which Check
Fit is for (pose the tail, check). (f) would change the result. Check Fit's button runs
`fit.steps` (the same check as a generator, one step per depsgraph evaluation) in 0.1 s slices
of a modal timer; Esc closes the generator, which puts the scene back. Scripts (`execute`)
still run it in one go.
Consequences: Render returns in well under a second; the warning arrives some seconds to a
minute later, and may arrive after the render. One more Blender loads the render copy (RAM
of one worker, for the length of the check). Render checks the render copy, i.e. what the
workers render: objects stripped from it are not checked (they don't render). A failed or
killed checker is a line in the panel, never a failed render; a stopped render stops its
checker (the `stop` file, looked at between steps). During Check Fit the viewport
shows the poses being checked and editing waits; the UI stalls for one evaluation at most.
