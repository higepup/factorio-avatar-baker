# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for the colour and shadow passes (render/passes.py).

Builds the Mixamo-named test rig of poses_check.py with box body parts bone-parented to it,
builds the render scene and renders single frames with Cycles: both files at the crop-box
size, colour without the shadow catcher, shadow black with alpha east of the anchor, the
scene's own settings put back.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/passes_check.py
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
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PACKAGE = "factorio_avatar_baker"

#: Body boxes: (bone, centre in world metres, size), the rig standing at the origin facing -Y.
BODY = (
    ("mixamorig:Spine1", (0.0, 0.0, 1.20), (0.34, 0.20, 0.50)),
    ("mixamorig:Head", (0.0, 0.0, 1.60), (0.22, 0.22, 0.24)),
    ("mixamorig:Hips", (0.0, 0.0, 0.92), (0.30, 0.20, 0.16)),
    ("mixamorig:LeftLeg", (-0.09, 0.0, 0.45), (0.12, 0.12, 0.80)),
    ("mixamorig:RightLeg", (0.09, 0.0, 0.45), (0.12, 0.12, 0.80)),
)


def load(name, path, package=False):
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=[str(path.parent)] if package else None
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def add_body(rig):
    bpy.context.view_layer.update()
    for bone, centre, size in BODY:
        mesh = bpy.data.meshes.new(bone)
        hx, hy, hz = (s / 2 for s in size)
        verts = [(x, y, z) for x in (-hx, hx) for y in (-hy, hy) for z in (-hz, hz)]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        mesh.from_pydata(verts, [], faces)
        obj = bpy.data.objects.new(bone.split(":")[-1], mesh)
        bpy.context.scene.collection.objects.link(obj)
        obj.parent = rig
        obj.parent_type = "BONE"
        obj.parent_bone = bone
        bpy.context.view_layer.update()
        obj.matrix_world = Matrix.Translation(centre)


def same(a, b, tol=1e-6):
    return all(abs(a[r][c] - b[r][c]) <= tol for r in range(4) for c in range(4))


def alpha_columns(rgba):
    cols = (rgba[:, :, 3] > 8).any(axis=0).nonzero()[0]
    return cols.min(), cols.max()


def main():
    package = load(PACKAGE, ROOT / "__init__.py", package=True)
    poses_check = load("fab_poses_check", HERE / "poses_check.py")
    from factorio_avatar_baker.contract.animations import (
        FLIPPED_SHADOW,
        MAIN,
        animation,
        frame_path,
    )
    from factorio_avatar_baker.output.png import read_png
    from factorio_avatar_baker.render import passes
    from factorio_avatar_baker.render import scene as render_scene

    package.register()
    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_passes_"))
    folder.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    rig = poses_check.make_rig()
    add_body(rig)
    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    own = render_scene.build(scene)
    assert render_scene.GUN in own, "props need the mapped right hand"
    catcher = own[render_scene.SHADOW_CATCHER]

    # The rig faces south (-Y); the scene's own settings must survive the passes.
    base = rig.matrix_world.copy()
    scene.cycles.samples = 77
    scene.cycles.max_bounces = 9

    # Headings: direction 2 of 8 is east (+X), the flipped shadow is mirrored.
    with passes.posed(scene, "none", "idle_with_gun", 2, 0):
        forward = rig.matrix_world.to_3x3() @ Vector((0, 0, 1))  # character forward in data
        assert (forward.normalized() - Vector((1, 0, 0))).length < 1e-5, forward
        assert own[render_scene.GUN].visible_get() and not own[render_scene.PICKAXE].visible_get()
    assert same(rig.matrix_world, base)
    with passes.posed(scene, "none", FLIPPED_SHADOW, 0, 0):
        assert rig.matrix_world.determinant() < 0
    assert same(rig.matrix_world, base)

    frames = folder / "frames"
    cases = [("none", "idle_with_gun", 0, 0), ("none", "mining_with_tool", 3, 5),
             ("none", FLIPPED_SHADOW, 0, 0), ("mech", "take_off", 6, 15)]
    for tier_id, name, direction, frame in cases:
        anim = animation(tier_id, name)
        written = passes.render_frame(scene, frames, tier_id, name, direction, frame)
        assert set(written) == set(anim.layers), written
        for layer, path in written.items():
            box = anim.boxes[layer]
            assert path == frames / frame_path(tier_id, name, direction, frame, layer)
            rgba = read_png(path)
            assert rgba.shape == (box.height, box.width, 4), (path, rgba.shape, box)
            anchor_x = -box.left
            if layer == MAIN:
                assert rgba[:, :, 3].max() == 255, path
                # Only the avatar: no shadow catcher in the colour frame.
                for corner in (rgba[0, 0], rgba[0, -1], rgba[-1, 0], rgba[-1, -1]):
                    assert corner[3] == 0, (path, corner)
                left, right = alpha_columns(rgba)
                assert left < anchor_x < right, (path, left, right, anchor_x)
            else:
                assert not rgba[:, :, :3].any(), f"{path}: shadow colour must be black"
                assert rgba[:, :, 3].max() > 64, path
                left, right = alpha_columns(rgba)
                assert right > anchor_x + 40, (path, left, right, anchor_x)  # falls east
        print("rendered", tier_id, name, direction, frame, sorted(written))

    # 2× resolution at the Best preset: frames twice the crop box each way, the avatar and
    # its shadow where the 1× frame has them (scaled by 2).
    frames2 = folder / "frames_2x"
    anim = animation("none", "idle_with_gun")
    written = passes.render_frame(scene, frames2, "none", "idle_with_gun", 0, 0,
                                  quality=passes.BEST, resolution=2)
    full = render_scene.full_box()
    assert (scene.render.resolution_x, scene.render.resolution_y) == (2 * full.width,
                                                                      2 * full.height)
    for layer, path in written.items():
        box = anim.boxes[layer]
        rgba2 = read_png(path)
        assert rgba2.shape == (2 * box.height, 2 * box.width, 4), (path, rgba2.shape)
        rgba1 = read_png(frames / frame_path("none", "idle_with_gun", 0, 0, layer))
        (l1, r1), (l2, r2) = alpha_columns(rgba1), alpha_columns(rgba2)
        # The faint shadow tip moves a few pixels with any change of sampling (1× Best ends
        # 2 px past 1× Fast), so the shadow gets more slack than the avatar's hard edges.
        tol = 3 if layer == MAIN else 6
        assert abs(l2 - 2 * l1) <= tol and abs(r2 - 2 * r1) <= tol, (layer, l1, r1, l2, r2)
        # Same coverage: the 2× alpha, averaged over 2×2 blocks, is close to the 1× alpha.
        down = rgba2[:, :, 3].astype(float).reshape(box.height, 2, box.width, 2).mean((1, 3))
        mean_diff = abs(down - rgba1[:, :, 3]).mean()
        assert mean_diff < 12, (layer, mean_diff)
        print("rendered 2x BEST", layer, rgba2.shape[:2], f"mean alpha diff {mean_diff:.2f}")
    passes.setup(scene)  # back to 1×
    assert (scene.render.resolution_x, scene.render.resolution_y) == (full.width, full.height)

    # Settings and visibility are put back; no temp files left.
    assert scene.cycles.samples == 77 and scene.cycles.max_bounces == 9
    assert not catcher.hide_render
    assert all(obj.visible_camera for obj in scene.objects if obj.type == "MESH")
    assert same(rig.matrix_world, base)
    assert not list(frames.rglob("*.tmp")), list(frames.rglob("*.tmp"))
    assert scene.render.engine == "CYCLES"

    # No armature → a clear error.
    from factorio_avatar_baker.rig.bone_map import SCENE_ARMATURE

    setattr(scene, SCENE_ARMATURE, None)
    try:
        passes.render_frame(scene, frames, "none", "idle", 0, 0)
    except passes.PassError:
        pass
    else:
        raise AssertionError("render without an armature should fail")

    package.unregister()
    print("ALL CHECKS PASSED", bpy.app.version_string)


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
