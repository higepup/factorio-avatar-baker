# SPDX-License-Identifier: GPL-3.0-or-later
"""Name normalisation and the naming-scheme tables (rig/detect.py), without Blender."""

import pytest
from factorio_avatar_baker.contract import humanoid
from factorio_avatar_baker.rig import bone_map as bm
from factorio_avatar_baker.rig import detect


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("mixamorig:LeftForeArm", ("left", "fore arm")),
        ("mixamorig1_Hips", (None, "hips")),
        ("HIPS", (None, "hips")),
        ("Hand.L", ("left", "hand")),
        ("upper_arm_R", ("right", "upper arm")),
        ("Left Index Proximal", ("left", "index proximal")),
        ("LeftEye", ("left", "eye")),
        ("Thumb0_L", ("left", "thumb 0")),
        ("lShldrBend", ("left", "shldr bend")),
        ("rCollar", ("right", "collar")),
        ("spine_01", (None, "spine 01")),
        ("Spine1", (None, "spine 1")),
        ("DEF-spine.001", (None, "spine 001")),
        ("Bip01 L Toe0", ("left", "toe 0")),
        ("ValveBiped.Bip01_R_Finger01", ("right", "finger 01")),
        ("J_Bip_C_UpperChest", (None, "upper chest")),
        ("J_Adj_L_FaceEye", ("left", "face eye")),
        ("左足D", ("left", "足 d")),
        ("右親指１", ("right", "親指 1")),  # full-width digit
        ("上半身２", (None, "上半身 2")),
        ("Bip01", (None, "bip 01")),  # the Biped root itself keeps its name
    ],
)
def test_normalise(name, expected):
    assert detect.normalise(name) == expected


@pytest.mark.parametrize(
    "name",
    [
        "左足ＩＫ",  # full-width IK
        "左つま先IK",
        "右腕捩",
        "左手捩2",
        "ik_hand_l",
        "upperarm_twist_01_l",
        "lShldrTwist",
        "ORG-spine",
        "MCH-thigh_parent.L",
        "WGT-hand_ik.L",
        "",
        "_",
    ],
)
def test_helper_bones_are_skipped(name):
    assert detect.normalise(name) is None


@pytest.mark.parametrize(("name", "table"), detect.SCHEMES, ids=[n for n, _ in detect.SCHEMES])
def test_every_scheme_has_the_required_bones_and_unique_keys(name, table):
    assert set(humanoid.REQUIRED) <= set(table)
    assert list(table) == [bone for bone in humanoid.BONES if bone in table]
    for left, right in humanoid.PAIRS:
        assert table.get(left) == table.get(right)
    firsts = [(humanoid.side(bone), keys[0]) for bone, keys in table.items()]
    assert len(set(firsts)) == len(firsts), f"{name}: two bones share a first candidate"


def _sided(center: dict, left: dict, right: dict) -> dict:
    """``{humanoid bone: name}`` from centre names and left/right names by side-less part."""
    names = dict(center)
    for side, part_names in (("left", left), ("right", right)):
        for part, name in part_names.items():
            names[side + part] = name
    return names


def _required(names: dict) -> dict:
    return {bone: names[bone] for bone in humanoid.REQUIRED}


# One rig per scheme: {humanoid bone: bone name} for the required bones, plus extra bones a
# real rig of that kind carries (roots, helpers, IK, twist, fingers...) that must not map.
RIGS = {
    "mixamo": (
        _sided(
            {"hips": "mixamorig_Hips", "spine": "mixamorig_Spine", "head": "mixamorig_Head"},
            *(
                {
                    "UpperArm": f"mixamorig_{s}Arm",
                    "LowerArm": f"mixamorig_{s}ForeArm",
                    "Hand": f"mixamorig_{s}Hand",
                    "UpperLeg": f"mixamorig_{s}UpLeg",
                    "LowerLeg": f"mixamorig_{s}Leg",
                    "Foot": f"mixamorig_{s}Foot",
                }
                for s in ("Left", "Right")
            ),
        ),
        ["mixamorig_Spine1", "mixamorig_Spine2", "mixamorig_HeadTop_End", "Armature"],
    ),
    "cats": (
        _sided(
            {"hips": "hips", "spine": "spine", "head": "head"},
            *(
                {
                    "UpperArm": f"{s}_arm",
                    "LowerArm": f"{s}_elbow",
                    "Hand": f"{s}_wrist",
                    "UpperLeg": f"{s}_leg",
                    "LowerLeg": f"{s}_knee",
                    "Foot": f"{s}_ankle",
                }
                for s in ("left", "right")
            ),
        ),
        ["chest", "neck", "thumb0_l", "eye_r", "Hair_1", "Breast_L"],
    ),
    "prototype": (
        _sided(
            {"hips": "Hips", "spine": "Spine", "head": "Head"},
            *(
                {
                    "UpperArm": f"{s}UpperArm",
                    "LowerArm": f"{s}LowerArm",
                    "Hand": f"{s}Hand",
                    "UpperLeg": f"{s}UpperLeg",
                    "LowerLeg": f"{s}LowerLeg",
                    "Foot": f"{s}Foot",
                }
                for s in ("Left", "Right")
            ),
        ),
        ["Chest", "UpperChest", "Neck", "LeftThumbProximal", "Tail", "Ear.L"],
    ),
    # The contract's own (VRM 1.0) names; the thumbs make it beat the Unity reading.
    "vrm": (
        {bone: bone for bone in humanoid.REQUIRED},
        [
            f"{side}Thumb{joint}"
            for side in ("left", "right")
            for joint in ("Metacarpal", "Proximal", "Distal")
        ]
        + ["chest", "neck", "Tail"],
    ),
    "vroid": (
        _sided(
            {"hips": "J_Bip_C_Hips", "spine": "J_Bip_C_Spine", "head": "J_Bip_C_Head"},
            *(
                {
                    "UpperArm": f"J_Bip_{s}_UpperArm",
                    "LowerArm": f"J_Bip_{s}_LowerArm",
                    "Hand": f"J_Bip_{s}_Hand",
                    "UpperLeg": f"J_Bip_{s}_UpperLeg",
                    "LowerLeg": f"J_Bip_{s}_LowerLeg",
                    "Foot": f"J_Bip_{s}_Foot",
                }
                for s in ("L", "R")
            ),
        ),
        ["Root", "J_Bip_C_Chest", "J_Bip_L_Thumb1", "J_Sec_Hair1_01", "J_Adj_L_FaceEye"],
    ),
    "mmd": (
        _sided(
            {"hips": "下半身", "spine": "上半身", "head": "頭"},
            *(
                {
                    "UpperArm": f"{s}腕",
                    "LowerArm": f"{s}ひじ",
                    "Hand": f"{s}手首",
                    "UpperLeg": f"{s}足D",
                    "LowerLeg": f"{s}ひざD",
                    "Foot": f"{s}足首D",
                }
                for s in ("左", "右")
            ),
        ),
        # The non-D leg bones, IK, twist and MMD control bones must not win.
        [
            "全ての親",
            "センター",
            "グルーブ",
            "腰",
            "上半身2",
            "首",
            "左肩P",
            "左肩",
            "左肩C",
            "左腕捩",
            "左手捩",
            "右腕捩1",
            "左足",
            "左ひざ",
            "左足首",
            "右足",
            "右ひざ",
            "右足首",
            "腰キャンセル左",
            "左足ＩＫ",
            "右足ＩＫ",
            "左つま先ＩＫ",
            "左足IK親",
            "左親指０",
            "両目",
        ],
    ),
    "rigify": (
        _sided(
            {"hips": "DEF-spine", "spine": "DEF-spine.001", "head": "DEF-spine.006"},
            *(
                {
                    "UpperArm": f"DEF-upper_arm.{s}",
                    "LowerArm": f"DEF-forearm.{s}",
                    "Hand": f"DEF-hand.{s}",
                    "UpperLeg": f"DEF-thigh.{s}",
                    "LowerLeg": f"DEF-shin.{s}",
                    "Foot": f"DEF-foot.{s}",
                }
                for s in ("L", "R")
            ),
        ),
        # Control, ORG and MCH bones of a generated rig share the plain names.
        [
            "root",
            "torso",
            "hips",
            "chest",
            "ORG-spine",
            "ORG-upper_arm.L",
            "MCH-forearm_ik.L",
            "upper_arm_fk.L",
            "upper_arm_ik.L",
            "hand_ik.L",
            "DEF-upper_arm.L.001",
            "DEF-forearm.L.001",
            "DEF-thigh.L.001",
            "DEF-spine.004",
            "DEF-thumb.01.L",
            "DEF-palm.01.L",
        ],
    ),
    "biped": (
        _sided(
            {
                "hips": "ValveBiped.Bip01_Pelvis",
                "spine": "ValveBiped.Bip01_Spine",
                "head": "ValveBiped.Bip01_Head1",
            },
            *(
                {
                    "UpperArm": f"ValveBiped.Bip01_{s}_UpperArm",
                    "LowerArm": f"ValveBiped.Bip01_{s}_Forearm",
                    "Hand": f"ValveBiped.Bip01_{s}_Hand",
                    "UpperLeg": f"ValveBiped.Bip01_{s}_Thigh",
                    "LowerLeg": f"ValveBiped.Bip01_{s}_Calf",
                    "Foot": f"ValveBiped.Bip01_{s}_Foot",
                }
                for s in ("L", "R")
            ),
        ),
        [
            "ValveBiped.Bip01",
            "ValveBiped.Bip01_Spine1",
            "ValveBiped.Bip01_Spine2",
            "ValveBiped.Bip01_Spine4",
            "ValveBiped.Bip01_Neck1",
            "ValveBiped.Bip01_L_Clavicle",
            "ValveBiped.Bip01_L_Finger0",
            "ValveBiped.Bip01_L_Finger01",
            "ValveBiped.Bip01_L_Toe0",
            "ValveBiped.forward",
        ],
    ),
    "unreal": (
        _sided(
            {"hips": "pelvis", "spine": "spine_01", "head": "head"},
            *(
                {
                    "UpperArm": f"upperarm_{s}",
                    "LowerArm": f"lowerarm_{s}",
                    "Hand": f"hand_{s}",
                    "UpperLeg": f"thigh_{s}",
                    "LowerLeg": f"calf_{s}",
                    "Foot": f"foot_{s}",
                }
                for s in ("l", "r")
            ),
        ),
        [
            "root",
            "spine_02",
            "spine_03",
            "spine_04",
            "spine_05",
            "neck_01",
            "neck_02",
            "clavicle_l",
            "upperarm_twist_01_l",
            "lowerarm_twist_01_l",
            "thigh_twist_01_r",
            "ik_foot_root",
            "ik_hand_l",
            "ik_hand_gun",
            "ball_l",
            "thumb_01_l",
            "index_metacarpal_l",
            "index_01_l",
        ],
    ),
    "daz": (
        _sided(
            {"hips": "hip", "spine": "abdomenLower", "head": "head"},
            *(
                {
                    "UpperArm": f"{s}ShldrBend",
                    "LowerArm": f"{s}ForearmBend",
                    "Hand": f"{s}Hand",
                    "UpperLeg": f"{s}ThighBend",
                    "LowerLeg": f"{s}Shin",
                    "Foot": f"{s}Foot",
                }
                for s in ("l", "r")
            ),
        ),
        [
            "Genesis8Female",
            "pelvis",
            "abdomenUpper",
            "chestLower",
            "chestUpper",
            "neckLower",
            "neckUpper",
            "lCollar",
            "lShldrTwist",
            "lForearmTwist",
            "lThighTwist",
            "rShldrTwist",
            "lMetatarsals",
            "lToe",
            "lCarpal1",
            "lThumb1",
            "lowerJaw",
            "lEye",
        ],
    ),
}


def test_rigs_cover_every_scheme():
    assert list(RIGS) == [name for name, _ in detect.SCHEMES]


@pytest.mark.parametrize("scheme", RIGS)
def test_scheme_maps_all_required_bones(scheme):
    names, extra = RIGS[scheme]
    required = _required(names)
    # Extras first, so a helper bone listed before the right one can't win by order.
    found, mapping = detect.detect_map(extra + list(required.values()))
    assert found == scheme
    assert _required(mapping) == required
    assert humanoid.missing_required(mapping) == ()


def test_mmd_prefers_d_bones_and_maps_optional_ones():
    _, mapping = detect.detect_map(RIGS["mmd"][1] + list(RIGS["mmd"][0].values()))
    assert mapping["leftUpperLeg"] == "左足D"
    assert mapping["leftShoulder"] == "左肩"
    assert mapping["chest"] == "上半身2"
    assert mapping["neck"] == "首"
    assert mapping["leftThumbMetacarpal"] == "左親指０"
    # Without D bones the plain leg bones map.
    _, plain = detect.detect_map(["下半身", "上半身", "頭", "左足", "左ひざ", "左足首", "左足ＩＫ"])
    assert plain["leftUpperLeg"] == "左足"
    assert plain["leftFoot"] == "左足首"


def test_optional_bones_of_other_schemes():
    _, rigify = detect.detect_map(RIGS["rigify"][1] + list(RIGS["rigify"][0].values()))
    assert rigify["neck"] == "DEF-spine.004"
    assert rigify["leftThumbMetacarpal"] == "DEF-thumb.01.L"
    assert "leftIndexProximal" not in rigify  # DEF-palm.01.L is a metacarpal, not a finger
    _, unreal = detect.detect_map(RIGS["unreal"][1] + list(RIGS["unreal"][0].values()))
    assert unreal["upperChest"] == "spine_05"
    assert unreal["chest"] == "spine_02"
    assert unreal["leftToes"] == "ball_l"
    assert unreal["leftIndexProximal"] == "index_01_l"
    _, biped = detect.detect_map(RIGS["biped"][1] + list(RIGS["biped"][0].values()))
    assert biped["upperChest"] == "ValveBiped.Bip01_Spine4"
    assert biped["leftThumbMetacarpal"] == "ValveBiped.Bip01_L_Finger0"
    assert biped["leftThumbProximal"] == "ValveBiped.Bip01_L_Finger01"
    _, daz = detect.detect_map(RIGS["daz"][1] + list(RIGS["daz"][0].values()))
    assert daz["upperChest"] == "chestUpper"
    assert daz["chest"] == "chestLower"
    assert daz["jaw"] == "lowerJaw"
    assert daz["leftShoulder"] == "lCollar"
    assert "rightShoulder" not in daz


@pytest.mark.parametrize(
    "rig",
    [
        "Bip01 Pelvis, Bip01 Spine, Bip01 Head, Bip01 L UpperArm, Bip01 R UpperArm, "
        "Bip01 L Forearm, Bip01 R Forearm, Bip01 L Hand, Bip01 R Hand, Bip01 L Thigh, "
        "Bip01 R Thigh, Bip01 L Calf, Bip01 R Calf, Bip01 L Foot, Bip01 R Foot",
        "hip, abdomen, head, lShldr, rShldr, lForeArm, rForeArm, lHand, rHand, lThigh, rThigh, "
        "lShin, rShin, lFoot, rFoot",
    ],
    ids=["3ds-max-biped", "daz-genesis-2"],
)
def test_older_variants(rig):
    _, mapping = detect.detect_map(rig.split(", "))
    assert humanoid.missing_required(mapping) == ()


def test_exact_tables_still_win():
    for name, table in bm.KNOWN_TABLES:
        names = list(table.values())
        assert detect.detect_map(names) == (name, dict(table))
    # The mixamorig: prefix keeps the exact path and the original names.
    names = ["mixamorig:" + name for name in bm.MIXAMO.values()]
    assert detect.detect_map(names) == bm.known_map(names)


def test_normalised_beats_a_partial_exact_match():
    # "Hips" is exact CATS/Mixamo, the rest only matches after normalisation.
    names = ["Hips", "spine", "HEAD"] + [
        f"{side}_{part}"
        for side in ("Left", "Right")
        for part in ("arm", "elbow", "wrist", "leg", "knee", "ankle")
    ]
    scheme, mapping = detect.detect_map(names)
    assert scheme == "cats"
    assert humanoid.missing_required(mapping) == ()
    assert mapping["leftLowerArm"] == "Left_elbow"


def test_contract_names_map_one_to_one():
    # A rig named exactly after contract/humanoid.py maps every bone to itself: VRM 1.0
    # ThumbProximal is not shifted to the metacarpal like Unity's "Thumb Proximal".
    scheme, mapping = detect.detect_map(list(humanoid.BONES))
    assert scheme == "vrm"
    assert mapping == {bone: bone for bone in humanoid.BONES}
    # Unity Humanoid names (Proximal/Intermediate/Distal thumbs) keep the shift.
    unity = ["Hips", "Spine", "Head"] + [
        f"{side}{part}"
        for side in ("Left", "Right")
        for part in ("UpperArm", "LowerArm", "Hand", "UpperLeg", "LowerLeg", "Foot")
    ] + [f"Left Thumb {joint}" for joint in ("Proximal", "Intermediate", "Distal")]
    scheme, mapping = detect.detect_map(unity)
    assert scheme == "prototype"
    assert mapping["leftThumbMetacarpal"] == "Left Thumb Proximal"
    assert mapping["leftThumbProximal"] == "Left Thumb Intermediate"


def test_unknown_names_map_nothing():
    assert detect.detect_map(["root", "Bone", "Bone.001", "Cube"]) == (None, {})
    assert detect.detect_map([]) == (None, {})


def test_an_armature_bone_maps_once():
    # Three names normalise alike: the first wins, and one bone never maps twice.
    index = detect.normalised_index(["Hand.L", "hand_l", "LeftHand"])
    assert index == {("left", "hand"): "Hand.L"}
    mapping = detect.match_scheme({"leftHand": ("hand",), "leftLowerArm": ("hand",)}, index)
    assert mapping == {"leftHand": "Hand.L"}


def test_quaternius_ual_names_map_with_the_unreal_scheme():
    # The Universal Animation Library rig (bundled clips): Unreal-style names, a root above
    # the pelvis, *_04_leaf_* finger tips and ball_leaf_* toe tips.
    names = ["root", "pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "Head"]
    for s in ("l", "r"):
        names += [f"{part}_{s}" for part in ("clavicle", "upperarm", "lowerarm", "hand")]
        for finger in ("index", "middle", "pinky", "ring", "thumb"):
            names += [f"{finger}_0{n}_{s}" for n in (1, 2, 3)] + [f"{finger}_04_leaf_{s}"]
        names += [f"{part}_{s}" for part in ("thigh", "calf", "foot", "ball", "ball_leaf")]
    scheme, mapping = detect.detect_map(names)
    assert scheme == "unreal"
    assert not humanoid.missing_required(mapping)
    assert len(mapping) == 52
    assert mapping["hips"] == "pelvis" and mapping["upperChest"] == "spine_03"
    assert mapping["head"] == "Head" and mapping["leftToes"] == "ball_l"
    assert mapping["rightThumbMetacarpal"] == "thumb_01_r"
    assert mapping["leftLittleDistal"] == "pinky_03_l"
    assert "root" not in mapping.values()
    assert not any("leaf" in name for name in mapping.values())
