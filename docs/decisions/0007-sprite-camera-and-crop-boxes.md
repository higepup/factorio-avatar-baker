# 0007 Fixed sprite camera, own crop boxes, main + shadow layers only
Status: accepted
Context: The contract (#3) needs a camera, sun and crop boxes before render and output can start. Vanilla's camera isn't published; vanilla's crop boxes fit the engineer, not avatars with hair, ears or tails.
Decision: Orthographic camera from the south at 45°, image stretched by 1/sin(45°) so ground tiles are square; 64 px per tile (scale 0.5); avatars scaled to 1.6 m; sun from the west at 35°. Crop boxes are our own, larger than vanilla, with even edges (exact shifts) and rows of at most 8192 px. Only `main` and `shadow` layers are rendered: no runtime-tint mask, no mech light layer.
Consequences: Camera and sun can be tuned without a mod version bump (they don't reach the Lua); crop boxes can't. No player-colour tint on skins. Larger boxes cost render time and sheet size.
