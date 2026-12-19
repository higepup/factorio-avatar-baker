# SPDX-License-Identifier: GPL-3.0-or-later
"""The animation contract is consistent with issue #3's decisions and Factorio's rules."""

import importlib
import math

import pytest
from conftest import PACKAGE

anim = importlib.import_module(f"{PACKAGE}.contract.animations")
camera = importlib.import_module(f"{PACKAGE}.contract.camera")

GROUND = ("none", "heavy", "power")
MAX_SHEET_PX = 8192


def _all():
    for t in anim.TIERS:
        for a in t.animations:
            yield t, a


def test_vanilla_four_tiers():
    assert anim.TIER_IDS == ("none", "heavy", "power", "mech")
    assert anim.tier("none").armors == ()
    assert anim.tier("mech").required_mod == "space-age"
    assert all(anim.tier(t).required_mod is None for t in GROUND)
    armors = [a for t in anim.TIERS for a in t.armors]
    assert len(armors) == len(set(armors)) == 5


def test_every_tier_has_required_animations():
    for t in anim.TIERS:
        for name in anim.REQUIRED_ANIMATIONS:
            t.animation(name)
        assert len(t.animation_names) == len(set(t.animation_names))


def test_ground_tiers():
    for tid in GROUND:
        t = anim.tier(tid)
        assert t.animation_names == (
            "idle",
            "idle_with_gun",
            "running",
            "running_with_gun",
            anim.FLIPPED_SHADOW,
            "mining_with_tool",
        )
        for name in ("idle", "idle_with_gun", "running", "running_with_gun"):
            assert t.animation(name).frames == 22
        assert t.animation("mining_with_tool").frames == 26
        assert t.animation("running_with_gun").directions == 18
        flipped = t.animation(anim.FLIPPED_SHADOW)
        assert flipped.directions == 18 and flipped.layers == (anim.SHADOW,)
        assert flipped.frames == t.animation("running_with_gun").frames
        for a in t.animations:
            if a.name not in ("running_with_gun", anim.FLIPPED_SHADOW):
                assert a.directions == 8, a.name


def test_mech_tier_uses_vanilla_mech_values():
    t = anim.tier("mech")
    assert "idle" not in t.animation_names and "running" not in t.animation_names
    assert anim.FLIPPED_SHADOW not in t.animation_names
    expected = {
        "idle_with_gun": (22, 8, 0.16, True),
        "running_with_gun": (22, 40, 0.37, True),
        "mining_with_tool": (27, 8, 0.45, True),
        "take_off": (16, 8, 0.6, False),
        "landing": (16, 8, 0.6, False),
        "idle_with_gun_in_air": (5, 8, 0.2, True),
    }
    assert set(t.animation_names) == set(expected)
    for name, (frames, dirs, speed, loop) in expected.items():
        a = t.animation(name)
        assert (a.frames, a.directions, a.speed, a.loop) == (frames, dirs, speed, loop), name
    assert t.animation("mining_with_tool").particle_frames == (10, 25)


def test_props_and_particles():
    for _, a in _all():
        assert a.prop in (*anim.PROPS, None)
        assert (a.prop == anim.PICKAXE) == (a.name == "mining_with_tool")
        if "gun" in a.name or a.name in ("take_off", "landing"):
            assert a.prop == anim.GUN, a.name
        assert bool(a.particle_frames) == (a.name == "mining_with_tool")
        assert all(1 <= f <= a.frames for f in a.particle_frames)
        assert a.speed > 0 and a.frames > 0


def test_boxes_are_even_and_hold_the_anchor():
    for t, a in _all():
        assert a.layers and set(a.boxes) <= set(anim.LAYERS)
        for layer, box in a.boxes.items():
            edges = (box.left, box.top, box.right, box.bottom)
            assert all(e % 2 == 0 for e in edges), (t.id, a.name, layer)
            assert box.width > 0 and box.height > 0
            assert box.contains(0, 0)
            # One direction (a sheet row) never needs splitting across files.
            assert a.frames * box.width <= MAX_SHEET_PX, (t.id, a.name, layer)


def test_shift_is_exact():
    box = anim.Box(-80, -144, 80, 48)
    assert (box.width, box.height, box.center) == (160, 192, (0, -48))
    assert box.shift == (0.0, -0.75)


def test_avatar_fits_boxes():
    # A standing avatar of AVATAR_HEIGHT and its sun shadow fit every box.
    head = camera.project(0, 0, camera.AVATAR_HEIGHT)
    shadow = camera.project(*camera.shadow_point(0, 0, camera.AVATAR_HEIGHT))
    assert head == pytest.approx((0, -camera.AVATAR_HEIGHT * camera.PIXELS_PER_TILE))
    assert shadow[0] > 0  # shadows fall east like vanilla
    for _, a in _all():
        if anim.MAIN in a.boxes:
            assert a.boxes[anim.MAIN].contains(*head)
        assert a.boxes[anim.SHADOW].contains(*shadow)


def test_camera_constants():
    assert camera.SPRITE_SCALE == 0.5 and camera.PIXELS_PER_TILE == 64
    # Ground tiles come out square.
    east = camera.project(1, 0, 0)
    north = camera.project(0, 1, 0)
    assert east == pytest.approx((64, 0)) and north == pytest.approx((0, -64))
    assert math.isclose(math.hypot(*camera.SUN_DIRECTION), 1.0)


@pytest.mark.parametrize(
    ("direction", "count", "angle"), [(0, 8, 0.0), (2, 8, 90.0), (9, 18, 180.0), (39, 40, 351.0)]
)
def test_direction_angle(direction, count, angle):
    assert anim.direction_angle(direction, count) == angle


def test_frame_path():
    path = anim.frame_path("power", "running_with_gun", 17, 21, anim.SHADOW)
    assert str(path) == "power/running_with_gun/shadow/d17_f21.png"
    assert str(anim.frame_path("mech", "take_off", 0, 0)) == "mech/take_off/main/d00_f00.png"
    with pytest.raises(KeyError):
        anim.frame_path("mech", "idle", 0, 0)
    with pytest.raises(KeyError):
        anim.frame_path("none", anim.FLIPPED_SHADOW, 0, 0, anim.MAIN)
    with pytest.raises(KeyError):
        anim.frame_path("gold", "idle", 0, 0)
    with pytest.raises(IndexError):
        anim.frame_path("none", "idle", 8, 0)
    with pytest.raises(IndexError):
        anim.frame_path("none", "idle", 0, 22)


def test_frame_paths_are_unique_and_complete():
    frames = list(anim.iter_frames())
    paths = {anim.frame_path(t, a, d, f, layer) for t, a, layer, d, f in frames}
    assert len(paths) == len(frames)
    ground = sum(len(a.layers) * a.directions * a.frames for a in anim.tier("none").animations)
    mech = sum(len(a.layers) * a.directions * a.frames for a in anim.tier("mech").animations)
    assert len(frames) == 3 * ground + mech
    assert len(list(anim.iter_frames("mech"))) == mech


# --- resolution ----------------------------------------------------------------------------


def test_box_scaled_and_resolution():
    cam = camera
    box = anim.Box(-64, -144, 64, 32)
    assert box.scaled(2) == anim.Box(-128, -288, 128, 64)
    assert box.scaled(1) == box
    idle = anim.animation("none", "idle")
    assert idle.box(anim.MAIN) == idle.boxes[anim.MAIN]
    assert idle.box(anim.MAIN, 2) == idle.boxes[anim.MAIN].scaled(2)
    assert cam.RESOLUTIONS == (1, 2) and cam.DEFAULT_RESOLUTION == 1
    assert cam.sprite_scale() == cam.SPRITE_SCALE == 0.5
    assert cam.sprite_scale(2) == 0.25
    assert cam.pixels_per_metre(2) == 2 * cam.PIXELS_PER_METRE
    for bad in (0, 3, 1.5, True, "2"):
        with pytest.raises(ValueError):
            cam.check_resolution(bad)
