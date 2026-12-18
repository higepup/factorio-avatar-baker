# SPDX-License-Identifier: GPL-3.0-or-later
"""Action frame range → the scene times to sample for one Factorio animation. No bpy.

A looping action's last frame repeats its first pose (design: "the last frame should equal
the first"), so a loop of N frames samples N evenly spaced times from the start up to, but
not including, the end. A once-only animation (``Animation.loop`` is False) plays from its
first pose to its last, so its N times include both ends.

Times are plain Python floats, in the action's frame units: pass them to
``f = math.floor(t); scene.frame_set(f, subframe=t - f)``.
"""

import math


def sample_times(start: float, end: float, frames: int, loop: bool) -> tuple[float, ...]:
    """``frames`` evenly spaced times over ``[start, end]``.

    ``loop`` leaves ``end`` out (it equals ``start``); once-only ends exactly on ``end``.
    ``start == end`` (a held pose) gives ``frames`` copies of ``start``. One once-only frame
    is ``start``.
    """
    if isinstance(frames, bool) or int(frames) != frames:
        raise TypeError(f"frames must be a whole number, got {frames!r}")
    frames = int(frames)
    if frames < 1:
        raise ValueError(f"frames must be at least 1, got {frames}")
    start = float(start)
    end = float(end)
    if not (math.isfinite(start) and math.isfinite(end)):
        raise ValueError(f"frame range must be finite, got ({start}, {end})")
    if end < start:
        raise ValueError(f"frame range ends before it starts: ({start}, {end})")

    span = end - start
    steps = frames if loop else frames - 1
    if steps == 0:
        return (start,)
    times = [start + span * i / steps for i in range(frames)]
    if not loop:
        times[-1] = end  # exact, whatever the rounding above did
    return tuple(times)


def animation_sample_times(frame_range, animation) -> tuple[float, ...]:
    """Sample times for a contract ``Animation`` over an action's ``frame_range``.

    ``frame_range`` is any ``(start, end)`` pair, e.g. ``bpy.types.Action.frame_range``.
    """
    start, end = frame_range
    return sample_times(start, end, animation.frames, animation.loop)
