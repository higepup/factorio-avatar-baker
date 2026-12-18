# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for the armature pick and the stored bone map (rig/bone_map.py, rig/props.py).

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/bone_map_check.py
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
PREFIX = "mixamorig:"


def load_package():
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


def make_armature(name, bone_names, parents):
    """An armature object with a chain of bones; ``parents`` maps a bone to its parent."""
    data = bpy.data.armatures.new(name)
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    for index, bone_name in enumerate(bone_names):
        bone = data.edit_bones.new(bone_name)
        bone.head = (0.0, 0.0, index * 0.1)
        bone.tail = (0.0, 0.0, index * 0.1 + 0.05)
    for bone_name, parent in parents.items():
        if parent:
            data.edit_bones[bone_name].parent = data.edit_bones[parent]
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


def skin(armature, name):
    mesh = bpy.data.objects.new(name, bpy.data.meshes.new(name))
    bpy.context.scene.collection.objects.link(mesh)
    mesh.modifiers.new("Armature", "ARMATURE").object = armature
    return mesh


def main():
    package = load_package()
    from factorio_avatar_baker.contract import humanoid
    from factorio_avatar_baker.rig import bone_map as bm
    from factorio_avatar_baker.rig.bone_map import SCENE_ARMATURE

    package.register()
    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_bones_"))
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "mixamo_rig.blend"

    bpy.ops.wm.read_homefile(use_empty=True)
    # A Mixamo rig as the FBX importer names it, with Mixamo's extra end bones.
    names = {bone: PREFIX + name for bone, name in bm.MIXAMO.items()}
    parents = {}
    for bone, name in names.items():
        parent = humanoid.effective_parent(bone, names)
        parents[name] = names[parent] if parent else None
    extra = {PREFIX + "HeadTop_End": names["head"], PREFIX + "LeftToe_End": names["leftToes"]}
    parents.update(extra)
    avatar = make_armature("Armature", list(names.values()) + list(extra), parents)
    # A second armature with more bones but fewer skinned meshes must not be picked.
    decoy_names = [f"Bone{i}" for i in range(100)]
    decoy = make_armature("Props", decoy_names, {})
    skin(avatar, "Body")
    skin(avatar, "Hair")
    skin(decoy, "Sword")
    bpy.data.objects.new("Lamp", None)

    assert bm.pick_armature(bpy.context.scene.objects) == avatar
    assert getattr(bpy.context.scene, SCENE_ARMATURE) is None
    assert bm.missing_required(avatar) == humanoid.REQUIRED  # nothing stored yet

    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    assert getattr(bpy.context.scene, SCENE_ARMATURE) == avatar
    expected = {bone: names[bone] for bone in humanoid.BONES if bone in names}
    assert bm.read_map(avatar) == expected, bm.read_map(avatar)
    assert len(expected) == len(humanoid.BONES) - 1  # all but jaw: Mixamo has none
    assert bm.missing_required(avatar) == ()
    props = getattr(avatar.data, bm.PROPERTY)
    assert props.leftUpperArm == PREFIX + "LeftArm"

    # Saved in the file: survives save and reload.
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.read_homefile(use_empty=True)
    assert "Armature" not in bpy.data.objects
    bpy.ops.wm.open_mainfile(filepath=str(path))
    avatar = bpy.data.objects["Armature"]
    assert getattr(bpy.context.scene, SCENE_ARMATURE) == avatar
    assert bm.read_map(avatar) == expected
    assert bm.missing_required(avatar) == ()

    # The scene's armature is kept on a re-run even if another rig gains meshes.
    for index in range(3):
        skin(bpy.data.objects["Props"], f"Shield{index}")
    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    assert getattr(bpy.context.scene, SCENE_ARMATURE) == avatar

    # Unmapped and vanished required bones are listed, in BONES order.
    stored = dict(expected)
    del stored["leftHand"]
    bm.write_map(avatar, stored)
    bpy.context.view_layer.objects.active = avatar
    bpy.ops.object.mode_set(mode="EDIT")
    avatar.data.edit_bones.remove(avatar.data.edit_bones[names["head"]])
    bpy.ops.object.mode_set(mode="OBJECT")
    assert bm.missing_required(avatar) == ("head", "leftHand"), bm.missing_required(avatar)
    assert bm.read_map(avatar)["head"] == names["head"]

    # An armature the known tables don't know maps nothing, and says so.
    other = make_armature("Unknown", ["root", "pelvis"], {"pelvis": "root"})
    assert bm.apply_known_map(other) == (None, {})
    assert bm.missing_required(other) == humanoid.REQUIRED

    # Map Bones falls back to normalised scheme names: an Unreal-named rig with twist and IK
    # bones, set as the scene's armature.
    from factorio_avatar_baker.rig import detect

    unreal = {"hips": "pelvis", "spine": "spine_01", "head": "head"}
    for side, tag in (("left", "l"), ("right", "r")):
        for part, name in (
            ("UpperArm", "upperarm"),
            ("LowerArm", "lowerarm"),
            ("Hand", "hand"),
            ("UpperLeg", "thigh"),
            ("LowerLeg", "calf"),
            ("Foot", "foot"),
        ):
            unreal[side + part] = f"{name}_{tag}"
    helpers = ["root", "upperarm_twist_01_l", "ik_hand_l", "ik_foot_root"]
    parents = {}
    for bone, name in unreal.items():
        parent = humanoid.effective_parent(bone, unreal)
        parents[name] = unreal[parent] if parent else "root"
    ue = make_armature("Mannequin", helpers + list(unreal.values()), parents)
    setattr(bpy.context.scene, SCENE_ARMATURE, ue)
    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    assert bm.read_map(ue) == unreal, bm.read_map(ue)
    assert bm.missing_required(ue) == ()
    assert detect.apply_detected_map(ue) == ("unreal", unreal)

    package.unregister()
    assert not hasattr(bpy.types.Armature, bm.PROPERTY)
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
