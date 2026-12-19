# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for the gun hold (motion/poses.py ``PISTOL`` / ``RIFLE``).

Builds the Mixamo-named rig of ``poses_check.py`` (FBX layout, T-pose) with each hand bone
pointing at its middle finger, the render scene with the gun on the right hand
(``render/scene.py``), and checks where the left hand is relative to the gun prop:

- rifle: in every gun animation, at every sample, the left palm is on the barrel (within
  ``ON_BARREL`` of the barrel box, ahead of the right fist);
- pistol (the default): the left hand is nowhere near the gun.

Also: the panel setting defaults to pistol, ``action_for`` follows it for gun animations
only, and Make Built-in Poses makes the chosen hold's actions.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/rifle_hold_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
"""

import importlib.util
import math
import os
import sys
import traceback
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
PREFIX = "mixamorig:"

#: Left palm centre to the barrel box, metres: a hand on the barrel (palm and fingers are
#: a few centimetres thick).
ON_BARREL = 0.05
#: Pistol: the left palm stays at least this far from any part of the gun.
OFF_GUN = 0.20


def load_poses_check():
    spec = importlib.util.spec_from_file_location("fab_poses_check", HERE / "poses_check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_rig(pc):
    """``poses_check``'s rig, but a hand bone's tail is its middle finger's base."""
    data = bpy.data.armatures.new("Armature")
    obj = bpy.data.objects.new("Armature", data)
    bpy.context.scene.collection.objects.link(obj)
    obj.rotation_euler = (math.radians(90), 0, 0)
    obj.scale = (0.01, 0.01, 0.01)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    table = {name: v for name, v in pc.joints().items() if not name.startswith("Tail")}
    children = {}
    for name, (parent, _head) in table.items():
        children.setdefault(parent, []).append(name)
    for name, (_parent, head) in table.items():
        bone = data.edit_bones.new(PREFIX + name)
        bone.head = pc.data_point(*head)
        kids = children.get(name)
        if name.endswith("Hand"):
            kids = [name + "Middle1"]
        if kids:
            bone.tail = pc.data_point(*table[kids[0]][1])
        else:
            parent_head = pc.data_point(*table[table[name][0]][1])
            bone.tail = bone.head + (bone.head - parent_head).normalized() * 3.0
    for name, (parent, _head) in table.items():
        if parent:
            data.edit_bones[PREFIX + name].parent = data.edit_bones[PREFIX + parent]
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


def box_distance(point, centre, size):
    """Distance from ``point`` to an axis-aligned box (0 inside)."""
    gaps = [max(abs(p - c) - s / 2, 0.0) for p, c, s in zip(point, centre, size, strict=True)]
    return math.sqrt(sum(g * g for g in gaps))


def left_palm_in_gun(rig, gun, grip_along):
    """The left hand's grip point (palm centre) in the gun prop's own frame (metres)."""
    bone = rig.pose.bones[PREFIX + "LeftHand"]
    palm = bone.head + (bone.tail - bone.head) * grip_along
    return gun.matrix_world.inverted() @ (rig.matrix_world @ palm)


def main():
    pc = load_poses_check()
    package = pc.load_package()
    from factorio_avatar_baker.contract import animations as contract
    from factorio_avatar_baker.motion import actions as act
    from factorio_avatar_baker.motion import poses
    from factorio_avatar_baker.motion.props import GUN_HOLD, SCENE_ACTIONS
    from factorio_avatar_baker.motion.sample import animation_sample_times
    from factorio_avatar_baker.render import scene as render_scene

    package.register()
    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    rig = make_rig(pc)
    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    built = render_scene.build(scene, rig)
    gun = built[render_scene.GUN]
    render_scene.show_prop(scene, contract.GUN)
    barrel_centre, barrel_size, _m = render_scene.PROP_BOXES[contract.GUN][1]
    gun_boxes = render_scene.PROP_BOXES[contract.GUN]

    # The setting: pistol by default; the hold only changes gun animations' actions.
    settings = getattr(scene, SCENE_ACTIONS)
    assert getattr(settings, GUN_HOLD) == poses.PISTOL
    assert act.gun_hold(scene) == poses.PISTOL
    assert bpy.ops.factorio_avatar_baker.make_builtin_poses() == {"FINISHED"}
    assert act.find_builtin_action(rig, "idle_with_gun+rifle") is None
    pistol = {
        (t.id, a.name): act.action_for(scene, rig, t.id, a.name)["fab_builtin"]
        for t in contract.TIERS for a in t.animations
    }
    setattr(settings, GUN_HOLD, poses.RIFLE)
    assert bpy.ops.factorio_avatar_baker.make_builtin_poses() == {"FINISHED"}
    for (tier_id, name), before in pistol.items():
        after = act.action_for(scene, rig, tier_id, name)["fab_builtin"]
        base = poses.SHARED.get(name, name)
        if base in poses.GUN_ANIMATIONS:
            assert after == before + "+rifle", (tier_id, name, after)
        else:
            assert after == before, (tier_id, name)

    def check(hold, judge):
        setattr(settings, GUN_HOLD, hold)
        worst = None
        for t in contract.TIERS:
            for anim in t.animations:
                if anim.name not in poses.GUN_ANIMATIONS:
                    continue
                action = act.action_for(scene, rig, t.id, anim.name)
                act.assign_action(rig, action)
                for time in animation_sample_times(tuple(action.frame_range), anim):
                    frame = math.floor(time)
                    scene.frame_set(frame, subframe=time - frame)
                    palm = left_palm_in_gun(rig, gun, render_scene.GRIP_ALONG)
                    value = judge(palm)
                    assert value is not None, (hold, t.id, anim.name, time, tuple(palm))
                    worst = value if worst is None else max(worst, value)
        return worst

    def on_barrel(palm):
        distance = box_distance(palm, barrel_centre, barrel_size)
        # Ahead of the right fist (grip box ends at x = 0.0175), on the barrel's length.
        ahead = palm.x > 0.03
        return distance if distance <= ON_BARREL and ahead else None

    def off_gun(palm):
        nearest = min(box_distance(palm, c, s) for c, s, _m in gun_boxes)
        return -nearest if nearest >= OFF_GUN else None

    worst = check(poses.RIFLE, on_barrel)
    print(f"rifle: left palm at most {worst * 100:.1f} cm from the barrel")
    # Rifle: the barrel points forward and roughly level, at chest height.
    act.assign_action(rig, act.action_for(scene, rig, "none", "idle_with_gun"))
    scene.frame_set(1)
    to_rig = rig.matrix_world.inverted()
    barrel = pc.character(rig, to_rig.to_3x3() @ gun.matrix_world.to_3x3().col[0]).normalized()
    assert math.degrees(barrel.angle(Vector((0, 1, 0)))) < 20, barrel
    grip = pc.character(rig, to_rig @ gun.matrix_world.translation)
    chest = pc.head_at(rig, "Spine1").z
    assert chest - 0.1 < grip.z < pc.head_at(rig, "Neck").z and grip.y > 0.25, grip

    worst = check(poses.PISTOL, off_gun)
    print(f"pistol: left palm at least {-worst * 100:.1f} cm from the gun")

    package.unregister()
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
