# 0024 Panel render: a Python session on a timer, version from the Lua on disk
Status: accepted
Context: The panel must start renders, show progress, pack sheets and write the mod while
Blender stays usable; re-rendering must keep the mod version (0003), but a real contract
change must bump it. Scene properties are saved in the file: writing progress into them would
mark the file changed, and the next Render would save it and discard every frame (0023).
Decision: The render state is a plain Python `RenderSession` (`ui/render.py`), advanced by a
persistent `bpy.app.timers` callback; nothing of it is stored in the file. Render saves only
when the file has unsaved changes or no render scene. Packing and writing (`output/export.py`,
no bpy) run in a thread. The version is read from the mod folder's `info.json` and kept while
every Lua file there is byte-identical to the new Lua; otherwise the minor version goes up and
the panel says so. Mod folder `<output>/<mod name>` (unversioned), frames next to the copy.
Consequences: A render, Stop, or Write Mod never dirties the file, so pressing Render again
resumes. Packing and writing never block the UI. A new folder (or a deleted one) starts at
1.0.0 again. Editing the panel's names marks the file changed like any edit, so Write Mod
exists to rewrite the mod without rendering. Headless `is_dirty` doesn't follow edits
as the UI does (Python writes push no undo step), so the check is behind
`operators.file_changed()`.
