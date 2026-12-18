# SPDX-License-Identifier: GPL-3.0-or-later
"""Known name tables, armature pick and the stored map, without Blender (stand-in objects)."""

from types import SimpleNamespace

import pytest
from factorio_avatar_baker.contract import humanoid
from factorio_avatar_baker.rig import bone_map as bm


@pytest.mark.parametrize("table", [bm.MIXAMO, bm.CATS], ids=["mixamo", "cats"])
def test_tables_cover_every_humanoid_bone_but_jaw(table):
    assert set(table) == set(humanoid.BONES) - {"jaw"}
    assert len(set(table.values())) == len(table), "two humanoid bones share a name"


def test_mixamo_names():
    assert bm.MIXAMO["leftUpperArm"] == "LeftArm"
    assert bm.MIXAMO["rightLowerLeg"] == "RightLeg"
    assert bm.MIXAMO["upperChest"] == "Spine2"
    assert bm.MIXAMO["leftThumbMetacarpal"] == "LeftHandThumb1"
    assert bm.MIXAMO["rightLittleDistal"] == "RightHandPinky3"


def test_cats_names():
    assert bm.CATS["leftLowerArm"] == "Left elbow"
    assert bm.CATS["rightFoot"] == "Right ankle"
    assert bm.CATS["leftThumbMetacarpal"] == "Thumb0_L"
    assert bm.CATS["rightIndexDistal"] == "IndexFinger3_R"


# The prototype rig's names, exactly as listed in the issue (#55).
PROTOTYPE_RIG = {
    "hips": "hips",
    "spine": "spine",
    "chest": "chest",
    "neck": "neck",
    "head": "Head",
}
for _word, _tag in (("Left", "L"), ("Right", "R")):
    _side = _word.lower()
    PROTOTYPE_RIG.update(
        {
            f"{_side}UpperLeg": f"upper_leg_{_tag}",
            f"{_side}LowerLeg": f"lower_leg_{_tag}",
            f"{_side}Foot": f"foot_{_tag}",
            f"{_side}Toes": f"{_word} Toes",
            f"{_side}Shoulder": f"shoulder_{_tag}",
            f"{_side}UpperArm": f"upper_arm_{_tag}",
            f"{_side}LowerArm": f"lower_arm_{_tag}",
            f"{_side}Hand": f"Hand.{_tag}",
            f"{_side}ThumbMetacarpal": f"{_word} Thumb Proximal",
            f"{_side}ThumbProximal": f"{_word} Thumb Intermediate",
            f"{_side}ThumbDistal": f"{_word} Thumb Distal",
        }
    )
    for _finger in ("Index", "Middle", "Ring", "Little"):
        for _part in ("Proximal", "Intermediate", "Distal"):
            PROTOTYPE_RIG[f"{_side}{_finger}{_part}"] = f"{_word} {_finger} {_part}"


def test_prototype_table_is_the_issue_list():
    assert dict(bm.PROTOTYPE) == PROTOTYPE_RIG
    assert set(bm.PROTOTYPE) == set(humanoid.BONES) - {"jaw", "upperChest", "leftEye", "rightEye"}
    assert len(set(bm.PROTOTYPE.values())) == len(bm.PROTOTYPE)


def test_known_map_maps_a_prototype_rig_fully():
    names = list(PROTOTYPE_RIG.values()) + ["Armature", "Hair_1", "Left Ear"]
    table, mapping = bm.known_map(names)
    assert table == "prototype"
    assert mapping == PROTOTYPE_RIG
    assert humanoid.missing_required(mapping) == ()


@pytest.mark.parametrize("prefix", ["", "mixamorig:", "mixamorig1:", "mixamorig12:"])
def test_known_map_maps_a_mixamo_rig_fully(prefix):
    names = [prefix + name for name in bm.MIXAMO.values()] + [prefix + "HeadTop_End"]
    table, mapping = bm.known_map(names)
    assert table == "mixamo"
    assert mapping == {bone: prefix + name for bone, name in bm.MIXAMO.items()}
    assert humanoid.missing_required(mapping) == ()


def test_known_map_picks_the_table_with_more_required_bones():
    names = ["Hips", "Spine", "Neck", "Head", "Left arm", "Left elbow", "Left wrist"]
    table, mapping = bm.known_map(names)
    assert table == "cats"
    assert mapping["leftUpperArm"] == "Left arm"
    assert mapping["hips"] == "Hips"


def test_known_map_is_exact():
    assert bm.known_map(["HIPS", "Spine ", "Mixamorig:Hips", "left_arm", "hand.L"]) == (None, {})


def test_first_mixamo_namespace_wins():
    _, mapping = bm.known_map(["mixamorig:Hips", "mixamorig1:Hips"])
    assert mapping == {"hips": "mixamorig:Hips"}


# --- armature pick -------------------------------------------------------------------


class Armature:
    """Hashable by identity, like a Blender object."""

    type = "ARMATURE"

    def __init__(self, name, bones):
        self.name = name
        self.data = SimpleNamespace(bones=[None] * bones)


def armature(name, bones=1):
    return Armature(name, bones)


def mesh(*targets, parent=None, parent_type="OBJECT"):
    modifiers = [SimpleNamespace(type="ARMATURE", object=target) for target in targets]
    modifiers.append(SimpleNamespace(type="SUBSURF", object=None))
    return SimpleNamespace(type="MESH", modifiers=modifiers, parent=parent, parent_type=parent_type)


def test_pick_armature_with_most_skinned_meshes():
    body, props_rig = armature("Body", bones=10), armature("Props", bones=50)
    objects = [props_rig, body, mesh(body), mesh(body), mesh(props_rig), mesh(None)]
    assert bm.skinned_mesh_counts(objects) == {body: 2, props_rig: 1}
    assert bm.pick_armature(objects) is body


def test_armature_parent_counts_without_a_modifier():
    body, other = armature("Body"), armature("Other")
    objects = [
        body,
        other,
        mesh(parent=body, parent_type="ARMATURE"),
        mesh(parent=body, parent_type="ARMATURE"),
        mesh(other),
        mesh(parent=other),  # plain object parent: doesn't deform
    ]
    assert bm.skinned_mesh_counts(objects) == {body: 2, other: 1}
    # A modifier and an armature parent on the same mesh count once.
    assert bm.skinned_mesh_counts([body, mesh(body, parent=body, parent_type="ARMATURE")]) == {
        body: 1
    }


def test_pick_ties_go_to_more_bones_then_name():
    a, b, c = armature("B", bones=5), armature("A", bones=5), armature("C", bones=9)
    assert bm.pick_armature([a, b]) is b
    assert bm.pick_armature([a, b, c]) is c
    assert bm.pick_armature([a, b, c, mesh(a)]) is a


def test_pick_without_armature():
    assert bm.pick_armature([mesh()]) is None


# --- stored map (attribute access only) ----------------------------------------------


class Props:
    """Like the registered property group: every humanoid bone an attribute, default ""."""

    def __init__(self):
        for bone in humanoid.BONES:
            setattr(self, bone, "")

    def __getitem__(self, key):
        raise KeyError(key)  # Blender 5.0: registered properties aren't ID properties


class Bones(list):
    def __contains__(self, name):
        return any(bone.name == name for bone in self)


def rig(names):
    data = SimpleNamespace(bones=Bones(SimpleNamespace(name=n) for n in names))
    setattr(data, bm.PROPERTY, Props())
    return SimpleNamespace(name="Armature", type="ARMATURE", data=data)


def test_apply_and_read_back():
    obj = rig(["mixamorig:" + name for name in bm.MIXAMO.values()])
    table, mapping = bm.apply_known_map(obj)
    assert table == "mixamo"
    assert bm.read_map(obj) == mapping == bm.read_map(obj.data)
    assert list(bm.read_map(obj)) == [b for b in humanoid.BONES if b in mapping]
    assert bm.missing_required(obj) == ()


def test_missing_required_lists_unmapped_and_vanished_bones():
    obj = rig(["Hips", "Spine", "Head", "LeftArm"])
    bm.write_map(obj, {"hips": "Hips", "spine": "Spine", "head": "Gone", "leftUpperArm": "LeftArm"})
    assert bm.missing_required(obj) == tuple(
        b for b in humanoid.REQUIRED if b not in {"hips", "spine", "leftUpperArm"}
    )
    assert "head" in bm.missing_required(obj)
    assert bm.read_map(obj)["head"] == "Gone"  # kept, only reported


def test_write_map_replaces_and_rejects_unknown_bones():
    obj = rig(["Hips"])
    bm.write_map(obj, {"hips": "Hips", "spine": "Spine"})
    bm.write_map(obj, {"hips": "Hips"})
    assert bm.read_map(obj) == {"hips": "Hips"}
    with pytest.raises(KeyError):
        bm.write_map(obj, {"tail": "Tail"})
