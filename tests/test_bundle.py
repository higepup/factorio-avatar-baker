# SPDX-License-Identifier: GPL-3.0-or-later
"""The bundled clips as plain data (motion/bundle.py). No Blender."""

import pytest
from factorio_avatar_baker.contract import humanoid
from factorio_avatar_baker.motion import bundle
from factorio_avatar_baker.motion.poses import ACTION_ANIMATIONS, GUN_ANIMATIONS


def test_recipes_cover_every_animation_but_mining():
    assert set(bundle.RECIPES) == set(ACTION_ANIMATIONS) - {"mining_with_tool"}
    assert set(bundle.RECIPES) >= GUN_ANIMATIONS
    used = {clip for recipe in bundle.RECIPES.values() for clip in recipe.clips()}
    assert used == set(bundle.CLIPS)  # every bundled clip is used, nothing else


def test_gun_animations_hold_the_pistol():
    for name in GUN_ANIMATIONS:
        recipe = bundle.RECIPES[name]
        assert bundle.PISTOL_IDLE in recipe.clips() or recipe.upper == bundle.PISTOL_AIM, name
    assert bundle.RECIPES["running_with_gun"].mask == bundle.UPPER_BODY
    assert bundle.RECIPES["running_with_gun"].base == bundle.JOG
    for name in ("take_off", "landing", "idle_with_gun_in_air"):
        assert bundle.RECIPES[name].mask == bundle.ARMS


def test_masks():
    arms = bundle.mask_bones(bundle.ARMS)
    assert {"leftShoulder", "rightUpperArm", "leftHand", "rightLittleDistal"} <= arms
    assert not arms & {"hips", "spine", "upperChest", "head", "leftUpperLeg"}
    upper = bundle.mask_bones(bundle.UPPER_BODY)
    assert upper >= arms | {"spine", "chest", "upperChest", "neck", "head", "jaw"}
    assert not upper & {"hips", "leftUpperLeg", "rightFoot", "leftToes"}
    assert upper | {b for b in humanoid.BONES if "Leg" in b or "Foot" in b or "Toes" in b} \
        | {"hips"} == set(humanoid.BONES)
    assert bundle.mask_anchor(bundle.ARMS) == "upperChest"
    assert bundle.mask_anchor(bundle.UPPER_BODY) == "hips"


def test_plan_without_slice_keeps_the_keys():
    recipe = bundle.RECIPES["running"]
    assert bundle.sample_plan(recipe, [1, 2, 3.5]) == [(1.0, 1.0), (2.0, 2.0), (3.5, 3.5)]


def test_hover_slice_ping_pongs():
    recipe = bundle.RECIPES["idle_with_gun_in_air"]
    plan = bundle.sample_plan(recipe, range(1, 40))
    frames = [f for f, _t in plan]
    times = [t for _f, t in plan]
    assert frames == [float(f) for f in range(1, 2 + 2 * bundle.HOVER_SLICE)]
    assert times[0] == times[-1] == 1.0  # ends on its first pose: a loop
    assert max(times) == 1.0 + bundle.HOVER_SLICE
    assert times == times[::-1]


def test_slice_needs_two_keys():
    recipe = bundle.RECIPES["idle_with_gun_in_air"]
    with pytest.raises(ValueError):
        bundle.sample_plan(recipe, [1.0])
    with pytest.raises(ValueError):
        bundle.sample_plan(recipe, [])


def test_match_clips_by_name():
    names = ["Armature|Idle_Loop", "Armature|Jog_Fwd_Loop_RM", "jog fwd loop", "Jog_Fwd_Loop",
             "pistol-idle-loop", "Pistol_Aim_Neutral", "Jump_Start", "Jump_Land", "Jump_Loop",
             "Sprint_Loop"]
    found, missing = bundle.match_clips(names)
    assert missing == ()
    assert found[bundle.IDLE] == "Armature|Idle_Loop"
    assert found[bundle.JOG] == "Jog_Fwd_Loop"  # never the _RM twin; shortest name wins
    assert found[bundle.PISTOL_IDLE] == "pistol-idle-loop"
    found, missing = bundle.match_clips(["Idle_Loop", "Jog_Fwd_Loop_RM"])
    assert found == {bundle.IDLE: "Idle_Loop"}
    assert bundle.JOG in missing
