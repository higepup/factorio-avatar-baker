# 0014 Name detection: one normalised key per name, a candidate list per scheme
Status: accepted
Context: Avatars come with many bone-naming schemes (Mixamo, VRChat/CATS, MMD, Rigify, Biped,
Unreal, Daz, VRoid) and many spellings of each (`Hand.L`, `hand_l`, `LeftHand`, full-width
MMD names). A big alias list per humanoid bone (the CATS approach) mixes schemes and makes the
L/R and thumb numbering ambiguous.
Decision: `rig/detect.py` reduces every name to `(side, key)` (separators, camelCase, case,
side tokens, known prefixes; digits kept as written) and matches it against one table per
scheme: `{humanoid bone: candidate keys in preference order}`, written as real bone names.
Schemes aren't mixed; the best one (required bones, then all) wins, ties by order. Exact
names (`bone_map.known_map`) stay first and are only replaced by a better normalised score.
Helper bones (IK, twist, Rigify ORG/MCH) are dropped during normalisation.
Consequences: adding a scheme is one table; a new spelling of a known scheme usually needs
nothing. A rig mixing two schemes maps only the better one's bones (the user fixes the rest;
topology fallback is M2-4). Digits aren't unified, so `spine_01` and `Spine1` are different keys.
