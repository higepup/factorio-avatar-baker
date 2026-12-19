# SPDX-License-Identifier: GPL-3.0-or-later
"""Render scene framing maths (render/scene.py), without Blender."""

import math

import pytest
from factorio_avatar_baker.contract import animations
from factorio_avatar_baker.contract import camera as cam
from factorio_avatar_baker.contract.animations import Box
from factorio_avatar_baker.render import scene

ALL_BOXES = [
    box for t in animations.TIERS for anim in t.animations for box in anim.boxes.values()
]


def project_with_frame(frame, box, point):
    """Blender's orthographic camera with ``frame`` values, as plain maths: world point →
    image pixel relative to the anchor. Horizontal sensor fit; shifts in image widths."""
    x, y, z = point
    elev = math.radians(cam.CAMERA_ELEVATION_DEG)
    right, up = x, y * math.sin(elev) + z * math.cos(elev)  # camera plane, metres
    pixel_w = frame.ortho_scale / frame.resolution_x  # metres per pixel across
    pixel_h = pixel_w * frame.pixel_aspect_y / frame.pixel_aspect_x
    centre_right = frame.shift_x * frame.ortho_scale
    centre_up = frame.shift_y * frame.ortho_scale
    col = (right - centre_right) / pixel_w + frame.resolution_x / 2
    row = frame.resolution_y / 2 - (up - centre_up) / pixel_h
    return col + box.left, row + box.top


def test_full_box_covers_every_crop_box():
    full = scene.full_box()
    for box in ALL_BOXES:
        assert full.left <= box.left and box.right <= full.right
        assert full.top <= box.top and box.bottom <= full.bottom
    assert {full.left, full.top, full.right, full.bottom} <= {
        v for b in ALL_BOXES for v in (b.left, b.top, b.right, b.bottom)
    }


@pytest.mark.parametrize("box", [scene.full_box(), *sorted(set(ALL_BOXES), key=repr)], ids=repr)
def test_camera_frame_matches_contract_projection(box):
    frame = scene.camera_frame(box)
    assert (frame.resolution_x, frame.resolution_y) == (box.width, box.height)
    assert frame.pixel_aspect_x >= 1 and frame.pixel_aspect_y >= 1
    for point in [(0, 0, 0), (0, 0, 1.6), (0.4, -0.2, 1.1), (-0.9, 0.6, 0.3), (2.0, 0, 0)]:
        got = project_with_frame(frame, box, point)
        assert got == pytest.approx(cam.project(*point), abs=1e-9), point


@pytest.mark.parametrize("box", [scene.full_box(), *sorted(set(ALL_BOXES), key=repr)], ids=repr)
def test_camera_frame_at_2x(box):
    """A 2× box frames the same metres with twice the pixels; the projection, in 2× pixels,
    is the contract's times 2, and the border of a crop box is the same fraction."""
    one, two = scene.camera_frame(box), scene.camera_frame(box.scaled(2), 2)
    assert (two.resolution_x, two.resolution_y) == (2 * box.width, 2 * box.height)
    assert two.ortho_scale == pytest.approx(one.ortho_scale)
    assert (two.shift_x, two.shift_y) == pytest.approx((one.shift_x, one.shift_y))
    for point in [(0, 0, 0), (0, 0, 1.6), (0.4, -0.2, 1.1)]:
        x, y = cam.project(*point)
        got = project_with_frame(two, box.scaled(2), point)
        assert got == pytest.approx((2 * x, 2 * y), abs=1e-9), point
    full = scene.full_box()
    if box != full:
        assert scene.crop_border(full.scaled(2), box.scaled(2)) == pytest.approx(
            scene.crop_border(full, box))


def test_anchor_pixel():
    box = animations.animation("none", "idle").boxes[animations.MAIN]
    frame = scene.camera_frame(box)
    assert project_with_frame(frame, box, (0, 0, 0)) == pytest.approx((0, 0))


def test_crop_border():
    full = Box(-100, -200, 300, 100)
    assert scene.crop_border(full, full) == (0, 1, 0, 1)
    assert scene.crop_border(full, Box(0, -100, 100, 0)) == pytest.approx(
        (0.25, 0.5, 1 / 3, 2 / 3)
    )
    with pytest.raises(ValueError):
        scene.crop_border(Box(0, 0, 10, 10), Box(-2, 0, 10, 10))
    for box in ALL_BOXES:
        min_x, max_x, min_y, max_y = scene.crop_border(scene.full_box(), box)
        assert 0 <= min_x < max_x <= 1 and 0 <= min_y < max_y <= 1


def test_camera_looks_north_and_down_through_the_anchor():
    x, y, z = scene.camera_location()
    rx, ry, rz = scene.camera_rotation()
    elev = math.radians(cam.CAMERA_ELEVATION_DEG)
    assert x == 0 and y < 0 < z
    assert math.atan2(z, -y) == pytest.approx(elev)
    assert math.hypot(y, z) == pytest.approx(scene.CAMERA_DISTANCE)
    assert (rx, ry, rz) == pytest.approx((math.pi / 2 - elev, 0, 0))
    near, far = scene.CAMERA_CLIP
    assert near < scene.CAMERA_DISTANCE - 3 and scene.CAMERA_DISTANCE + 3 < far


def rotate_z_axis(euler):
    """Local +Z after an XYZ Euler rotation (X, then Y, then Z)."""
    a, b, c = euler
    v = (0.0, 0.0, 1.0)
    v = (v[0], v[1] * math.cos(a) - v[2] * math.sin(a), v[1] * math.sin(a) + v[2] * math.cos(a))
    v = (v[0] * math.cos(b) + v[2] * math.sin(b), v[1], -v[0] * math.sin(b) + v[2] * math.cos(b))
    return (v[0] * math.cos(c) - v[1] * math.sin(c), v[0] * math.sin(c) + v[1] * math.cos(c), v[2])


def test_sun_points_at_contract_direction():
    assert rotate_z_axis(scene.sun_rotation()) == pytest.approx(cam.SUN_DIRECTION)


def test_roles_and_props():
    assert set(scene.OBJECT_ROLES) == {"camera", "sun", "shadow_catcher", *animations.PROPS}
    assert set(scene.PROP_BOXES) == set(animations.PROPS)
    assert scene.OWN_KEY == "fab_own"
    for boxes in scene.PROP_BOXES.values():
        for _centre, size, material in boxes:
            assert all(0 < s < 1 for s in size)
            assert material in scene.COLOURS
