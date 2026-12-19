# SPDX-License-Identifier: GPL-3.0-or-later
"""Sprite camera, sun, scale and projection as plain data. No bpy.

Only ``SPRITE_SCALE`` and the render resolution reach the generated Lua (as ``scale``,
:func:`sprite_scale`); crop boxes and shifts come from ``contract.animations``. The camera
and sun can be tuned without a mod version bump, but must stay fixed between renders so a
skin looks the same across re-renders.

Coordinates: Blender world space, metres, ``+X`` east, ``+Y`` north, ``+Z`` up. The anchor
(the Factorio entity position) is the world origin on the ground under the avatar's root.
Image space: pixels relative to the anchor, ``+x`` right, ``+y`` down.
"""

import math

#: ``scale`` of every sprite layer in the generated Lua (vanilla high resolution).
SPRITE_SCALE = 0.5

#: Factorio draws 32 px per tile at scale 1, so a scale-0.5 sprite has 64 px per tile.
PIXELS_PER_TILE = round(32 / SPRITE_SCALE)

#: One tile is one metre in the render scene.
METRES_PER_TILE = 1.0

#: Image pixels per scene metre, horizontally, along the ground and vertically.
PIXELS_PER_METRE = PIXELS_PER_TILE / METRES_PER_TILE

#: Render resolutions: a factor on every pixel size (crop boxes, frames, sheets). At 2× the
#: sprites have twice the pixels in each direction and the Lua ``scale`` halves, so they
#: cover the same tiles in game. Crop boxes, shifts and :func:`project` stay in 1× pixels.
#: The resolution reaches the Lua (``scale``, ``width``, ``height``, sheet files), so
#: switching it changes the mod version (decision 0038).
RESOLUTIONS = (1, 2)
DEFAULT_RESOLUTION = 1


def check_resolution(resolution) -> int:
    """``resolution`` as an int, or ``ValueError`` if it is not one of :data:`RESOLUTIONS`."""
    if isinstance(resolution, bool) or resolution not in RESOLUTIONS:
        raise ValueError(f"resolution {resolution!r}: use one of {RESOLUTIONS}")
    return int(resolution)


def sprite_scale(resolution: int = DEFAULT_RESOLUTION) -> float:
    """The Lua ``scale`` of a sprite rendered at ``resolution``: 0.5 at 1×, 0.25 at 2×."""
    return SPRITE_SCALE / check_resolution(resolution)


def pixels_per_metre(resolution: int = DEFAULT_RESOLUTION) -> float:
    """Image pixels per scene metre at ``resolution``."""
    return PIXELS_PER_METRE * check_resolution(resolution)


#: Height the avatar is scaled to (ground to top of head, standing in rest pose), so every
#: avatar is about as tall as the vanilla engineer and fits the fixed crop boxes.
AVATAR_HEIGHT = 1.6

#: Orthographic camera looking north (from the south), tilted down by this angle from the
#: horizontal. Directions turn the avatar, never the camera.
CAMERA_ELEVATION_DEG = 45.0

#: The rendered image is stretched vertically by ``1 / sin(elevation)`` so a ground tile is
#: as tall as it is wide (Factorio's grid is square on screen). Render may realise this by
#: scaling the scene or the output; :func:`project` is the reference.
CAMERA_VERTICAL_STRETCH = 1 / math.sin(math.radians(CAMERA_ELEVATION_DEG))

#: Sun: light travels towards the east, so shadows fall to the right like vanilla's
#: (vanilla shadow layers are shifted ~1 tile east). Elevation above the horizon.
SUN_ELEVATION_DEG = 35.0

#: Unit vector from the scene towards the sun (west and up).
SUN_DIRECTION = (
    -math.cos(math.radians(SUN_ELEVATION_DEG)),
    0.0,
    math.sin(math.radians(SUN_ELEVATION_DEG)),
)


def project(x: float, y: float, z: float) -> tuple[float, float]:
    """Image position in pixels (relative to the anchor, y down) of a world point in metres.

    Reference for the camera set-up and for crop-box reports: a point ``h`` metres up and a
    point ``h`` metres north both land ``h * PIXELS_PER_METRE`` pixels above the anchor at
    the default 45° elevation.
    """
    elev = math.radians(CAMERA_ELEVATION_DEG)
    up = (y * math.sin(elev) + z * math.cos(elev)) * CAMERA_VERTICAL_STRETCH
    return x * PIXELS_PER_METRE, -up * PIXELS_PER_METRE


def shadow_point(x: float, y: float, z: float) -> tuple[float, float, float]:
    """Where the sun casts a world point onto the ground plane (``z = 0``)."""
    sx, sy, sz = SUN_DIRECTION
    t = z / sz
    return x - sx * t, y - sy * t, 0.0
