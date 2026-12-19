# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check: a pose edit made after Preview Pose wins over the remembered pose (#90).

Preview Pose leaves its action assigned (Space plays it). If that action keys the tail and
the owner then turns the tail by hand, the next posed animation that doesn't key the tail
must show the edit, not the tail pose remembered from before the preview (``fab_file_pose``).
Built on pose_reset_check.py's rig: "idle" plays a picked action that keys the tail,
"running" its built-in action, which doesn't.

Checked: playing the preview to another frame isn't an edit; the edit wins in the same
session (and the idle frame still shows the action's tail); the edit survives Ctrl+S and
reopening, as a render worker loads the file; the source token of "running" follows the
edit, and "idle"'s doesn't move; a second scene holding the armature at another frame
doesn't turn the preview's value into an edit.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/preview_edit_check.py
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

#: The owner's edit of the tail, made while the preview's tail action is assigned.
EDIT_TAIL = Quaternion((0.0, 1.0, 0.0), math.radians(70.0))
#: A second edit, made just before saving, with nothing posed after it.
SAVED_TAIL = Quaternion((1.0, 1.0, 0.0), math.radians(-40.0))


def load(name, path, package=False):
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=[str(path.parent)] if package else None
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    package = load(PACKAGE, ROOT / "__init__.py", package=True)
    poses_check = load("fab_poses_check", HERE / "poses_check.py")
    passes_check = load("fab_passes_check", HERE / "passes_check.py")
    reset = load("fab_pose_reset_check", HERE / "pose_reset_check.py")
    from factorio_avatar_baker.motion import poses
    from factorio_avatar_baker.motion.actions import FILE_POSE
    from factorio_avatar_baker.motion.props import SCENE_ACTIONS
    from factorio_avatar_baker.render import fingerprint, passes, workers
    from factorio_avatar_baker.render import scene as render_scene
    from factorio_avatar_baker.ui.props import SCENE_PREVIEW

    tail_bone, close = reset.TAIL, reset.close
    package.register()
    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_preview_"))
    folder.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    rig = poses_check.make_rig()
    passes_check.add_body(rig)
    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    rig.pose.bones[tail_bone].rotation_mode = "QUATERNION"
    rig.pose.bones[tail_bone].rotation_quaternion = reset.FILE_TAIL
    render_scene.build(scene, rig)
    idle = poses.SHARED.get("idle", "idle")
    setattr(getattr(scene, SCENE_ACTIONS), idle, reset.tail_action(rig))
    blend = folder / "avatar.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))

    def tail(animation):
        """The tail's rotation as rendered (evaluated) when posed for ``animation``."""
        with passes.posed(bpy.context.scene, "none", animation, 0, 0) as armature:
            evaluated = armature.evaluated_get(bpy.context.evaluated_depsgraph_get())
            return tuple(evaluated.pose.bones[tail_bone].rotation_quaternion)

    def preview_idle():
        settings = getattr(bpy.context.scene, SCENE_PREVIEW)
        settings.tier = "none"
        settings.animation = "idle"
        assert bpy.ops.factorio_avatar_baker.preview_pose() == {"FINISHED"}
        armature = render_scene.armature_of(bpy.context.scene)
        assert armature.animation_data.action.name == "Tail wag"
        got = tuple(armature.pose.bones[tail_bone].rotation_quaternion)
        assert close(got, reset.ACTION_TAIL), f"preview shows tail {got}"
        return armature

    def tokens():
        units = workers.select_units(["none"], directions=[0])
        source = fingerprint.unit_sources(bpy.context.scene)
        token = {}
        for unit in units:
            token.setdefault(unit.animation, source(unit))
        return token

    # Playing the preview (another frame) is not an edit.
    preview_idle()
    bpy.context.scene.frame_set(bpy.context.scene.frame_start + 3)
    got = tail("running")
    assert close(got, reset.FILE_TAIL), f"after playing the preview: running tail {got}"
    print("playing the preview keeps the file's tail: ok")
    before = tokens()  # running's built-in action is made now


    # The owner edits the tail while the preview's action is assigned.
    rig = preview_idle()
    rig.pose.bones[tail_bone].rotation_quaternion = EDIT_TAIL
    after = tokens()
    assert after["running"] != before["running"], "the tail edit didn't change running's token"
    assert after[idle] == before[idle], "the tail edit changed idle's token (its action keys it)"
    got = tail("running")
    assert close(got, EDIT_TAIL), f"after the edit: running tail {got}, want {tuple(EDIT_TAIL)}"
    got = tail("idle")
    assert close(got, reset.ACTION_TAIL), f"after the edit: idle tail {got}"
    got = tail("running")
    assert close(got, EDIT_TAIL), f"running after idle: tail {got}"
    remembered = render_scene.armature_of(bpy.context.scene)[FILE_POSE].to_dict()
    assert close(remembered[tail_bone]["rotation_quaternion"], EDIT_TAIL), remembered[tail_bone]
    print("the edit wins over the remembered pose: ok")

    # Edit, save and reopen without posing again: the edit is in the file, as a worker sees it.
    rig = preview_idle()
    rig.pose.bones[tail_bone].rotation_quaternion = SAVED_TAIL
    saved = tokens()
    bpy.ops.wm.save_mainfile()
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    assert tokens() == saved, "save and reopen changed the tokens"
    rig = render_scene.armature_of(bpy.context.scene)
    assert rig.animation_data.action.name == "Tail wag"
    got = tail("running")
    assert close(got, SAVED_TAIL), f"reopened: running tail {got}, want {tuple(SAVED_TAIL)}"
    print("the edit survives save and reopen: ok")
    # Last (it changes the preview's action): the armature is also in another scene, at
    # another frame, while the preview's tail moves. The tail matches the action at this
    # scene's frame, so it is still no edit.
    rig = preview_idle()
    curve = next(c for c in rig.animation_data.action.layers[0].strips[0].channelbags[0]
                 .fcurves if c.array_index == 0)
    key = curve.keyframe_points[-1]
    key.co[1] += 0.5
    curve.update()
    bpy.context.scene.frame_set(bpy.context.scene.frame_start + 3)
    moving = tokens()
    other = bpy.data.scenes.new("A second scene")
    other.collection.objects.link(rig)
    other.frame_current = bpy.context.scene.frame_start + 11
    assert len(rig.users_scene) == 2
    assert tokens() == moving, "a second scene's frame made the preview's tail an edit"
    got = tail("running")
    assert close(got, SAVED_TAIL), f"with a second scene: running tail {got}"
    bpy.data.scenes.remove(other)
    print("a second scene at another frame keeps the file's tail: ok")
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
