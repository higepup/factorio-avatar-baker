# SPDX-License-Identifier: GPL-3.0-or-later
"""Regenerate the Blender-saved PNG fixtures in this folder.

Run with Blender 4.5+ (or the ``bpy`` module from PyPI):

    blender -b --factory-startup --python-exit-code 1 --python tests/fixtures/png/make_fixtures.py

Renders a tiny Cycles scene with a transparent background and saves it the ways the
baker does: 8-bit RGBA, 8-bit RGB and 16-bit RGBA. Blender then loads each file back and
its own decoded pixels go into ``expected.npz`` (top row first, 0-255 or 0-65535), so the
pytest compares our reader against Blender's, not against itself.
"""

from pathlib import Path

import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
WIDTH, HEIGHT = 24, 16
SAVES = {  # file stem: (color_mode, color_depth)
    "blender_rgba8": ("RGBA", "8"),
    "blender_rgb8": ("RGB", "8"),
    "blender_rgba16": ("RGBA", "16"),
}


def build_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False
    scene.render.resolution_x, scene.render.resolution_y = WIDTH, HEIGHT
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.compression = 15

    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, location=(0, 0, 0))
    material = bpy.data.materials.new("fixture")
    material.use_nodes = True
    material.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (
        0.8,
        0.3,
        0.1,
        1.0,
    )
    bpy.context.object.data.materials.append(material)

    bpy.ops.object.light_add(type="SUN", location=(2, -2, 4))
    bpy.context.object.data.energy = 4.0
    bpy.ops.object.camera_add(location=(0, -4, 0.3), rotation=(1.5, 0, 0))
    scene.camera = bpy.context.object
    return scene


def blender_pixels(path, depth):
    image = bpy.data.images.load(str(path))
    image.colorspace_settings.name = "Non-Color"  # no sRGB → linear on 16-bit floats
    image.alpha_mode = "STRAIGHT"
    w, h = image.size
    pixels = np.empty(w * h * image.channels, np.float32)
    image.pixels.foreach_get(pixels)
    pixels = pixels.reshape(h, w, image.channels)[::-1]
    scale = 65535 if depth == "16" else 255
    return np.rint(pixels * scale).astype(np.uint16 if depth == "16" else np.uint8)


def main():
    scene = build_scene()
    bpy.ops.render.render()
    render = bpy.data.images["Render Result"]
    expected = {}
    for stem, (mode, depth) in SAVES.items():
        scene.render.image_settings.color_mode = mode
        scene.render.image_settings.color_depth = depth
        path = HERE / f"{stem}.png"
        render.save_render(str(path), scene=scene)
        expected[stem] = blender_pixels(path, depth)
    np.savez_compressed(HERE / "expected.npz", **expected)
    print("wrote", ", ".join(expected))


main()
