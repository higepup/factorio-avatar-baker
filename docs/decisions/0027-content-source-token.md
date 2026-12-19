# 0027 Stamp source token: a content hash of what the frames show, per tier and animation
Status: accepted (replaces the source token of 0023); the children open a stripped render copy since 0030
Context: 0023 keyed stamps on the saved working copy's path, size and mtime, so every save
(Ctrl+S, Preview Pose, a mod-name or title change) discarded every finished frame (#76).
Options: (a) hash only the data that affects the image; (b) render from a separate copy,
re-saved only when render-relevant data changes.
Decision: (a). `render/fingerprint.py` walks every ID the render scene reaches, generically
over RNA (bulk data via `foreach_get`), leaving out what the render sets per frame (action,
pose channels, heading, frame, outfit/prop visibility, shape-key values), the panel's
own settings and derived or editor-only values. Split into shared + tier (the look as
applied) + animation (its action, and the file's pose of the channels it leaves unkeyed,
which the render resets to it: 0029), so a changed outfit or action re-renders only its units.
Images and libraries add their file's size and mtime. The children still render the saved
working copy.
Consequences: Saves, previews and name changes keep frames. (b) needs the same "what is
render-relevant" test to decide when to re-save, plus a second file. The generic walk catches
edits nobody listed; the price is a skip list that must name everything the render or
the UI changes without changing pixels, else Render starts over (the headless check guards
it). Hashing costs under a second on large meshes. A new Blender version may expose new
properties and so re-render once.
