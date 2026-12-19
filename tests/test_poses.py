# SPDX-License-Identifier: GPL-3.0-or-later
"""Built-in poses in humanoid terms (motion/poses.py), without Blender."""

import math

import pytest
from factorio_avatar_baker.contract import animations as contract
from factorio_avatar_baker.contract import humanoid
from factorio_avatar_baker.motion import poses
from factorio_avatar_baker.motion.sample import animation_sample_times

DOWN = (0.0, 0.0, -1.0)


def close(a, b, tolerance=1e-6):
    return all(abs(p - q) < tolerance for p, q in zip(a, b, strict=True))


def same_pose(a, b, tolerance=1e-6):
    bones = set(a.rotations) | set(b.rotations)
    return close(a.offset, b.offset, tolerance) and all(
        poses.same_rotation(a.rotation(bone), b.rotation(bone), tolerance) for bone in bones
    )


def test_axes():
    # Positive pitch swings a hanging limb forward (+y); out moves it away from the body.
    assert close(poses.rotate(poses.rot("leftUpperLeg", pitch=90), DOWN), (0, 1, 0))
    assert close(poses.rotate(poses.rot("leftUpperArm", out=90), DOWN), (-1, 0, 0))
    assert close(poses.rotate(poses.rot("rightUpperArm", out=90), DOWN), (1, 0, 0))
    # Positive yaw turns the front to the left.
    assert close(poses.rotate(poses.rot("hips", yaw=90), (0, 1, 0)), (-1, 0, 0))


def test_world_rotations_follow_parents():
    p = poses.pose(leftUpperArm=dict(pitch=90), leftLowerArm=dict(pitch=90))
    world = poses.world_rotations(p)
    assert close(poses.rotate(world["leftUpperArm"], DOWN), (0, 1, 0))
    assert close(poses.rotate(world["leftLowerArm"], DOWN), (0, 0, 1))  # elbow bent up
    assert close(poses.rotate(world["leftIndexDistal"], DOWN), (0, 0, 1))  # fingers follow
    # A rotation on a bone the rig may lack (chest) still reaches its children.
    world = poses.world_rotations(poses.pose(chest=dict(yaw=30)))
    assert poses.same_rotation(world["head"], poses.rot("chest", yaw=30))
    assert set(world) == set(humanoid.BONES)


def test_pose_rejects_unknown_bones():
    with pytest.raises(KeyError):
        poses.pose(tail=dict(pitch=10))


def test_slerp_and_blend():
    a, b = poses.rot("hips", yaw=0), poses.rot("hips", yaw=90)
    assert poses.same_rotation(poses.slerp(a, b, 0.5), poses.rot("hips", yaw=45))
    # q and -q are the same rotation: the short way round.
    assert poses.same_rotation(poses.slerp(a, tuple(-c for c in b), 0.5), poses.rot("hips", yaw=45))
    pa = poses.pose(offset=(0, 0, 0), spine=dict(pitch=10))
    pb = poses.pose(offset=(0, 0, 1), spine=dict(pitch=30))
    mid = poses.blend(pa, pb, 0.5)
    assert close(mid.offset, (0, 0, 0.5))
    assert poses.same_rotation(mid.rotation("spine"), poses.rot("spine", pitch=20))


def test_every_animation_has_a_builtin():
    builtins = poses.builtins()
    for tier in contract.TIERS:
        for anim in tier.animations:
            key = poses.builtin_key(tier.id, anim.name)
            assert key in builtins, (tier.id, anim.name)
    assert poses.builtin_key("none", contract.FLIPPED_SHADOW) == "running_with_gun"
    # Mech mining hits twice in 27 frames, so it gets its own action.
    assert poses.builtin_key("none", "mining_with_tool") == "mining_with_tool"
    assert poses.builtin_key("mech", "mining_with_tool") == "mining_with_tool@mech"
    assert poses.builtin_key("mech", "idle_with_gun") == "idle_with_gun"
    assert contract.FLIPPED_SHADOW not in poses.ACTION_ANIMATIONS
    assert len(poses.ACTION_ANIMATIONS) == len(set(poses.ACTION_ANIMATIONS)) == 8


@pytest.mark.parametrize("key", list(poses.all_builtins()))
def test_builtin_frames_and_keys(key):
    builtin = poses.all_builtins()[key]
    anim = builtin.animation
    start, end = builtin.frame_range
    assert start == 1.0
    keys = builtin.key_frames()
    assert keys[0] == start and keys[-1] == end
    # The contract samples land exactly on keys.
    assert set(animation_sample_times(builtin.frame_range, anim)) <= set(keys)
    for frame in keys:
        p = builtin.pose(builtin.phase(frame))
        for q in p.rotations.values():
            assert abs(sum(c * c for c in q) - 1) < 1e-9
        assert all(math.isfinite(c) for c in p.offset)


@pytest.mark.parametrize("key", [k for k, b in poses.all_builtins().items() if b.animation.loop])
def test_loops_end_on_their_start(key):
    builtin = poses.all_builtins()[key]
    assert same_pose(builtin.pose(0.0), builtin.pose(1.0))


@pytest.mark.parametrize("hold", poses.HOLDS)
def test_once_only_animations_chain(hold):
    builtins = poses.builtins(hold)
    suffix = "" if hold == poses.PISTOL else f"+{hold}"
    hover = builtins["idle_with_gun_in_air" + suffix].pose(0.0)
    gun_idle = builtins["idle_with_gun" + suffix].pose(0.0)
    assert same_pose(builtins["take_off" + suffix].pose(0.0), gun_idle)
    assert same_pose(builtins["take_off" + suffix].pose(1.0), hover)
    assert same_pose(builtins["landing" + suffix].pose(0.0), hover)
    assert same_pose(builtins["landing" + suffix].pose(1.0), gun_idle)
    assert hover.offset[2] > 0.5 > gun_idle.offset[2]


def test_gun_hold_keys():
    assert poses.DEFAULT_HOLD == poses.PISTOL
    assert poses.GUN_ANIMATIONS == {
        "idle_with_gun", "running_with_gun", "take_off", "landing", "idle_with_gun_in_air"
    }
    # Pistol keys stay plain (actions made before the choice existed still match).
    assert poses.builtin_key("none", "idle_with_gun", poses.PISTOL) == "idle_with_gun"
    assert poses.builtin_key("none", "idle_with_gun", poses.RIFLE) == "idle_with_gun+rifle"
    assert poses.builtin_key("heavy", contract.FLIPPED_SHADOW, poses.RIFLE) == (
        "running_with_gun+rifle"
    )
    assert poses.builtin_key("mech", "take_off", poses.RIFLE) == "take_off+rifle"
    # Non-gun animations are the same action whatever the hold.
    for tier in contract.TIERS:
        for anim in tier.animations:
            base = poses.SHARED.get(anim.name, anim.name)
            pistol = poses.builtin_key(tier.id, anim.name, poses.PISTOL)
            rifle = poses.builtin_key(tier.id, anim.name, poses.RIFLE)
            assert (pistol != rifle) == (base in poses.GUN_ANIMATIONS), (tier.id, anim.name)
    with pytest.raises(KeyError):
        poses.builtin_key("none", "idle_with_gun", "bow")
    every = poses.all_builtins()
    assert set(every) == set(poses.builtins(poses.PISTOL)) | set(poses.builtins(poses.RIFLE))
    assert {b.hold for k, b in every.items() if k.endswith("+rifle")} == {poses.RIFLE}


def test_rifle_raises_the_left_arm():
    # Pistol: left arm hangs; rifle: it reaches forward to the barrel. Right arm forward in both.
    for name in sorted(poses.GUN_ANIMATIONS):
        pistol = poses.builtins(poses.PISTOL)[name]
        rifle = poses.builtins(poses.RIFLE)[name + "+rifle"]
        for frame in pistol.key_frames():
            p = poses.world_rotations(pistol.pose(pistol.phase(frame)))
            r = poses.world_rotations(rifle.pose(rifle.phase(frame)))
            assert poses.rotate(p["leftLowerArm"], DOWN)[1] < 0.5, (name, frame)
            assert poses.rotate(r["leftLowerArm"], DOWN)[1] > 0.5, (name, frame)
            assert poses.rotate(r["rightLowerArm"], DOWN)[1] > 0.5, (name, frame)


@pytest.mark.parametrize("tier_id", ["none", "mech"])
def test_mining_hits_at_particle_frames(tier_id):
    anim = contract.animation(tier_id, "mining_with_tool")
    builtin = poses.builtins()[poses.builtin_key(tier_id, anim.name)]
    times = animation_sample_times(builtin.frame_range, anim)
    hits = [times[frame - 1] for frame in anim.particle_frames]
    for t in hits:
        p = builtin.pose(builtin.phase(t))
        assert same_pose(p, poses._MINE_HIT), (tier_id, t)

    # Lowest hand at the hit: the right arm points furthest down there.
    def arm_down(t):
        world = poses.world_rotations(builtin.pose(builtin.phase(t)))
        return -poses.rotate(world["rightUpperArm"], DOWN)[2]

    lowest = max(times, key=lambda t: (arm_down(t), -t))
    assert lowest in hits, (lowest, hits)


def test_no_legacy_action_fcurves():
    # Action.fcurves is gone in Blender 5.0: F-curves go through a slot's channelbag.
    import re

    from conftest import ROOT

    pattern = re.compile(r"\baction\.fcurves\b|\bact\.fcurves\b")
    offenders = [
        str(path.relative_to(ROOT))
        for path in ROOT.rglob("*.py")
        if pattern.search(path.read_text(encoding="utf-8")) and "test_poses.py" not in path.name
    ]
    assert offenders == []
