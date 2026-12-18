# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for the built-in poses (motion/poses.py, motion/actions.py, motion/props.py).

Builds a Mixamo-named rig the way the FBX importer leaves it (Y-up bone data in cm, object
turned 90° about X and scaled 0.01, T-pose, facing -Y), with an unmapped tail, makes the
built-in action of every contract animation and checks the poses in the character's terms.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/poses_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
"""

import importlib.util
import math
import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "factorio_avatar_baker"
PREFIX = "mixamorig:"

# Character axes (right, forward, up) in the bone data's space: Mixamo FBX data is Y-up,
# facing +Z, so the character's right is -X.
RIGHT, FORWARD, UP = Vector((-1, 0, 0)), Vector((0, 0, 1)), Vector((0, 1, 0))
CM = 100.0


def load_package():
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


def data_point(r, f, u):
    """Character coordinates in metres → bone data space (cm)."""
    return (RIGHT * r + FORWARD * f + UP * u) * CM


def joints():
    """``{mixamo name: (parent, head in character metres)}``, T-pose."""
    j = {
        "Hips": (None, (0, 0, 0.95)),
        "Spine": ("Hips", (0, 0, 1.05)),
        "Spine1": ("Spine", (0, 0, 1.15)),
        "Spine2": ("Spine1", (0, 0, 1.27)),
        "Neck": ("Spine2", (0, 0, 1.45)),
        "Head": ("Neck", (0, 0, 1.52)),
        "HeadTop_End": ("Head", (0, 0, 1.70)),
    }
    for side, s in (("Left", -1), ("Right", 1)):
        j.update(
            {
                f"{side}Shoulder": ("Spine2", (0.05 * s, 0, 1.40)),
                f"{side}Arm": (f"{side}Shoulder", (0.17 * s, 0, 1.40)),
                f"{side}ForeArm": (f"{side}Arm", (0.45 * s, 0, 1.40)),
                f"{side}Hand": (f"{side}ForeArm", (0.70 * s, 0, 1.40)),
                f"{side}UpLeg": ("Hips", (0.09 * s, 0, 0.90)),
                f"{side}Leg": (f"{side}UpLeg", (0.09 * s, 0, 0.50)),
                f"{side}Foot": (f"{side}Leg", (0.09 * s, 0, 0.08)),
                f"{side}ToeBase": (f"{side}Foot", (0.09 * s, 0.13, 0.01)),
                f"{side}Toe_End": (f"{side}ToeBase", (0.09 * s, 0.20, 0.01)),
            }
        )
        fingers = (
            ("Thumb", 0.03, -0.02),
            ("Index", 0.02, 0.0),
            ("Middle", 0.0, 0.0),
            ("Ring", -0.02, 0.0),
            ("Pinky", -0.04, 0.0),
        )
        for finger, forward, down in fingers:
            parent = f"{side}Hand"
            for n in range(1, 5):
                name = f"{side}Hand{finger}{n}"
                j[name] = (parent, ((0.75 + 0.03 * n) * s, forward, 1.40 + down))
                parent = name
    j["Tail"] = ("Hips", (0, -0.10, 0.93))
    j["TailTip"] = ("Tail", (0, -0.40, 0.80))
    return j


def make_rig():
    data = bpy.data.armatures.new("Armature")
    obj = bpy.data.objects.new("Armature", data)
    bpy.context.scene.collection.objects.link(obj)
    obj.rotation_euler = (math.radians(90), 0, 0)
    obj.scale = (0.01, 0.01, 0.01)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    table = joints()

    def name_of(n):
        return n if n.startswith("Tail") else PREFIX + n

    children = {}
    for name, (parent, _head) in table.items():
        children.setdefault(parent, []).append(name)
    for name, (_parent, head) in table.items():
        bone = data.edit_bones.new(name_of(name))
        bone.head = data_point(*head)
        kids = children.get(name)
        if kids:
            tail = data_point(*table[kids[0]][1])
        else:
            parent_head = data_point(*table[table[name][0]][1])
            tail = bone.head + (bone.head - parent_head).normalized() * 3.0
        bone.tail = tail
    for name, (parent, _head) in table.items():
        if parent:
            data.edit_bones[name_of(name)].parent = data.edit_bones[name_of(parent)]
    bpy.ops.object.mode_set(mode="OBJECT")
    mesh = bpy.data.objects.new("Body", bpy.data.meshes.new("Body"))
    bpy.context.scene.collection.objects.link(mesh)
    mesh.modifiers.new("Armature", "ARMATURE").object = obj
    return obj


def character(obj, vector):
    """An armature-space point as (right, forward, up) metres."""
    return Vector((vector.dot(RIGHT), vector.dot(FORWARD), vector.dot(UP))) / CM


def head_at(obj, mixamo_name):
    return character(obj, obj.pose.bones[PREFIX + mixamo_name].head)


def play(obj, action, time):
    from factorio_avatar_baker.motion.actions import assign_action

    assign_action(obj, action)
    frame = math.floor(time)
    bpy.context.scene.frame_set(frame, subframe=time - frame)


def angle_deg(a, b):
    return math.degrees(a.angle(b))


def main():
    package = load_package()
    from factorio_avatar_baker.contract import animations as contract
    from factorio_avatar_baker.motion import actions as act
    from factorio_avatar_baker.motion import poses
    from factorio_avatar_baker.motion.props import SCENE_ACTIONS
    from factorio_avatar_baker.motion.sample import animation_sample_times

    package.register()
    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_poses_"))
    folder.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_homefile(use_empty=True)
    rig = make_rig()
    tail = rig.pose.bones["Tail"]
    tail.rotation_mode = "XYZ"
    tail.rotation_euler = (0.4, 0.0, 0.2)  # the file's own pose
    own_tail = tail.matrix_basis.copy()
    rig.pose.bones[PREFIX + "Head"].rotation_mode = "XYZ"  # Euler keys
    rig.pose.bones[PREFIX + "LeftHand"].rotation_mode = "AXIS_ANGLE"  # axis-angle keys

    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    assert bpy.ops.factorio_avatar_baker.make_builtin_poses() == {"FINISHED"}

    # The detected character frame matches the FBX layout.
    frame = act.Rig(rig).frame
    for column, expected in zip(frame.col, (RIGHT, FORWARD, UP), strict=True):
        assert (Vector(column) - expected).length < 1e-6, (frame, expected)

    builtins = poses.builtins()
    assert set(builtins) == {*poses.ACTION_ANIMATIONS, "mining_with_tool@mech"}, set(builtins)
    made = {}
    for key, builtin in builtins.items():
        action = act.find_builtin_action(rig, key)
        assert action is not None, key
        assert action.is_action_layered and len(action.slots) == 1, key
        assert action.use_fake_user
        assert tuple(action.frame_range) == builtin.frame_range, (key, action.frame_range)
        bag = action.layers[0].strips[0].channelbag(action.slots[0])
        paths = {fcurve.data_path for fcurve in bag.fcurves}
        assert not any('"Tail' in path for path in paths), key  # unmapped: not keyed
        assert any("rotation_euler" in path for path in paths)
        assert any("rotation_axis_angle" in path for path in paths)
        made[key] = action

    # Every animation of every tier resolves to an action; the flipped shadow shares
    # running_with_gun's.
    scene = bpy.context.scene
    for tier in contract.TIERS:
        for anim in tier.animations:
            action = act.action_for(scene, rig, tier.id, anim.name)
            assert action == made[poses.builtin_key(tier.id, anim.name)], (tier.id, anim.name)
    assert act.action_for(scene, rig, "none", contract.FLIPPED_SHADOW) == made["running_with_gun"]
    assert act.action_for(scene, rig, "mech", "mining_with_tool") == made["mining_with_tool@mech"]

    # Idle: arms hang down (from a T-pose rest), slightly out; the head is up.
    play(rig, made["idle"], 1.0)
    for side, sign in (("Left", -1), ("Right", 1)):
        arm = head_at(rig, f"{side}ForeArm") - head_at(rig, f"{side}Arm")
        assert angle_deg(arm, Vector((0, 0, -1))) < 15, (side, arm)
        assert arm.x * sign > 0, (side, arm)  # away from the body
        leg = head_at(rig, f"{side}Foot") - head_at(rig, f"{side}UpLeg")
        assert angle_deg(leg, Vector((0, 0, -1))) < 8, (side, leg)
    assert head_at(rig, "HeadTop_End").z > 1.6
    # Tail keeps the file's own pose.
    for row_a, row_b in zip(tail.matrix_basis, own_tail, strict=True):
        assert (Vector(row_a) - Vector(row_b)).length < 1e-6

    # Running: left foot forward a quarter in, right foot forward at three quarters.
    running = contract.animation("none", "running")
    start, end = made["running"].frame_range
    quarter = start + (end - start) * 0.25
    play(rig, made["running"], quarter)
    assert head_at(rig, "LeftLeg").y > 0.1 > head_at(rig, "RightLeg").y
    assert head_at(rig, "RightHand").y > 0.2 > head_at(rig, "LeftHand").y  # arms swing against
    play(rig, made["running"], start + (end - start) * 0.75)
    assert head_at(rig, "RightLeg").y > 0.1 > head_at(rig, "LeftLeg").y
    # The loop ends on its start pose.
    play(rig, made["running"], start)
    first = {pb.name: pb.matrix.copy() for pb in rig.pose.bones}
    play(rig, made["running"], end)
    for pb in rig.pose.bones:
        assert (pb.matrix.translation - first[pb.name].translation).length < 1e-3, pb.name
    assert len(animation_sample_times(made["running"].frame_range, running)) == 22

    # Gun: the right forearm points forward, roughly level.
    play(rig, made["idle_with_gun"], 1.0)
    forearm = head_at(rig, "RightHand") - head_at(rig, "RightForeArm")
    assert angle_deg(forearm, Vector((0, 1, 0))) < 25, forearm

    # Mining: hands over the head while winding up, low and forward at the hit frame.
    mining = contract.animation("none", "mining_with_tool")
    times = animation_sample_times(made["mining_with_tool"].frame_range, mining)
    hit = times[mining.particle_frames[0] - 1]
    play(rig, made["mining_with_tool"], hit)
    hand_hit = head_at(rig, "RightHand")
    assert hand_hit.y > 0.2 and hand_hit.z < 1.2, hand_hit
    start, end = made["mining_with_tool"].frame_range
    windup = hit - 0.2 * (end - start)  # 80 % of the way from the last hit to this one
    play(rig, made["mining_with_tool"], windup)
    assert head_at(rig, "RightHand").z > head_at(rig, "Head").z, head_at(rig, "RightHand")

    # Take-off ends lifted; landing ends on the ground where the gun idle starts.
    take_off = made["take_off"]
    play(rig, take_off, take_off.frame_range[0])
    hips_ground = head_at(rig, "Hips").z
    play(rig, take_off, take_off.frame_range[1])
    lift = head_at(rig, "Hips").z - hips_ground
    assert 0.3 < lift < 0.7, lift
    play(rig, made["landing"], made["landing"].frame_range[1])
    assert abs(head_at(rig, "Hips").z - hips_ground) < 1e-3

    # The user's pick wins; empty is the built-in again.
    clip = bpy.data.actions.new("My run")
    getattr(scene, SCENE_ACTIONS).running_with_gun = clip
    assert act.action_for(scene, rig, "none", "running_with_gun") == clip
    assert act.action_for(scene, rig, "none", contract.FLIPPED_SHADOW) == clip
    assert act.action_for(scene, rig, "mech", "running_with_gun") == clip
    clip.use_fake_user = True

    # Saved with the file.
    path = folder / "poses.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.read_homefile(use_empty=True)
    bpy.ops.wm.open_mainfile(filepath=str(path))
    scene = bpy.context.scene
    rig = bpy.data.objects["Armature"]
    assert getattr(scene, SCENE_ACTIONS).running_with_gun == bpy.data.actions["My run"]
    assert getattr(scene, SCENE_ACTIONS).idle is None
    assert act.action_for(scene, rig, "none", "idle") == act.find_builtin_action(rig, "idle")

    # Re-making replaces, never duplicates.
    count = len(bpy.data.actions)
    act.make_builtin_actions(rig)
    assert len(bpy.data.actions) == count

    package.unregister()
    assert not hasattr(bpy.types.Scene, SCENE_ACTIONS)
    print("ALL CHECKS PASSED", bpy.app.version_string)


if __name__ == "__main__":
    # os._exit: the PyPI bpy module can hang at interpreter exit.
    try:
        main()
    except BaseException:
        traceback.print_exc()
        code = 1
    else:
        code = 0
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
