# SPDX-License-Identifier: GPL-3.0-or-later
"""Crop-box overlay: draws the preview animation's crop boxes in the sprite camera view.

A ``SpaceView3D`` draw handler (``POST_PIXEL``), added by :func:`register` and removed by
:func:`unregister`. It draws only while the toggle ``WindowManager.factorio_avatar_baker_
crop_overlay`` is on and the 3D view looks through the scene's Factorio camera. Each layer's
box (colour solid white, shadow grey) is drawn on the image plane; the stretches of an edge
the avatar's evaluated meshes cross, as they are posed now, are drawn red
(``render.fit.crossings``). The toggle is a window-manager property, so switching it never
marks the file changed. Only Blender imports this module.
"""

import bpy

from ..contract.animations import SHADOW, animation
from ..render import fit
from ..render import scene as render_scene
from . import render as render_ui
from .props import SCENE_PREVIEW, animation_of

WM_OVERLAY = "factorio_avatar_baker_crop_overlay"

COLOURS = {"main": (1.0, 1.0, 1.0, 0.9), SHADOW: (0.6, 0.6, 0.6, 0.7)}
RED = (1.0, 0.15, 0.1, 1.0)
WIDTH, RED_WIDTH = 1.5, 3.0

_handle = None


def overlay_on(context) -> bool:
    return bool(getattr(context.window_manager, WM_OVERLAY, False))


def _region_point(region, rv3d, u, v):
    from bpy_extras.view3d_utils import location_3d_to_region_2d

    point = location_3d_to_region_2d(region, rv3d, fit.ground_point(u, v))
    return None if point is None else (point.x, point.y, 0.0)


def _lines(segments, region, rv3d):
    """``{colour key: [region points, two per line]}`` of image-pixel segments."""
    lines = {}
    for (u0, v0), (u1, v1), key in segments:
        a = _region_point(region, rv3d, u0, v0)
        b = _region_point(region, rv3d, u1, v1)
        if a is not None and b is not None:
            lines.setdefault(key, []).extend((a, b))
    return lines


def _stroke(points, colour, width, region):
    import gpu
    from gpu_extras.batch import batch_for_shader

    shader = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    batch = batch_for_shader(shader, "LINES", {"pos": points})
    shader.uniform_float("viewportSize", (region.width, region.height))
    shader.uniform_float("lineWidth", width)
    shader.uniform_float("color", colour)
    batch.draw(shader)


def draw():
    """The draw callback. Never raises: a failing overlay must not break the viewport."""
    context = bpy.context
    try:
        if not overlay_on(context):
            return
        scene, region, rv3d = context.scene, context.region, context.region_data
        if rv3d is None or region is None or rv3d.view_perspective != "CAMERA":
            return
        camera = render_scene.own_objects(scene).get(render_scene.CAMERA)
        if camera is None or scene.camera != camera:
            return
        if render_scene.armature_of(scene) is None:
            return
        settings = getattr(scene, SCENE_PREVIEW)
        anim = animation(settings.tier, animation_of(settings))
        points = fit.scene_points(scene, context.evaluated_depsgraph_get())
        segments = []
        for layer in anim.layers:
            box = anim.boxes[layer]
            crossed = fit.crossings(fit.layer_pixels(points.xyz, layer), box)
            segments += [(a, b, "red" if red else layer)
                         for a, b, red in fit.edge_segments(box, crossed)]
        import gpu

        gpu.state.blend_set("ALPHA")
        for key, coords in _lines(segments, region, rv3d).items():
            if key == "red":
                _stroke(coords, RED, RED_WIDTH, region)
            else:
                _stroke(coords, COLOURS[key], WIDTH, region)
        gpu.state.blend_set("NONE")
    except Exception as error:  # noqa: BLE001 - drawing must never raise into Blender
        print(f"factorio_avatar_baker overlay: {error}")


def _redraw_views(_self, context):
    for window in getattr(context.window_manager, "windows", ()):
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


@bpy.app.handlers.persistent
def _forget_fit(_dummy=None):
    """A newly loaded file has not been checked."""
    render_ui.fit_lines = None


def registered() -> bool:
    return _handle is not None


def register():
    global _handle
    setattr(bpy.types.WindowManager, WM_OVERLAY, bpy.props.BoolProperty(
        name="Crop Box Overlay",
        description="Draw the preview animation's crop boxes in the sprite camera view; "
        "edges turn red where the avatar crosses them",
        default=False,
        update=_redraw_views,
    ))
    if _handle is None:
        _handle = bpy.types.SpaceView3D.draw_handler_add(draw, (), "WINDOW", "POST_PIXEL")
    if _forget_fit not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_forget_fit)


def unregister():
    global _handle
    if _forget_fit in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_forget_fit)
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, "WINDOW")
        _handle = None
    delattr(bpy.types.WindowManager, WM_OVERLAY)
