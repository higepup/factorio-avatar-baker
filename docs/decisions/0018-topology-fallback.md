# 0018 Topology fallback: mirrored limb pairs, facing from the feet, last resort only
Status: accepted
Context: Avatars with unknown bone names (custom exports, renamed rigs) must still map; the
design asks for either facing, A- or T-pose, any scale, and a warning for digitigrade legs.
Decision: `rig/topology.py`, pure Python on `(name, parent, head, tail, deform)` tuples. Arms
and legs are pairs of mirrored child subtrees (opposite X sides): arms end in a finger fan-out,
legs are the farthest-reaching other pair below them (without fingers: the two farthest);
hips is the lowest common ancestor of their branch bones; up is hips → arm branch; facing is
where the feet point; left = up × forward, so sides are told by X. The hand is the finger
fan-out; spine bones map first/second/last. Leg segments are split by height above the ground:
an extra steep segment above 20 % of leg height makes the leg digitigrade. `armature_map` uses
it only when the VRM and name maps miss a required bone and it scores better; never mixed.
The digitigrade check runs on maps from any source.
Consequences: no names needed, any scale, Z- or Y-up. Assumes X is lateral (true for Blender's
importers) and palms down (thumb = most forward finger). In-chain twist bones with unknown
names, fingerless rigs with wings that out-reach the arms, and odd hands map wrong; the mapping UI (M2-14) fixes
them by hand. Thresholds are tuned on synthetic skeletons, not yet on real avatar files.
