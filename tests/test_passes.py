# SPDX-License-Identifier: GPL-3.0-or-later
"""render/passes.py helpers that need no Blender. The renders: tests/blender/passes_check.py."""

import math

import numpy as np
import pytest
from factorio_avatar_baker.contract.animations import animation
from factorio_avatar_baker.motion.sample import animation_sample_times
from factorio_avatar_baker.render import passes


@pytest.mark.parametrize(
    ("forward", "heading"),
    [((0, 1), 0.0), ((1, 0), 90.0), ((0, -1), 180.0), ((-1, 0), 270.0), ((1, 1), 45.0)],
)
def test_heading_clockwise_from_north(forward, heading):
    assert passes.heading_deg(*forward) == pytest.approx(heading)


def test_heading_needs_a_horizontal_forward():
    with pytest.raises(passes.PassError):
        passes.heading_deg(0.0, 0.0)


def _turned(heading, angle):
    """Heading after turning a forward vector by ``angle`` radians about world Z."""
    x, y = math.sin(math.radians(heading)), math.cos(math.radians(heading))
    c, s = math.cos(angle), math.sin(angle)
    return passes.heading_deg(c * x - s * y, s * x + c * y)


@pytest.mark.parametrize("current", [0.0, 180.0, 37.5, 270.0])
@pytest.mark.parametrize(("direction", "directions"), [(0, 8), (1, 8), (5, 8), (7, 18), (39, 40)])
def test_turn_faces_the_direction(current, direction, directions):
    angle = passes.turn_z(current, direction, directions)
    target = 360.0 * direction / directions
    assert -2 * math.pi < angle <= 0.0
    result = _turned(current, angle)
    assert min(abs(result - target), 360.0 - abs(result - target)) < 1e-9


def test_turn_rejects_a_bad_direction():
    with pytest.raises(IndexError):
        passes.turn_z(0.0, 8, 8)


def test_frame_time_uses_the_contract_sampling():
    anim = animation("none", "idle")
    times = animation_sample_times((1, 23), anim)
    assert [passes.frame_time((1, 23), anim, f) for f in range(anim.frames)] == list(times)
    once = animation("mech", "take_off")
    assert passes.frame_time((1, 16), once, once.frames - 1) == 16.0
    with pytest.raises(IndexError):
        passes.frame_time((1, 23), anim, anim.frames)


def test_shadow_frame_is_black_with_the_strength_as_alpha():
    alpha = np.array([[0, 10], [200, 255]], dtype=np.uint8)
    out = passes.shadow_frame(alpha)
    assert out.shape == (2, 2, 4) and out.dtype == np.uint8
    assert not out[:, :, :3].any()
    assert (out[:, :, 3] == alpha).all()


def test_cycles_shadow_alpha_is_the_film_alpha():
    rgba = np.zeros((1, 2, 4), dtype=np.uint8)
    rgba[0, :, :3] = 40
    rgba[0, :, 3] = (7, 180)
    assert list(passes.engine("CYCLES").shadow_alpha(rgba)[0]) == [7, 180]


def test_engines():
    assert passes.engine() is passes.ENGINES[passes.DEFAULT_ENGINE]
    cycles = passes.engine(passes.CYCLES)
    assert (cycles.COLOUR_SAMPLES, cycles.SHADOW_SAMPLES, cycles.SHADOW_BOUNCES) == (16, 4, 0)
    with pytest.raises(KeyError):
        passes.engine("BLENDER_WORKBENCH")
