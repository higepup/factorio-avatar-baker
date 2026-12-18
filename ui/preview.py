# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure helpers for the panel's pose preview: timeline range, facing, animation lists. No bpy.

Preview poses one frame through the sprite camera and sets the scene's timeline to the
clip, so Space plays the whole clip in a loop. Blender's playback wraps from ``frame_end``
back to ``frame_start``; anything outside the action's own range holds the last key, which
is how a timeline left at 1–250 "froze" after a short clip in the prototype.
"""

import math

from ..contract.animations import FLIPPED_SHADOW, TIERS, tier

#: Facing choices for the preview: ``(id, label, heading in degrees clockwise from north)``.
#: The sprite camera looks north from the south, so "south" faces the camera.
FACINGS = (
    ("S", "South (towards camera)", 180.0),
    ("SW", "South-west", 225.0),
    ("W", "West", 270.0),
    ("NW", "North-west", 315.0),
    ("N", "North (away)", 0.0),
    ("NE", "North-east", 45.0),
    ("E", "East", 90.0),
    ("SE", "South-east", 135.0),
)
DEFAULT_FACING = "S"

_EPS = 1e-4


def facing_heading(facing_id: str) -> float:
    for ident, _label, heading in FACINGS:
        if ident == facing_id:
            return heading
    raise KeyError(f"unknown facing {facing_id!r}")


def direction_for(heading: float, directions: int) -> int:
    """The Factorio direction (0 = north, clockwise) closest to ``heading`` degrees."""
    if directions < 1:
        raise ValueError(f"directions must be at least 1, got {directions}")
    return round((heading % 360.0) * directions / 360.0) % directions


def preview_animations(tier_id: str) -> tuple[str, ...]:
    """Animations of a tier the preview can show (the flipped shadow is render-only)."""
    return tuple(name for name in tier(tier_id).animation_names if name != FLIPPED_SHADOW)


def all_preview_animations() -> tuple[str, ...]:
    """Every previewable animation name over all tiers, in first-seen order. The index of a
    name is its stable enum number, so a pick survives switching tiers when both have it."""
    names = []
    for t in TIERS:
        for name in preview_animations(t.id):
            if name not in names:
                names.append(name)
    return tuple(names)


def preview_range(frame_range, loop: bool) -> tuple[int, int]:
    """Whole scene frames ``(frame_start, frame_end)`` that play an action's ``frame_range``.

    Covers the whole range, so playback never runs past the last key (which would hold the
    pose: the "freeze"). A loop plays the whole frames before its end, because the end
    repeats the first pose: playback wraps without showing the seam pose twice. Once-only
    plays up to the first whole frame at or after its end, so the last pose is shown.
    Frames below 0 are clamped to 0 (Blender's lowest scene start).
    """
    start, end = (float(v) for v in frame_range)
    if not (math.isfinite(start) and math.isfinite(end)):
        raise ValueError(f"frame range must be finite, got ({start}, {end})")
    if end < start:
        raise ValueError(f"frame range ends before it starts: ({start}, {end})")
    first = math.floor(start + _EPS)
    last = math.ceil(end - _EPS)
    if loop and last > first:
        last -= 1  # frames before the end only: the end is the start pose again
    first = max(first, 0)
    last = max(last, first)
    return first, last


def clamp_frame(frame: int, frame_range: tuple[int, int]) -> int:
    start, end = frame_range
    return min(max(int(frame), start), end)
