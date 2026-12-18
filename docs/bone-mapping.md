# Bone mapping and retargeting

## Target set

The VRM 1.0 humanoid bones (same as Unity Humanoid):
https://github.com/vrm-c/vrm-specification/blob/master/specification/VRMC_vrm-1.0/humanoid.md

- Required (15): hips, spine, head; left/right upperArm, lowerArm, hand, upperLeg, lowerLeg, foot.
- Optional (40): chest, upperChest, neck, jaw; left/right shoulder, toes, eye; 30 finger bones.
  Per side: thumb metacarpal/proximal/distal; index, middle, ring, little proximal/intermediate/distal.

The set lives in `contract/humanoid.py` (`BONES`, `REQUIRED`, `OPTIONAL`, `PARENT`, `PAIRS`,
`mirror`, `effective_parent`); `tests/test_humanoid.py` checks it against the two lines above.
`PARENT` is the spec parent; when an optional bone is missing, a bone hangs off its nearest
present ancestor (`effective_parent`), e.g. head under spine with no neck/chest.

## Armature pick and stored map (built)

- `rig/bone_map.py` (no bpy at import): `pick_armature(objects)` takes the armature that
  deforms the most meshes (Armature modifier target, or an `ARMATURE`-type parent); ties go to
  more bones, then the name. `known_map(bone_names)` → `(table, {humanoid bone: armature bone})`.
- Known map: exact names (case and spaces matter), no normalisation yet (that's M2). Tables,
  tried in this order (`KNOWN_TABLES`):
  - `MIXAMO` (`mixamo`): also accepts the FBX importer's `mixamorig:` / `mixamorig<N>:` prefix.
  - `CATS` (`cats`): VRChat/CATS standard, `Left arm`, `Left elbow`, `Thumb0_L`, `IndexFinger1_L`...
  - `PROTOTYPE` (`prototype`): the mixed-case VRChat base rig the earlier prototype tool was
    built for. Body `hips`, `spine`, `chest`, `neck`, `Head` (no upperChest); per side
    `shoulder_L`, `upper_arm_L`, `lower_arm_L`, `Hand.L`, `upper_leg_L`, `lower_leg_L`,
    `foot_L`, `Left Toes` (`_R` / `.R` / `Right`); fingers `Left|Right <Finger> <Part>`, e.g.
    `Left Index Proximal`. No eyes.

  Tables aren't mixed: the one with the most required bones wins, then the most bones, then the
  earlier one. None has `jaw`. Mixamo `Pinky` = `Little`.
- Thumbs: VRM 1.0 counts the thumb from the metacarpal, Unity-style names from the first
  phalanx, so all three tables shift the thumb by one: Mixamo `Thumb1`/`2`/`3`, CATS
  `Thumb0`/`1`/`2` and prototype `Thumb Proximal`/`Intermediate`/`Distal` =
  `ThumbMetacarpal`/`ThumbProximal`/`ThumbDistal`. For the prototype rig this is the
  Unity convention, not checked against its rest pose (the avatar isn't in the repo).
- Storage ([decision 0010](decisions/0010-bone-map-storage.md)): `Armature.factorio_avatar_baker_bone_map`,
  a registered property group (`rig/props.py`) with one `StringProperty` per humanoid bone
  ("" = unmapped), on the armature **data**. Read and write only through `read_map` /
  `write_map` (attribute access). `missing_required(armature)` lists required bones that are
  unmapped or mapped to a bone the armature no longer has; the stored name is kept.
- `Scene.factorio_avatar_baker_armature` (name in `bone_map.SCENE_ARMATURE`): the armature the tool works on.
  Operator `factorio_avatar_baker.map_bones` picks it when unset (or no longer in the scene),
  applies the known map (replacing the stored one) and reports missing required bones.

## Detection order (planned)

1. **VRM add-on data:** `armature.data.vrm_addon_extension` holds an explicit map (0.x and 1.0
   layouts differ; check the add-on's scripting API: https://vrm-addon-for-blender.info/en/scripting-api).
   Trust it when present.
2. **Name tables**, after normalising names (split on separators and camelCase, lowercase,
   strip side tokens `.L/_L/_l/L_/Left/left_/左/ L ` and prefixes like `mixamorig\d*:`, `DEF-`,
   `Bip01 `, `ValveBiped.Bip01_`, `J_Bip_C_`/`J_Bip_L_`):
   - Mixamo: Hips, Spine, Spine1, Spine2, Neck, Head, LeftShoulder, LeftArm, LeftForeArm, LeftHand, LeftUpLeg, LeftLeg, LeftFoot, LeftToeBase, LeftHand{Thumb,Index,Middle,Ring,Pinky}1-3.
   - CATS / VRChat: Hips, Spine, Chest, Neck, Head, Left shoulder/arm/elbow/wrist/leg/knee/ankle/toe; mixed-case bases like the prototype rig's (`upper_arm_L`, `Hand.L`, "Left Index Proximal").
   - MMD: 下半身 hips, 上半身 spine, 上半身2 chest, 首 neck, 頭 head, 左肩, 左腕, 左ひじ, 左手首, 左足, 左ひざ, 左足首, 左つま先; fingers 親指 人指 中指 薬指 小指. Skip IK bones (ＩＫ), センター/グルーブ/全ての親, 腰キャンセル, twist (捩), 肩P/肩C. Prefer the D bones (左足D…) when they carry the weights.
   - Rigify: DEF- bones only (DEF-spine.001…, DEF-upper_arm.L, DEF-forearm.L, DEF-thigh.L, DEF-shin.L); `.001` limb parts are twist segments.
   - Biped / Valve: Pelvis = hips (Bip01 itself is the root), Spine…, L Clavicle, L UpperArm, L Forearm, L Hand, L Thigh, L Calf, L Foot, L Toe0, Finger0 = thumb.
   - Unreal: pelvis, spine_01-05, neck_01, head, clavicle_l, upperarm_l, lowerarm_l, hand_l, thigh_l, calf_l, foot_l, ball_l. Skip twist, ik_, corrective.
   - Daz: pelvis (hip is the root), abdomenLower/Upper, chestLower/Upper, neckLower/Upper, head, lCollar, lShldrBend, lForearmBend, lHand, lThighBend, lShin, lFoot, lToe. Skip Twist bones.
3. **Topology fallback:** hips = first bone below the root with 2 chains down and 1 up;
   legs = down chains; spine = up chain to the 3-way branch; arms = sideways branches,
   hand = where 5 children fan out; left/right by X after detecting facing (foot direction).
4. **Show the result**, let the user fix it, store it on the armature.

Reusable sources (GPL-compatible, keep attribution): CATS plugin bone tables (MIT, verify),
its GPL fork by Team Neoneko, the VRM add-on (MIT/GPL), the Retarget extension (Expy Kit fork,
GPL-3.0), Godot's BoneMap auto-mapper (MIT) for the algorithm.

## Retargeting (works in the prototype)

For each mapped bone, in the target armature's space:

```
qc      = facing frame of target × inverse(facing frame of source)   # from the hip/leg positions
target  = qc × source_pose × inverse(source_rest) × inverse(qc) × target_reference
```

- `target_reference` = target rest, with arm/leg bones first rotated so they point the
  same way as the source's rest (handles A-pose vs T-pose).
- Convert to each bone's local basis by walking parents (no depsgraph updates needed).
- Hips location: source hip offset × (target hip height / source hip height).
- Remove horizontal travel: subtract the hip drift from first to last frame, linearly.
- Keep quaternion signs continuous between keys; linear interpolation.
- Unmapped bones (tail, ears, hair, twist) get the file's own pose.

## Pitfalls

- Extra spine bones: map spine/chest/upperChest by count; unmapped middle bones stay at rest
  (world-space retarget absorbs it). Spreading the rotation over several bones would be smoother.
- Missing shoulders: their rotation ends up in the upper arm (fine with world-space retarget).
- Digitigrade legs: 4 segments; no reliable auto-detection. Warn the user.
- FBX: 0.01 unit scale and 90° X rotation on import. Compare positions as ratios.
- Facing: detect, never assume. The prototype's avatar faced +Y in armature space; Mixamo faces -Y.
