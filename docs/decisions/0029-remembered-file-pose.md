# 0029 Each animation starts from the file's own pose, remembered on the armature
Status: accepted; hand edits of keyed channels refined by 0033
Context: `posed` assigned an action and set the frame but never reset the pose, so a channel
the action doesn't key kept what the previous animation in that worker left (#81). The
project manager chose the file's own pose over the rest pose: the owner poses unmapped bones
such as the tail in Pose mode. But a preview leaves its action assigned when the file is
saved, so the values saved for the channels that action keys are the preview's, not the
owner's.
Options: (a) reset to the values as loaded; (b) also remember, on the armature object, the
pose from before an action overwrote it, and use that for the channels the assigned action
keys; (c) a per-process snapshot.
Decision: (b). `motion.actions.restore_file_pose` puts every transform channel back to
`file_pose` (current values; the remembered `fab_file_pose` where the assigned action keys
the channel) and stores it as a custom property; `posed` calls it before each unit's action.
The fingerprint hashes that pose per animation for the channels its action leaves unkeyed
(0027).
Consequences: The render is the same in any order, worker split, or after Preview Pose, and
Preview Pose shows what the render will. Preview Pose doesn't invalidate frames of
animations with foreign actions. (a) would bake the last preview's body pose into an action
that keys only a tail, and every preview would re-render it; (c) goes stale when the owner
edits the pose between previews in one session. A custom property that the fingerprint must
skip; files saved before have no remembered pose (their saved values count).
