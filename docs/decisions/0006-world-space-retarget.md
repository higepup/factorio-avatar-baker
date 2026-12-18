# 0006 Own world-space retargeting, no retarget add-on dependency
Status: accepted
Context: Clips (Mixamo, CC0 library) must play on any mapped humanoid. Extensions can't depend on other extensions, and existing retargeters vary in licence and API.
Decision: Retarget per mapped bone with rest-relative world rotations in the target armature's space, limb rest directions aligned (A/T-pose), hips offset scaled by leg length (hip to knee + knee to ankle; why not hip height: [0017](0017-clip-import.md)), travel removed. The approach is proven in the prototype (which scaled the hips by hip height).
Consequences: No external dependency; extra spine bones and digitigrade legs need care.
