# 0032 Crop-box fit: evaluated vertices turned in numpy, a warning before render, a live overlay
Status: accepted; where the check runs (Check Fit, Render) superseded by 0033
Context: parts that stick out of the fixed crop boxes are cut off silently (#78). The check
must be fast enough to run interactively and at every Render, and must never block a render.
Options for the geometry: object bounding boxes (cheap, but a curled tail's box overstates
it, and armature deformation isn't in `bound_box` of the original object), or the evaluated
vertices (exact).
Decision: evaluated vertices (`to_mesh` after deformation), decimated by a stride above
50 000 per object. One depsgraph evaluation per (look, action, prop, sample time) at heading
north; every direction is a numpy turn of those points, the flipped shadow their mirror
image. 6 sample frames per animation. The projection reuses `contract.camera.project` and
`shadow_point` as matrices built from them. The check runs from Check Fit and in Render
after the save and the source token, inside a `try`: a warning, never a failure. Results
live in Python state (`ui.render.fit_lines`), never in scene properties. The overlay is one
`POST_PIXEL` draw handler added at register; it draws only while a window-manager toggle is
on and the view looks through the Factorio camera.
Consequences: overflow matches Blender's camera to < 0.05 px. A thin part between two sample
frames can be missed (6 of 22 frames). The design says parts are reported "after the
render"; reporting at the start lets the user stop and fix the pose first. The overlay
re-reads the evaluated meshes on every redraw: fine for typical avatars, heavy ones may
make the viewport slower while it is on.
