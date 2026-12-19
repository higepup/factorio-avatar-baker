# 0033 A hand edit of a channel the assigned action keys is the file's pose
Status: accepted
Context: Preview Pose leaves its action assigned so Space plays the clip (0021). If that
action keys an unmapped bone (a tail) and the owner then turns that bone in Pose mode,
`file_pose` (0029) used the pose remembered from before the preview, so the render and the
fingerprint ignored the edit (#90). Loading a file also plays the assigned action over the
saved values, so an edit saved with the action assigned was lost on reopening.
Options: (a) unassign the action and restore the file pose when leaving the preview: there
is no "leave" event short of a mode-change listener or an extra button, and playback needs
the action; (b) `file_pose` tells an edit from the action's value; plus remembering the pose
on save.
Decision: (b). A channel the assigned action keys counts as the action's only while its
value equals what the action's F-curves give at the scene frame (that of any scene using
the armature; tolerance `HAND_EDIT_TOLERANCE`, all indices of a channel together). Otherwise it
was set by hand and the current value is the file's pose. A `save_pre` handler
(`ui/operators.py`) calls `motion.actions.remember_file_pose` on each scene's armature with
an action assigned, so the edit is in `fab_file_pose` before the file is written.
Consequences: Preview Pose keeps playing as before; an edit counts at once and survives Ctrl+S
and reopening. An edit equal to the action's value at that frame is not seen. An edit then
scrubbed over (frame change before saving or posing) is lost, as Blender itself overwrites
it. An action with influence below 1, another blend mode or NLA on top doesn't match its
F-curves, so its channels count as hand-set.
