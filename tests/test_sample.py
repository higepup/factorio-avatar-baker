# SPDX-License-Identifier: GPL-3.0-or-later
"""motion.sample: loop and once-only sample times."""

import importlib

import numpy as np
import pytest
from conftest import PACKAGE

sample = importlib.import_module(f"{PACKAGE}.motion.sample")
anim = importlib.import_module(f"{PACKAGE}.contract.animations")


def _plain_floats(times):
    assert isinstance(times, tuple)
    assert all(type(t) is float for t in times)


def test_loop_leaves_out_end_frame():
    times = sample.sample_times(1, 23, 22, loop=True)
    assert times == tuple(float(f) for f in range(1, 23))
    assert 23.0 not in times
    _plain_floats(times)


def test_once_ends_on_last_frame():
    times = sample.sample_times(1, 31, 16, loop=False)
    assert len(times) == 16
    assert times[0] == 1.0 and times[-1] == 31.0
    assert times == tuple(1.0 + 2.0 * i for i in range(16))
    _plain_floats(times)


def test_subframes_and_even_spacing():
    times = sample.sample_times(0, 10, 4, loop=True)
    assert times == (0.0, 2.5, 5.0, 7.5)
    once = sample.sample_times(0.1, 0.3, 3, loop=False)
    assert once[0] == 0.1 and once[-1] == 0.3
    assert once[1] == pytest.approx(0.2)


def test_contract_animations():
    run = anim.animation("none", "running")
    take_off = anim.animation("mech", "take_off")
    assert run.loop and not take_off.loop

    loop = sample.animation_sample_times((0.0, 44.0), run)
    assert len(loop) == run.frames == 22
    assert loop == tuple(2.0 * i for i in range(22))

    once = sample.animation_sample_times((10.0, 40.0), take_off)
    assert len(once) == take_off.frames == 16
    assert once[0] == 10.0 and once[-1] == 40.0
    _plain_floats(loop)
    _plain_floats(once)


def test_numpy_inputs_give_plain_floats():
    times = sample.sample_times(np.float32(0), np.float64(5), np.int64(5), loop=False)
    assert times == (0.0, 1.25, 2.5, 3.75, 5.0)
    _plain_floats(times)


def test_every_contract_animation_samples_its_frame_count():
    for t in anim.TIERS:
        for a in t.animations:
            times = sample.animation_sample_times((1.0, 61.0), a)
            assert len(times) == a.frames
            assert list(times) == sorted(set(times))
            assert times[0] == 1.0
            assert (times[-1] < 61.0) if a.loop else (times[-1] == 61.0)


def test_edge_cases():
    assert sample.sample_times(5, 5, 3, loop=True) == (5.0, 5.0, 5.0)
    assert sample.sample_times(5, 5, 3, loop=False) == (5.0, 5.0, 5.0)
    assert sample.sample_times(2, 9, 1, loop=False) == (2.0,)
    assert sample.sample_times(2, 9, 1, loop=True) == (2.0,)


@pytest.mark.parametrize(
    "args, error",
    [
        ((0, 10, 0, True), ValueError),
        ((0, 10, -1, False), ValueError),
        ((0, 10, 2.5, True), TypeError),
        ((0, 10, True, True), TypeError),
        ((10, 0, 4, True), ValueError),
        ((0, float("inf"), 4, False), ValueError),
        ((float("nan"), 1, 4, False), ValueError),
    ],
)
def test_rejects_bad_input(args, error):
    with pytest.raises(error):
        sample.sample_times(*args[:3], loop=args[3])
