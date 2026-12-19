# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check: posing resets the channels an action doesn't key to the file's pose (#81).

The test rig of passes_check.py gets a tail pose of its own and a picked action for "idle"
that keys the tail; "running" plays its built-in action, which doesn't. Posing both in one
process, in either order, the running frame shows the file's tail pose and the idle frame
the action's. The same holds after the file is saved with the tail action still assigned
(as Preview Pose leaves it) and reopened, as a render worker loads it. And the file's own
pose of channels a built-in action keys is not moved by posing.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/pose_reset_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
"""

import importlib.util
import math
import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy
from mathutils import Quaternion

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PACKAGE = "factorio_avatar_baker"

TAIL = "Tail"
#: The file's own tail pose and the one the tail action keys.
FILE_TAIL = Quaternion((1.0, 0.0, 0.0), math.radians(35.0))
ACTION_TAIL = Quaternion((0.0, 0.0, 1.0), math.radians(-50.0))


def load(name, path, package=False):
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=[str(path.parent)] if package else None
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def close(a, b, tol=1e-5):
    # q and -q are the same rotation
    return all(abs(x - y) <= tol for x, y in zip(a, b, strict=True)) or \
        all(abs(x + y) <= tol for x, y in zip(a, b, strict=True))


def tail_action(armature):
    """An action that keys only the tail's rotation, slotted for the armature."""
    from factorio_avatar_baker.motion.actions import write_curves

    action = bpy.data.actions.new("Tail wag")
    action.use_fake_user = True
    slot = action.slots.new(id_type="OBJECT", name=armature.name)
    path = f'pose.bones["{TAIL}"].rotation_quaternion'
    write_curves(action, slot, {(path, i): (TAIL, [(1.0, v), (20.0, v)])
                                for i, v in enumerate(ACTION_TAIL)})
    return action


def main():
    package = load(PACKAGE, ROOT / "__init__.py", package=True)
    poses_check = load("fab_poses_check", HERE / "poses_check.py")
    passes_check = load("fab_passes_check", HERE / "passes_check.py")
    from factorio_avatar_baker.motion import poses
    from factorio_avatar_baker.motion.actions import FILE_POSE, keyed_channels
    from factorio_avatar_baker.motion.props import SCENE_ACTIONS
    from factorio_avatar_baker.render import passes
    from factorio_avatar_baker.render import scene as render_scene

    package.register()
    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_reset_"))
    folder.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    rig = poses_check.make_rig()
    passes_check.add_body(rig)
    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    rig.pose.bones[TAIL].rotation_mode = "QUATERNION"
    rig.pose.bones[TAIL].rotation_quaternion = FILE_TAIL
    render_scene.build(scene, rig)
    wag = tail_action(rig)
    idle = poses.SHARED.get("idle", "idle")
    setattr(getattr(scene, SCENE_ACTIONS), idle, wag)
    assert ((TAIL, "rotation_quaternion", 0) in keyed_channels(wag))
    blend = folder / "avatar.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))

    def tail(scene, animation):
        """The tail's rotation as rendered (evaluated) when posed for ``animation``."""
        with passes.posed(scene, "none", animation, 0, 0) as armature:
            evaluated = armature.evaluated_get(bpy.context.evaluated_depsgraph_get())
            return tuple(evaluated.pose.bones[TAIL].rotation_quaternion)

    hips = None
    for order in (("idle", "running"), ("running", "idle"), ("idle", "running", "idle")):
        bpy.ops.wm.open_mainfile(filepath=str(blend))
        scene = bpy.context.scene
        for animation in order:
            got = tail(scene, animation)
            want = ACTION_TAIL if animation == "idle" else FILE_TAIL
            assert close(got, want), f"{order}: {animation} tail {got}, want {tuple(want)}"
        rig = render_scene.armature_of(scene)
        # The remembered file pose isn't moved by the actions played.
        remembered = rig[FILE_POSE].to_dict()
        assert close(remembered[TAIL]["rotation_quaternion"], FILE_TAIL), order
        if hips is None:
            hips = remembered["mixamorig:Hips"]["rotation_quaternion"]
        assert close(remembered["mixamorig:Hips"]["rotation_quaternion"], hips), order
        print(f"order {' → '.join(order)}: ok")

    # A worker loads the file as Preview Pose saved it: the tail action still assigned.
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    tail(bpy.context.scene, "idle")
    bpy.ops.wm.save_mainfile()
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    scene = bpy.context.scene
    rig = render_scene.armature_of(scene)
    assert rig.animation_data.action.name == "Tail wag"
    got = tail(scene, "running")
    assert close(got, FILE_TAIL), f"reopened after idle: running tail {got}"
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)
    sys.stdout.flush()
    os._exit(0)
