# SPDX-License-Identifier: GPL-3.0-or-later
"""Topology fallback, facing detection and the digitigrade check (rig/topology.py), no Blender.

Skeletons come from tests/fixtures/skeleton.py (random bone names); the same fixture runs in
real Blender in tests/blender/topology_check.py.
"""

import sys
from pathlib import Path

import pytest
from factorio_avatar_baker.contract import humanoid
from factorio_avatar_baker.rig import bone_map, detect
from factorio_avatar_baker.rig import topology as topo

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import skeleton  # noqa: E402

FACINGS = {"-Y": "-Y", "+Y": "+Y", "y_up": "+Z"}


def bones(**options):
    rig, expected = skeleton.build(**options)
    return [topo.Bone(*bone) for bone in rig], expected


def shape_map(**options):
    rig, expected = bones(**options)
    return topo.topology_map(rig), expected


@pytest.mark.parametrize("facing", FACINGS)
@pytest.mark.parametrize("seed", range(3))
def test_random_names_map_fully(facing, seed):
    result, expected = shape_map(seed=seed, facing=facing)
    assert result.mapping == expected
    assert not humanoid.missing_required(result.mapping)
    assert set(result.mapping) == set(humanoid.BONES) - {"jaw"}  # everything but the jaw
    assert result.facing == FACINGS[facing]
    assert result.digitigrade == ()


@pytest.mark.parametrize(
    "options",
    [
        {"arms": "A"},
        {"fingers": False},
        {"shoulders": False},
        {"neck": False},
        {"extras": False},
        {"split_pelvis": True},
        {"facing": "+Y", "arms": "A", "split_pelvis": True},
        {"facing": "y_up", "fingers": False, "shoulders": False, "neck": False},
    ],
    ids=lambda options: ",".join(f"{k}={v}" for k, v in options.items()),
)
def test_variants(options):
    result, expected = shape_map(**options)
    assert result.mapping == expected


def test_left_is_left_whichever_way_the_rig_faces():
    minus, expected = shape_map(facing="-Y")
    plus, _ = shape_map(facing="+Y")
    assert minus.mapping == plus.mapping == expected
    rig, _ = bones(facing="+Y")
    heads = {bone.name: bone.head for bone in rig}
    # Facing +Y the character's left hand is at -X.
    assert heads[plus.mapping["leftHand"]][0] < 0 < heads[plus.mapping["rightHand"]][0]


@pytest.mark.parametrize("facing", FACINGS)
def test_digitigrade_legs_warn(facing):
    result, expected = shape_map(digitigrade=True, facing=facing)
    assert result.digitigrade == ("left", "right")
    # The extra (metatarsal) segment stays unmapped; the foot is the bone on the ground.
    assert result.mapping == expected


def test_digitigrade_check_with_a_map_from_any_source():
    rig, expected = bones(digitigrade=True)
    assert topo.digitigrade_legs(rig, expected) == ("left", "right")
    plain, plain_expected = bones()
    assert topo.digitigrade_legs(plain, plain_expected) == ()
    assert topo.digitigrade_legs(rig, {}) == ()
    one_leg = {k: v for k, v in expected.items() if k != "rightUpperLeg"}
    assert topo.digitigrade_legs(rig, one_leg) == ("left",)


def test_long_twin_tails_are_not_arms():
    rig, expected = bones()
    heads = {bone.name: bone.head for bone in rig}
    hx, hy, hz = heads[expected["head"]]
    for sign, tag in ((1, "l"), (-1, "r")):
        parent = expected["head"]
        for index in range(6):  # down to the knees, farther than the arms reach
            top = (hx + sign * 0.1, hy + 0.08, hz + 0.1 - 0.22 * index)
            bottom = (top[0], top[1], top[2] - 0.22)
            rig.append(topo.Bone(f"tail_{tag}{index}", parent, top, bottom))
            parent = f"tail_{tag}{index}"
    assert topo.topology_map(rig).mapping == expected


def test_not_a_humanoid():
    chain = [topo.Bone("a", None, (0, 0, 0), (0, 0, 1))]
    chain += [
        topo.Bone(f"b{i}", "a" if i == 0 else f"b{i - 1}", (0, 0, i), (0, 0, i + 1))
        for i in range(5)
    ]
    assert topo.topology_map(chain) == topo.TopologyMap({}, None, ())
    assert topo.topology_map([]) == topo.TopologyMap({}, None, ())


def test_helper_and_non_deform_bones_are_skipped():
    rig, expected = bones(extras=False)
    # An IK-named helper between the upper arm and the lower arm, and a non-deform root.
    upper, lower = expected["leftUpperArm"], expected["leftLowerArm"]
    helper = topo.Bone("upper_arm_twist.L", upper, (0.3, 0, 1.42), (0.35, 0, 1.42))
    rig = [b if b.name != lower else topo.Bone(b.name, helper.name, b.head, b.tail) for b in rig]
    rig = [topo.Bone("Root", None, (0, 0, 0), (0, 0.1, 0), deform=False), helper, *rig]
    hips = expected["hips"]
    rig = [b if b.name != hips else topo.Bone(b.name, "Root", b.head, b.tail) for b in rig]
    result = topo.topology_map(rig, detect._is_helper)
    assert result.mapping == expected


# --- in detection ---------------------------------------------------------------------


class FakeBone:
    def __init__(self, bone, by_name):
        self.name = bone.name
        self.head_local = bone.head
        self.tail_local = bone.tail
        self.use_deform = bone.deform
        self._parent = bone.parent
        self._by_name = by_name

    @property
    def parent(self):
        return self._by_name.get(self._parent)


class FakeArmature:
    def __init__(self, rig):
        by_name = {}
        self.bones = [FakeBone(bone, by_name) for bone in rig]
        by_name.update({bone.name: bone for bone in self.bones})


def test_armature_map_falls_back_to_topology():
    rig, expected = bones(seed=7, facing="+Y")
    assert detect.armature_map(FakeArmature(rig)) == (detect.TOPOLOGY, expected)


def test_names_still_win_when_they_map_every_required_bone():
    rig, expected = bones()
    rename = {name: bone_map.MIXAMO[bone] for bone, name in expected.items()}
    renamed = [
        topo.Bone(
            rename.get(b.name, b.name), rename.get(b.parent, b.parent), b.head, b.tail, b.deform
        )
        for b in rig
    ]
    source, mapping = detect.armature_map(FakeArmature(renamed))
    assert source == "mixamo"
    assert mapping == {bone: bone_map.MIXAMO[bone] for bone in expected}


def test_topology_beats_names_that_miss_required_bones():
    rig, expected = bones()
    # Only the hips has a known name: names map one required bone, the shape maps all.
    renamed = [
        topo.Bone(
            "Hips" if b.name == expected["hips"] else b.name,
            "Hips" if b.parent == expected["hips"] else b.parent,
            b.head,
            b.tail,
            b.deform,
        )
        for b in rig
    ]
    source, mapping = detect.armature_map(FakeArmature(renamed))
    assert source == detect.TOPOLOGY
    assert mapping == {**expected, "hips": "Hips"}


def test_bones_without_positions_skip_topology():
    class Plain:
        def __init__(self, name):
            self.name = name

    class Data:
        bones = [Plain(f"b{i}") for i in range(60)]

    assert topo.bones_from_armature(Data()) == []
    assert detect.armature_map(Data()) == (None, {})


def test_digitigrade_legs_on_an_armature():
    rig, expected = bones(digitigrade=True)
    assert detect.digitigrade_legs(FakeArmature(rig), expected) == ("left", "right")
