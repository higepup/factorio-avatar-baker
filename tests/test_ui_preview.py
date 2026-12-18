# SPDX-License-Identifier: GPL-3.0-or-later
"""Preview timeline range, facing and animation lists (ui/preview.py), without Blender."""

import sys

import pytest
from conftest import PACKAGE
from factorio_avatar_baker.contract.animations import FLIPPED_SHADOW, TIERS, animation
from factorio_avatar_baker.motion.poses import builtins
from factorio_avatar_baker.motion.sample import animation_sample_times
from factorio_avatar_baker.ui.preview import (
    FACINGS,
    all_preview_animations,
    clamp_frame,
    direction_for,
    facing_heading,
    preview_animations,
    preview_range,
)


def test_imports_without_bpy():
    assert f"{PACKAGE}.ui.preview" in sys.modules
    assert "bpy" not in sys.modules


def test_builtin_loop_plays_every_frame_but_the_repeat():
    # Built-in loop of 22 frames: range (1, 23), frame 23 = frame 1's pose.
    assert preview_range((1.0, 23.0), loop=True) == (1, 22)


def test_once_only_ends_on_its_last_pose():
    assert preview_range((1.0, 16.0), loop=False) == (1, 16)


def test_clip_in_its_own_frame_numbers():
    # The prototype froze: a 0..24 clip played on a 1..250 timeline.
    assert preview_range((0.0, 24.0), loop=True) == (0, 23)
    assert preview_range((0.0, 24.0), loop=False) == (0, 24)


def test_fractional_ranges_cover_the_whole_clip():
    assert preview_range((1.5, 23.5), loop=True) == (1, 23)
    assert preview_range((1.5, 23.5), loop=False) == (1, 24)
    # Float noise on a whole frame doesn't add a frame.
    assert preview_range((1.0 + 1e-6, 23.0 - 1e-6), loop=True) == (1, 22)


def test_held_pose_and_one_frame():
    assert preview_range((5.0, 5.0), loop=True) == (5, 5)
    assert preview_range((5.0, 6.0), loop=True) == (5, 5)
    assert preview_range((5.0, 5.0), loop=False) == (5, 5)


def test_negative_start_is_clamped():
    assert preview_range((-10.0, 12.0), loop=False) == (0, 12)
    assert preview_range((-10.0, -2.0), loop=False) == (0, 0)


def test_bad_ranges():
    with pytest.raises(ValueError):
        preview_range((5.0, 1.0), loop=True)
    with pytest.raises(ValueError):
        preview_range((float("nan"), 1.0), loop=True)


@pytest.mark.parametrize("key", sorted(builtins()))
def test_every_sample_time_is_inside_the_timeline(key):
    # Whatever frame Preview shows, playback from there covers the whole clip.
    built = builtins()[key]
    anim = built.animation
    start, end = preview_range(built.frame_range, anim.loop)
    for time in animation_sample_times(built.frame_range, anim):
        assert start <= int(time) <= end
    assert end - start + 1 == anim.frames


def test_clamp_frame():
    assert clamp_frame(250, (1, 22)) == 22
    assert clamp_frame(0, (1, 22)) == 1
    assert clamp_frame(7, (1, 22)) == 7


def test_facings():
    assert len({ident for ident, _l, _h in FACINGS}) == 8
    assert facing_heading("S") == 180.0
    with pytest.raises(KeyError):
        facing_heading("up")


@pytest.mark.parametrize(
    ("heading", "directions", "expected"),
    [(180.0, 8, 4), (0.0, 8, 0), (359.0, 8, 0), (90.0, 40, 10), (180.0, 18, 9), (45.0, 18, 2)],
)
def test_direction_for(heading, directions, expected):
    assert direction_for(heading, directions) == expected


def test_south_matches_the_contract_direction_angle():
    from factorio_avatar_baker.contract.animations import direction_angle

    for t in TIERS:
        for name in preview_animations(t.id):
            directions = animation(t.id, name).directions
            assert direction_angle(direction_for(180.0, directions), directions) == 180.0


def test_preview_animations():
    for t in TIERS:
        names = preview_animations(t.id)
        assert FLIPPED_SHADOW not in names
        assert set(names) <= set(all_preview_animations())
    assert "take_off" in preview_animations("mech")
    assert "idle" not in preview_animations("mech")
    assert len(set(all_preview_animations())) == len(all_preview_animations())
