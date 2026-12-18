# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for the Factorio render scene (render/scene.py).

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/scene_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
Files go to $FAB_TEST_DIR, or a new temp folder.
"""

import importlib.util
import math
import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "factorio_avatar_baker"

# A Mixamo-named right arm, in armature space (centimetres, as the FBX importer leaves it
# under an object scaled 0.01). The avatar faces -Y; the right arm points to -X.
BONES = {
    "mixamorig:Hips": (None, (0, 0, 100), (0, 0, 110)),
    "mixamorig:Spine": ("mixamorig:Hips", (0, 0, 110), (0, 0, 125)),
    "mixamorig:Head": ("mixamorig:Spine", (0, 0, 145), (0, 0, 160)),
    "mixamorig:RightArm": ("mixamorig:Spine", (-15, 0, 140), (-40, 0, 140)),
    "mixamorig:RightForeArm": ("mixamorig:RightArm", (-40, 0, 140), (-65, 0, 140)),
    "mixamorig:RightHand": ("mixamorig:RightForeArm", (-65, 0, 140), (-75, 0, 140)),
    "mixamorig:RightHandThumb1": ("mixamorig:RightHand", (-67, -3, 139), (-70, -5, 139)),
}


def load_package():
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


def make_avatar():
    data = bpy.data.armatures.new("Avatar")
    arm = bpy.data.objects.new("Avatar", data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for name, (_parent, head, tail) in BONES.items():
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = head, tail
    for name, (parent, _head, _tail) in BONES.items():
        if parent:
            data.edit_bones[name].parent = data.edit_bones[parent]
    bpy.ops.object.mode_set(mode="OBJECT")
    arm.scale = (0.01, 0.01, 0.01)
    body = bpy.data.objects.new("Body", bpy.data.meshes.new("Body"))
    bpy.context.scene.collection.objects.link(body)
    body.modifiers.new("Armature", "ARMATURE").object = arm
    return arm, body


def close(a, b, tol=1e-4):
    return all(abs(x - y) <= tol for x, y in zip(a, b, strict=True))


def snapshot(scene_mod, scene):
    """Every object and data-block count, plus each own object's state, as plain data."""
    bpy.context.view_layer.update()
    counts = {
        name: len(getattr(bpy.data, name))
        for name in ("objects", "meshes", "materials", "cameras", "lights", "collections")
    }
    own = {}
    for role, obj in scene_mod.own_objects(scene).items():
        own[role] = (
            obj.name,
            obj.type,
            [c.name for c in obj.users_collection],
            obj.parent.name if obj.parent else None,
            obj.parent_bone,
            [round(v, 5) for row in obj.matrix_basis for v in row],
            len(obj.data.vertices) if obj.type == "MESH" else None,
            [m.name for m in obj.data.materials] if obj.type == "MESH" else None,
            obj.hide_render,
        )
    render = scene.render
    settings = (
        scene.camera.name,
        render.resolution_x,
        render.resolution_y,
        round(render.pixel_aspect_x, 6),
        render.pixel_aspect_y,
        render.use_border,
    )
    return counts, sorted(o.name for o in scene.objects), own, settings


def check_projection(scene_mod, contract_camera, scene, box):
    """The camera puts world points where contract.camera.project says, in ``box`` framing."""
    scene_mod.frame_camera(scene, box)
    bpy.context.view_layer.update()
    camera = scene.camera
    width, height = scene.render.resolution_x, scene.render.resolution_y
    assert (width, height) == (box.width, box.height)
    points = [(0, 0, 0), (0, 0, 1.6), (0.5, 0, 0), (-0.7, 0.3, 1.2), (1.2, -0.4, 0.25),
              (0, 1, 0), (0.3, 0, 2.0)]
    for point in points:
        u, v, depth = world_to_camera_view(scene, camera, Vector(point))
        assert depth > 0, point
        px = u * width + box.left
        py = (1.0 - v) * height + box.top
        expected = contract_camera.project(*point)
        assert close((px, py), expected, 1e-3), (point, (px, py), expected)


def main():
    package = load_package()
    package.register()
    from factorio_avatar_baker.contract import animations
    from factorio_avatar_baker.contract import camera as contract_camera
    from factorio_avatar_baker.render import look
    from factorio_avatar_baker.render import scene as scene_mod
    from factorio_avatar_baker.rig import bone_map

    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_scene_"))
    folder.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene

    # Without an armature: camera, sun and shadow catcher only.
    built = scene_mod.build(scene)
    assert set(built) == {"camera", "sun", "shadow_catcher"}, built
    for role, obj in built.items():
        assert obj[look.OWN_OBJECT_KEY] == role
    assert scene.camera == built["camera"]

    # With a mapped armature: props on the right hand.
    arm, body = make_avatar()
    table, _mapping = bone_map.apply_known_map(arm)
    assert table == "mixamo"
    setattr(scene, bone_map.SCENE_ARMATURE, arm)
    built = scene_mod.build(scene)
    assert set(built) == set(scene_mod.OBJECT_ROLES), built
    for role in animations.PROPS:
        prop = built[role]
        assert prop.parent == arm and prop.parent_type == "BONE"
        assert prop.parent_bone == "mixamorig:RightHand"
        assert prop.hide_render and not prop.visible_get(), role  # new props start hidden
    first = snapshot(scene_mod, scene)

    # Idempotent: building again leaves exactly the same objects and data.
    scene_mod.build(scene)
    assert snapshot(scene_mod, scene) == first

    # Disturbed state is put back: moved camera, deleted sun, a duplicated prop, the
    # catcher moved to another collection, the camera unset.
    built["camera"].location = (5, 5, 5)
    built["camera"].data.ortho_scale = 1.0
    scene.render.resolution_x = 77
    bpy.data.objects.remove(built["sun"])
    dup = built["gun"].copy()
    scene.collection.objects.link(dup)
    other = bpy.data.collections.new("Elsewhere")
    scene.collection.children.link(other)
    built["shadow_catcher"].users_collection[0].objects.unlink(built["shadow_catcher"])
    other.objects.link(built["shadow_catcher"])
    scene.camera = None
    scene_mod.build(scene)
    _counts, names, own, settings = snapshot(scene_mod, scene)
    assert names == first[1], (names, first[1])
    assert own == first[2], (own, first[2])
    assert settings == first[3]

    # Outfit looks never touch the scene's own objects.
    own_objects = scene_mod.own_objects(scene)
    assert set(look.outfit_objects(scene)) == {"Body"}
    look.save(scene, "none")
    assert look.capture(scene)["visible"] == ["Body"]
    scene_mod.show_prop(scene, animations.GUN)
    look.apply(scene, "none")
    assert own_objects["gun"].visible_get() and not own_objects["gun"].hide_render
    assert own_objects["shadow_catcher"].visible_get()

    # Props: one at a time; build keeps what is shown.
    assert not own_objects["pickaxe"].visible_get()
    scene_mod.show_prop(scene, animations.PICKAXE)
    assert own_objects["pickaxe"].visible_get() and not own_objects["gun"].visible_get()
    scene_mod.build(scene)
    assert own_objects["pickaxe"].visible_get() and not own_objects["gun"].visible_get()
    scene_mod.show_prop(scene, None)
    assert not own_objects["pickaxe"].visible_get() and own_objects["pickaxe"].hide_render

    # Camera: contract projection, both on the full frame and framed on single crop boxes.
    check_projection(scene_mod, contract_camera, scene, scene_mod.full_box())
    for anim in (animations.animation("none", "idle"), animations.animation("mech", "take_off")):
        for box in anim.boxes.values():
            check_projection(scene_mod, contract_camera, scene, box)
    scene_mod.set_border(scene, animations.animation("none", "idle").boxes["main"])
    assert scene.render.use_border and not scene.render.use_crop_to_border
    scene_mod.build(scene)
    assert not scene.render.use_border
    full = scene_mod.full_box()
    assert (scene.render.resolution_x, scene.render.resolution_y) == (full.width, full.height)
    camera = scene.camera
    assert camera.data.type == "ORTHO"
    forward = camera.matrix_world.to_3x3() @ Vector((0, 0, -1))
    elev = math.radians(contract_camera.CAMERA_ELEVATION_DEG)
    assert close(forward, (0, math.cos(elev), -math.sin(elev))), forward

    # Sun: light travels away from SUN_DIRECTION (from the west, 35° up).
    sun = own_objects["sun"]
    assert sun.data.type == "SUN"
    towards_sun = sun.matrix_world.to_3x3() @ Vector((0, 0, 1))
    assert close(towards_sun, contract_camera.SUN_DIRECTION), towards_sun

    # Shadow catcher: on the ground, catches shadows, casts none.
    catcher = own_objects["shadow_catcher"]
    assert catcher.is_shadow_catcher and not catcher.visible_shadow
    assert all(abs((catcher.matrix_world @ v.co).z) < 1e-6 for v in catcher.data.vertices)

    # Props sit at the grip point with world sizes, whatever the armature's scale.
    # (A prop hidden in the viewport is left out of the depsgraph, so show it first.)
    scene_mod.show_prop(scene, animations.GUN)
    bpy.context.view_layer.update()
    hand_name, grip = scene_mod.grip_matrix(arm)
    gun = own_objects["gun"]
    expected = arm.matrix_world @ grip.translation
    assert close(gun.matrix_world.translation, expected), (gun.matrix_world.translation, expected)
    assert close(gun.matrix_world.to_scale(), (1, 1, 1)), gun.matrix_world.to_scale()
    # Grip frame: +X along the hand (towards -X in the world), +Z towards the thumb (-Y).
    axes = gun.matrix_world.to_3x3().normalized()
    assert close(axes.col[0], (-1, 0, 0)), axes
    assert axes.col[2].y < -0.9, axes

    # ...and follow the hand when it is posed.
    hand = arm.pose.bones[hand_name]
    rest_offset = (arm.matrix_world @ hand.matrix).inverted() @ gun.matrix_world
    hand.rotation_mode = "XYZ"
    hand.rotation_euler = (0.4, 0.2, 1.0)
    arm.pose.bones["mixamorig:RightForeArm"].rotation_mode = "XYZ"
    arm.pose.bones["mixamorig:RightForeArm"].rotation_euler = (0, 0, 0.8)
    bpy.context.view_layer.update()
    posed_offset = (arm.matrix_world @ hand.matrix).inverted() @ gun.matrix_world
    assert all(close(a, b) for a, b in zip(rest_offset, posed_offset, strict=True))
    # Building while posed doesn't move the props relative to the hand.
    scene_mod.build(scene)
    bpy.context.view_layer.update()
    rebuilt = (arm.matrix_world @ hand.matrix).inverted() @ gun.matrix_world
    assert all(close(a, b) for a, b in zip(rest_offset, rebuilt, strict=True))

    # Scaled avatar: build again, props keep their world size.
    arm.scale = (0.02, 0.02, 0.02)
    scene_mod.build(scene)
    bpy.context.view_layer.update()
    assert close(gun.matrix_world.to_scale(), (1, 1, 1)), gun.matrix_world.to_scale()
    arm.scale = (0.01, 0.01, 0.01)

    # Saved and reopened (as a render worker does): build finds the same objects.
    for bone in arm.pose.bones:
        bone.matrix_basis = Matrix.Identity(4)
    scene_mod.build(scene)
    before = snapshot(scene_mod, scene)
    path = folder / "scene.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.open_mainfile(filepath=str(path))
    scene = bpy.context.scene
    scene_mod.build(scene)
    after = snapshot(scene_mod, scene)
    assert after == before, [(a, b) for a, b in zip(after, before, strict=True) if a != b]

    # Right hand unmapped: the props go, the rest stays.
    arm = bpy.data.objects["Avatar"]
    mapping = bone_map.read_map(arm)
    del mapping["rightHand"]
    bone_map.write_map(arm, mapping)
    built = scene_mod.build(scene)
    assert set(built) == {"camera", "sun", "shadow_catcher"}
    assert set(scene_mod.own_objects(scene)) == {"camera", "sun", "shadow_catcher"}
    assert "Factorio Gun" not in bpy.data.meshes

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
