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

## VRM add-on humanoid data

Source: VRM Add-on for Blender 4.10.6 (https://github.com/saturday06/VRM-Addon-for-Blender,
`editor/extension.py`, `editor/vrm0/property_group.py`, `editor/vrm1/property_group.py`,
`editor/property_group.py`).

Everything hangs off the **armature data** (`bpy.types.Armature`), as
`armature.data.vrm_addon_extension` (`ext` below):

| | VRM 0.x | VRM 1.0 |
|---|---|---|
| Active when | `ext.spec_version == "0.0"` | `ext.spec_version == "1.0"` (default) |
| Bone list | `ext.vrm0.humanoid.human_bones`: a **collection** | `ext.vrm1.humanoid.human_bones`: a **group with one pointer per bone** |
| VRM bone name | `item.bone` (spec camelCase: `leftUpperArm`) | attribute name, snake_case: `.left_upper_arm`; `human_bone_name_to_human_bone()` → `{HumanBoneName enum: item}`, enum `.value` is camelCase |
| Armature bone | `item.node.bone_name` | `.left_upper_arm.node.bone_name` |
| Thumb names | `ThumbProximal / Intermediate / Distal` | `ThumbMetacarpal / Proximal / Distal` (0.x Proximal = 1.0 Metacarpal, 0.x Intermediate = 1.0 Proximal) |

- `node.bone_name` is a getter: what is **stored** is `node.bone_uuid`, matching
  `bone.vrm_addon_extension.uuid` on a `bpy.types.Bone` of the same armature. Renaming a bone
  keeps the map. Unmapped: `bone_uuid == ""`.
- `spec_version` is an enum, stored as an int: 0 = `"0.0"`, 1 = `"1.0"`, 2 = `"KHR_character"`
  (experimental, ignore). Not stored until set: missing = `"1.0"`.
- Import fills **both** groups (0.x → its 1.0 group with the thumb shift above, and back).
  After edits in the add-on's panel only the group of `spec_version` is reliable: read that one.
- The 1.0 group also stores plain settings next to the bones (`initial_automatic_bone_assignment`).
- Add-on versions before 2.3.27 stored an object link (`link_to_bone`) instead of
  `bone_uuid`; the add-on migrates that when it loads the file. Without the add-on such
  files read as unmapped: fall back to the name tables.
- Stored data is readable **without the add-on enabled**: on 4.5 as `id["vrm_addon_extension"]`;
  on 5.x through `id.bl_system_properties_get()` (since 5.0 registered properties are no longer
  `id[...]` while registered; 5.1 reads files saved by 4.5 that way too).

Reader (tested headless with `bpy` 4.5.18 and 5.1.2 from PyPI and the add-on from source:
imported the add-on's own `basic_armature.vrm` (0.x) and `basic_armature_vrm1.vrm` (1.0) test
files, 53 bones each, and built 0.x and 1.0 maps through the add-on's scripting API; same result
as the add-on's own `bone_name`, with the add-on enabled and after reopening the files with it
disabled, and 4.5 files reopened in 5.1):

```python
def _stored(owner):
    """Properties the add-on stored on an ID or bone (Blender 4.5 and 5.x)."""
    get = getattr(owner, "bl_system_properties_get", None)  # 5.0+
    stored = get() if get else owner
    return stored or {}


# VRM 0.x thumb names -> VRM 1.0 (the add-on migrates them the same way)
VRM0_THUMB = {"ThumbProximal": "ThumbMetacarpal", "ThumbIntermediate": "ThumbProximal"}


def vrm_addon_humanoid(armature_data):
    """{VRM 1.0 bone name: armature bone name} set by the VRM add-on, or {}.

    Reads stored data, so the add-on does not need to be installed or enabled.
    """
    ext = _stored(armature_data).get("vrm_addon_extension")
    if not ext:
        return {}
    uuid_to_bone = {}
    for bone in armature_data.bones:
        uuid = _stored(bone).get("vrm_addon_extension", {}).get("uuid")
        if uuid:
            uuid_to_bone[uuid] = bone.name

    pairs = []  # (VRM bone name, bone uuid)
    if ext.get("spec_version", 1) == 0:  # enum stored as int: 0 = "0.0", 1 = "1.0"
        for item in ext.get("vrm0", {}).get("humanoid", {}).get("human_bones", []):
            name = item.get("bone", "")
            for old, new in VRM0_THUMB.items():
                if name.endswith(old):
                    name = name[: -len(old)] + new
            pairs.append((name, item.get("node", {}).get("bone_uuid")))
    else:
        bones = ext.get("vrm1", {}).get("humanoid", {}).get("human_bones", {})
        for key, item in bones.items():  # snake_case keys: left_upper_arm
            if hasattr(item, "get"):  # skip plain settings stored alongside
                head, *rest = key.split("_")
                name = head + "".join(word.title() for word in rest)
                pairs.append((name, item.get("node", {}).get("bone_uuid")))
    return {name: uuid_to_bone[uuid] for name, uuid in pairs if uuid in uuid_to_bone}
```

The keys come out as the names in `contract/humanoid.py`. With the add-on enabled, the RNA
route gives the same map: `{k.value: hb.node.bone_name for k, hb in
ext.vrm1.humanoid.human_bones.human_bone_name_to_human_bone().items() if hb.node.bone_name}`
(or the `vrm0` collection plus the thumb shift).

Headless testing notes: enable the add-on with `bpy.ops.preferences.addon_enable` (plain
`register()` lacks its preferences); `read_factory_settings` disables it again, use
`read_homefile(use_empty=True)`; set `BLENDER_VRM_AUTOMATIC_LICENSE_CONFIRMATION=true` or files
with a restrictive licence import as `CANCELLED`; the add-on leaves a thread that keeps a
`bpy` process from exiting, so end test scripts with `os._exit`.

## Detection order (planned)

1. **VRM add-on data:** [above](#vrm-add-on-humanoid-data). Trust it when present.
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
