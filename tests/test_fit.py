# SPDX-License-Identifier: GPL-3.0-or-later
"""render/fit.py maths that needs no Blender. The scene side: tests/blender/fit_check.py."""

import math

import numpy as np
import pytest
from factorio_avatar_baker.contract import camera as cam
from factorio_avatar_baker.contract.animations import MAIN, SHADOW, Box, animation
from factorio_avatar_baker.render import fit

IDLE = animation("none", "idle")


def test_projection_is_contract_camera_project():
    rng = np.random.default_rng(1)
    points = rng.uniform(-2, 2, size=(50, 3))
    expected = np.array([cam.project(*p) for p in points])
    assert np.allclose(fit.project_points(points), expected)


def test_shadow_pixels_project_the_sun_cast_point():
    rng = np.random.default_rng(2)
    points = rng.uniform(0, 2, size=(20, 3))
    expected = np.array([cam.project(*cam.shadow_point(*p)) for p in points])
    assert np.allclose(fit.shadow_pixels(points), expected)
    assert np.allclose(fit.layer_pixels(points, SHADOW), expected)
    assert np.allclose(fit.layer_pixels(points, MAIN), fit.project_points(points))


def test_ground_point_projects_back():
    for u, v in ((0, 0), (64, -144), (-112, 64)):
        assert cam.project(*fit.ground_point(u, v)) == pytest.approx((u, v))


def test_turned_is_clockwise_from_north():
    # Facing north, a point ahead of the avatar is north; facing east (2 of 8) it is east.
    ahead = np.array([[0.0, 1.0, 0.5]])
    assert np.allclose(fit.turned(ahead, 0, 8), ahead)
    assert np.allclose(fit.turned(ahead, 2, 8), [[1.0, 0.0, 0.5]])
    assert np.allclose(fit.turned(ahead, 4, 8), [[0.0, -1.0, 0.5]])
    assert np.allclose(fit.turned(ahead, 9, 18), [[0.0, -1.0, 0.5]])


def test_turned_mirrored_input_and_output():
    # Mirrored points come in mirrored (as posed leaves them) and go out mirrored.
    right = np.array([[1.0, 0.0, 0.0]])
    plain = fit.turned(-right, 2, 8)  # unmirrored: left of a north-facing avatar, turned east
    mirrored = fit.turned(right, 2, 8, mirrored=True)
    assert np.allclose(mirrored, plain * [-1, 1, 1])


def test_overflow_per_side():
    box = Box(-64, -144, 64, 32)
    px = np.array([[0, 0], [70, -150], [-60, 43]])
    over = fit.overflow(px, box)
    assert (over.left, over.top, over.right, over.bottom) == (0, 6, 6, 11)
    assert over.worst == 11 and over.side == "bottom"
    assert fit.worst_index(px, box) == 2
    assert fit.overflow(np.zeros((0, 2)), box) == fit.Overflow()
    assert fit.overflow([[0, 0]], box).worst == 0


def test_crossings_and_edge_segments():
    box = Box(-64, -144, 64, 32)
    px = np.array([[0, 0], [-10, 40], [20, 45], [100, -10]])
    crossed = fit.crossings(px, box)
    assert crossed == {"bottom": (-10, 20), "right": (-10, -10)}
    segments = fit.edge_segments(box, crossed)
    red = [(a, b) for a, b, is_red in segments if is_red]
    assert ((-10, 32), (20, 32)) in red
    assert ((64, -12), (64, -8)) in red  # a single point: a short stretch around it
    # The segments still trace the whole outline.
    length = sum(math.dist(a, b) for a, b, _ in segments)
    assert length == pytest.approx(2 * (box.width + box.height))
    assert fit.crossings([[0, 0]], box) == {}
    assert all(not r for *_ab, r in fit.edge_segments(box, {}))


def test_direction_labels():
    assert [fit.direction_label(d, 8) for d in (0, 2, 4, 7)] == [
        "north", "east", "south", "north-west"]
    assert fit.direction_label(1, 18) == "20°"
    assert fit.direction_label(1, 40) == "9°"
    assert fit.direction_label(5, 40) == "north-east"


def test_sample_frames():
    assert fit.sample_frames(22) == [0, 4, 8, 13, 17, 21]
    assert fit.sample_frames(5) == [0, 1, 2, 3, 4]
    assert len(fit.sample_frames(27)) == fit.SAMPLE_FRAMES


def test_worst_per_direction_finds_the_tail_pointing_at_the_camera():
    # Facing north, a point 0.6 m behind (south of) the anchor on the ground is 38.4 px
    # below it; idle's colour box ends 32 px below. Turned 45° it is 27 px: inside.
    tail = np.array([[0.0, -0.6, 0.0], [0.0, 0.0, 1.6]])
    found = fit.worst_per_direction(tail, IDLE, MAIN)
    assert set(found) == {0}
    over, index = found[0]
    assert over.bottom == pytest.approx(0.6 * 64 - 32) and index == 0
    assert fit.worst_per_direction(tail * [1, 0.5, 1], IDLE, MAIN) == {}


def test_worst_per_direction_shadow_layer():
    # A point 3 m up casts its shadow ~4.3 m east of it: past the 224 px shadow box.
    high = np.array([[0.0, 0.0, 3.0]])
    found = fit.worst_per_direction(high, IDLE, SHADOW)
    assert set(found) == set(range(IDLE.directions))
    assert all(over.side == "right" for over, _ in found.values())


def _issue(tier="none", name="idle", layer=MAIN, direction=0, directions=8, pixels=10.2,
           part="Tail"):
    return fit.FitIssue(tier, name, layer, direction, directions, 3, pixels, "bottom", part)


def test_summary_lines():
    assert fit.summary([]) == []
    ground = ("none", "heavy", "power")
    issues = [_issue(t) for t in ground]
    assert fit.summary(issues) == ["Tail sticks out of idle by up to 11 px (north)"]
    issues += [_issue(t, direction=1, pixels=4.0) for t in ground]
    issues += [_issue("power", "mining_with_tool", SHADOW, pixels=30.5, part="Ear.L")]
    assert fit.summary(issues) == [
        "Ear.L sticks out of mining with tool shadow by up to 31 px (north) · Power",
        "Tail sticks out of idle by up to 11 px (north and 1 more)",
    ]
    assert fit.summary([_issue(name="running_with_gun", direction=1, directions=18)]) == [
        "Tail sticks out of running with gun by up to 11 px (20°) · No armor"]
