# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for Find Textures (rig/textures.py) on a fixture with unlinked image paths.

Writes small PNGs into a texture folder, builds an avatar .blend whose materials point at
missing files (a Windows path, a relative path with another extension, a shared image, an
image with no file path) or are a plain colour, makes the Factorio copy and runs Find Textures
on it. A plain colour (Base Color not linked) is neither warned about nor changed, even with a
file of exactly its name in the folder.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/textures_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
Files go to $FAB_TEST_DIR, or a new temp folder.
"""

import importlib.util
import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "factorio_avatar_baker"


def load_package():
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


def write_texture(path, colour):
    import numpy as np
    from factorio_avatar_baker.output.png import write_png

    path.parent.mkdir(parents=True, exist_ok=True)
    write_png(path, np.full((4, 4, 4), (*colour, 255), dtype=np.uint8))


def material(name, image_path=None, image=None, principled=True):
    """A node material; with ``image_path``/``image`` an image node on its base colour."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    bsdf = tree.nodes["Principled BSDF"]
    if not principled:
        tree.nodes.remove(bsdf)
        emission = tree.nodes.new("ShaderNodeEmission")
        tree.links.new(emission.outputs[0], tree.nodes["Material Output"].inputs["Surface"])
        bsdf = emission
    if image_path is not None:
        image = bpy.data.images.new(Path(image_path.replace("\\", "/")).name, 4, 4)
        image.source = "FILE"
        image.filepath = image_path
    if image is not None:
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = image
        tree.links.new(node.outputs["Color"], bsdf.inputs[0])
    return mat


def mesh_with(name, materials):
    obj = bpy.data.objects.new(name, bpy.data.meshes.new(name))
    bpy.context.scene.collection.objects.link(obj)
    for mat in materials:
        obj.data.materials.append(mat)
    return obj


def base_colour_image(mat):
    socket = mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"]
    assert socket.is_linked, mat.name
    node = socket.links[0].from_node
    assert node.type == "TEX_IMAGE", node.type
    return node.image


def assert_plain(mat, colour):
    """``mat`` is still a plain colour: two nodes, Base Color unlinked and unchanged."""
    socket = mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"]
    assert not socket.is_linked, mat.name
    assert len(mat.node_tree.nodes) == 2, [node.name for node in mat.node_tree.nodes]
    pairs = zip(socket.default_value, colour, strict=True)
    assert all(abs(a - b) < 1e-6 for a, b in pairs), mat.name


def resolves_to(image, path):
    return Path(bpy.path.abspath(image.filepath)).resolve() == path.resolve()


def main():
    package = load_package()
    from factorio_avatar_baker.rig.textures import find_textures, missing_base_colour

    package.register()
    work = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_tex_"))
    avatar_dir = work / "avatar"
    folder = work / "textures"
    avatar_dir.mkdir(parents=True, exist_ok=True)
    write_texture(folder / "Body.png", (200, 150, 120))
    write_texture(folder / "maps" / "Hair_Col.png", (40, 30, 20))
    write_texture(folder / "Face_BaseColor.png", (220, 180, 160))
    write_texture(folder / "Face_Normal.png", (128, 128, 255))
    write_texture(folder / "a" / "Eyes.png", (0, 0, 255))
    write_texture(folder / "b" / "Eyes.png", (0, 255, 0))
    write_texture(work / "own" / "Skin.png", (255, 0, 0))
    write_texture(folder / "EyeWhite.png", (255, 255, 255))

    bpy.ops.wm.read_homefile(use_empty=True)
    shared = bpy.data.images.new("Body.png", 4, 4)
    shared.source = "FILE"
    shared.filepath = "C:\\Avatar\\Textures\\Body.png"
    skin = bpy.data.images.load(str(work / "own" / "Skin.png"))
    no_path = bpy.data.images.new("Face", 4, 4)
    no_path.source = "FILE"
    assert no_path.filepath == ""
    mats = {
        "Body": material("Body", image=shared),
        "Arms": material("Arms", image=shared),
        "Hair": material("Hair", "//missing/hair_col.TGA"),
        "Face": material("Face", image=no_path),
        "EyeWhite": material("EyeWhite"),
        "Eyes": material("Eyes", "C:\\Avatar\\Eyes.png"),
        "Cloth": material("Cloth", "C:\\Avatar\\Cloth_main.png"),
        "Skin": material("Skin", image=skin),
        "Glow": material("Glow", "C:\\Avatar\\Glow.png", principled=False),
        "Plain": material("Plain", principled=False),
    }
    white = (0.95, 0.95, 0.9, 1.0)
    mats["EyeWhite"].node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = white
    mesh_with("Avatar", mats.values())
    original = avatar_dir / "avatar.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(original))

    expected_missing = ["Body", "Arms", "Hair", "Face", "Eyes", "Cloth", "Glow"]
    assert missing_base_colour(bpy.context.scene) == expected_missing, missing_base_colour(
        bpy.context.scene
    )

    # Find Textures only runs in a working copy.
    folder_arg = {"directory": str(folder) + os.sep}
    try:
        bpy.ops.factorio_avatar_baker.find_textures(**folder_arg)
    except RuntimeError as error:
        assert "Make a Factorio copy first" in str(error), error
    else:
        raise AssertionError("Find Textures ran outside a working copy")
    assert not Path(bpy.path.abspath(shared.filepath)).is_file()

    assert bpy.ops.factorio_avatar_baker.make_factorio_copy() == {"FINISHED"}
    copy = avatar_dir / "avatar_factorio.blend"
    assert Path(bpy.data.filepath) == copy

    # Saving remaps paths (a Windows path becomes //../C:/... on Linux): compare with these.
    untouched = {name: base_colour_image(mats[name]).filepath for name in ("Eyes", "Cloth")}
    report = find_textures(bpy.context.scene, folder)
    print(report.summary())
    assert sorted(report.linked) == ["Body", "Face", "Hair"], report.linked
    assert sorted(report.unmatched) == ["Cloth", "Eyes", "Glow"], report.unmatched
    assert "2 files match by file name" in report.unmatched["Eyes"]
    assert "no file with a matching name" in report.unmatched["Cloth"]
    assert "no Principled BSDF" in report.unmatched["Glow"]
    assert sorted(report.fine) == ["Arms", "EyeWhite", "Plain", "Skin"], report.fine

    mats = {name: bpy.data.materials[name] for name in mats}
    # Matched by the missing image's own name: relinked in place, so Arms (shared) is fixed.
    assert base_colour_image(mats["Body"]) == shared
    assert base_colour_image(mats["Arms"]) == shared
    assert resolves_to(shared, folder / "Body.png")
    assert shared.filepath.startswith("//"), shared.filepath
    assert abs(shared.pixels[0] - 200 / 255) < 0.02, shared.pixels[0]  # loads the file
    assert shared.has_data and tuple(shared.size) == (4, 4)
    assert resolves_to(base_colour_image(mats["Hair"]), folder / "maps" / "Hair_Col.png")
    # An image with no file path: its own image, by the material name + suffix.
    assert resolves_to(base_colour_image(mats["Face"]), folder / "Face_BaseColor.png")
    assert no_path.filepath == ""
    # A plain colour stays one, though EyeWhite.png matches its name exactly.
    assert_plain(mats["EyeWhite"], white)
    # Not guessed: unmatched and correct ones keep their paths.
    for name, path in untouched.items():
        assert base_colour_image(mats[name]).filepath == path, name
    assert resolves_to(base_colour_image(mats["Skin"]), work / "own" / "Skin.png")
    assert missing_base_colour(bpy.context.scene) == ["Eyes", "Cloth", "Glow"]

    # The links survive saving and reopening the copy (relative paths next to the original).
    bpy.ops.wm.save_mainfile()
    bpy.ops.wm.open_mainfile(filepath=str(copy))
    assert missing_base_colour(bpy.context.scene) == ["Eyes", "Cloth", "Glow"]
    assert resolves_to(base_colour_image(bpy.data.materials["Face"]), folder / "Face_BaseColor.png")

    # A second run changes nothing; the operator reports and finishes.
    assert bpy.ops.factorio_avatar_baker.find_textures(**folder_arg) == {"FINISHED"}
    again = find_textures(bpy.context.scene, folder)
    assert again.linked == {} and sorted(again.unmatched) == ["Cloth", "Eyes", "Glow"]
    assert len(bpy.data.materials["Face"].node_tree.nodes) == 3
    assert_plain(bpy.data.materials["EyeWhite"], white)

    # The original file was never touched.
    bpy.ops.wm.open_mainfile(filepath=str(original))
    assert missing_base_colour(bpy.context.scene) == expected_missing

    package.unregister()
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    # os._exit: the PyPI bpy module can hang at interpreter exit.
    try:
        main()
    except BaseException:
        traceback.print_exc()
        code = 1
    else:
        code = 0
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
