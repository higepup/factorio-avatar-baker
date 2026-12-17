# 0006 Own world-space retargeting, no retarget add-on dependency
Status: accepted
Context: Clips (Mixamo, CC0 library) must play on any mapped humanoid. Extensions can't depend on other extensions, and existing retargeters vary in licence and API.
Decision: Retarget per mapped bone with rest-relative world rotations in the target armature's space, limb rest directions aligned (A/T-pose), hips scaled by hip height, travel removed. Proven in the prototype.
Consequences: No external dependency; extra spine bones and digitigrade legs need care.
