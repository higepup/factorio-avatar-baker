# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for the topology fallback (rig/topology.py) on real Blender armatures.

Builds the synthetic skeletons of tests/fixtures/skeleton.py (random bone names) as
armatures: facing -Y, +Y and Y-up (+Z), and one with digitigrade legs; maps them with Map
Bones and checks the stored map and the digitigrade warning.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/topology_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
"""

import importlib.util
import os
import sys
import traceback
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "factorio_avatar_baker"
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))

import skeleton  # noqa: E402


def load_package():
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


def make_armature(name, bones):
    """An armature object from ``(name, parent, head, tail, deform)`` tuples."""
    data = bpy.data.armatures.new(name)
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    for bone_name, _parent, head, tail, deform in bones:
        bone = data.edit_bones.new(bone_name)
        bone.head = head
        bone.tail = tail
        bone.use_deform = deform
    for bone_name, parent, *_ in bones:
        if parent:
            data.edit_bones[bone_name].parent = data.edit_bones[parent]
    bpy.ops.object.mode_set(mode="OBJECT")
    mesh = bpy.data.objects.new(name + "Body", bpy.data.meshes.new(name + "Body"))
    bpy.context.scene.collection.objects.link(mesh)
    mesh.modifiers.new("Armature", "ARMATURE").object = obj
    return obj


def main():
    package = load_package()
    from factorio_avatar_baker.rig import bone_map as bm
    from factorio_avatar_baker.rig import detect, topology
    from factorio_avatar_baker.rig.bone_map import SCENE_ARMATURE

    package.register()
    cases = [
        ("FacingMinusY", {"seed": 1, "facing": "-Y"}, "-Y", ()),
        ("FacingPlusY", {"seed": 2, "facing": "+Y", "arms": "A"}, "+Y", ()),
        ("YUp", {"seed": 3, "facing": "y_up", "split_pelvis": True}, "+Z", ()),
        ("Digitigrade", {"seed": 4, "facing": "+Y", "digitigrade": True}, "+Y", ("left", "right")),
    ]
    for name, options, facing, digitigrade in cases:
        bpy.ops.wm.read_homefile(use_empty=True)
        bones, expected = skeleton.build(**options)
        avatar = make_armature(name, bones)

        result = topology.topology_map(
            topology.bones_from_armature(avatar.data), detect._is_helper
        )
        assert result.mapping == expected, (name, result.mapping)
        assert result.facing == facing, (name, result.facing)
        assert result.digitigrade == digitigrade, (name, result.digitigrade)

        assert detect.armature_map(avatar) == (detect.TOPOLOGY, expected), name
        assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
        assert getattr(bpy.context.scene, SCENE_ARMATURE) == avatar
        assert bm.read_map(avatar) == expected, name
        assert bm.missing_required(avatar) == ()
        assert detect.digitigrade_legs(avatar, bm.read_map(avatar)) == digitigrade, name
        print(f"{name}: {len(expected)} bones, facing {facing}, digitigrade {digitigrade}")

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
