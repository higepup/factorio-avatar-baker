# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender operators of the motion area. Only Blender imports this module (it needs bpy)."""

import os

import bpy

from ..rig.bone_map import SCENE_ARMATURE
from . import bundled
from .actions import PoseError, gun_hold, make_builtin_actions
from .retarget import import_clips


class FACTORIO_AVATAR_BAKER_OT_make_builtin_poses(bpy.types.Operator):
    """Make the built-in action of every Factorio animation for the avatar's armature, gun
    animations with the chosen gun hold. Replaces earlier built-in actions; your own clips
    are not touched"""

    bl_idname = "factorio_avatar_baker.make_builtin_poses"
    bl_label = "Make Built-in Poses"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        armature = getattr(context.scene, SCENE_ARMATURE)
        if armature is None:
            self.report({"ERROR"}, "No armature picked: map the bones first")
            return {"CANCELLED"}
        try:
            actions = make_builtin_actions(armature, gun_hold(context.scene))
        except PoseError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{armature.name}: {len(actions)} built-in actions")
        return {"FINISHED"}


class FACTORIO_AVATAR_BAKER_OT_import_clips(bpy.types.Operator):
    """Import every FBX clip in a folder (Mixamo, Quaternius or any humanoid rig) onto the
    avatar's armature: one action "mx_<file>" per clip, played in place. Importing a file
    again updates its action"""

    bl_idname = "factorio_avatar_baker.import_clips"
    bl_label = "Import Clips"
    bl_options = {"REGISTER", "UNDO"}

    directory: bpy.props.StringProperty(
        name="Folder", description="Folder with the FBX clips", subtype="DIR_PATH"
    )
    filter_folder: bpy.props.BoolProperty(default=True, options={"HIDDEN"})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        armature = getattr(context.scene, SCENE_ARMATURE)
        if armature is None:
            self.report({"ERROR"}, "No armature picked: map the bones first")
            return {"CANCELLED"}
        folder = bpy.path.abspath(self.directory)
        if not folder or not os.path.isdir(folder):
            self.report({"ERROR"}, f"Not a folder: {self.directory!r}")
            return {"CANCELLED"}
        try:
            actions, errors, seconds = import_clips(armature, folder)
        except PoseError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        for name, message in errors.items():
            self.report({"WARNING"}, f"{name}: {message}")
        if not actions:
            self.report({"ERROR"}, f"No clips imported from {folder}")
            return {"CANCELLED"}
        slowest = max(seconds.values())
        self.report(
            {"INFO"},
            f"{armature.name}: {len(actions)} clips imported (slowest {slowest:.1f} s)",
        )
        return {"FINISHED"}


class FACTORIO_AVATAR_BAKER_OT_use_bundled_clips(bpy.types.Operator):
    """Retarget the bundled CC0 clips (Quaternius Universal Animation Library) onto the
    avatar's armature and pick them for idle, running, the gun and the mech animations.
    A clip you picked yourself stays; mining keeps its built-in swing"""

    bl_idname = "factorio_avatar_baker.use_bundled_clips"
    bl_label = "Use Bundled Clips"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        if not bundled.available():
            cls.poll_message_set("This build has no bundled clips")
            return False
        if getattr(context.scene, SCENE_ARMATURE) is None:
            cls.poll_message_set("No armature picked: map the bones first")
            return False
        return True

    def execute(self, context):
        armature = getattr(context.scene, SCENE_ARMATURE)
        if armature is None:
            self.report({"ERROR"}, "No armature picked: map the bones first")
            return {"CANCELLED"}
        try:
            actions, kept = bundled.use_bundled_clips(context.scene, armature)
        except (PoseError, bundled.BundleError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        for name in kept:
            self.report({"INFO"}, f"{name}: your own clip stays picked")
        self.report({"INFO"}, f"{armature.name}: {len(actions) - len(kept)} bundled clips "
                    "picked")
        return {"FINISHED"}


_CLASSES = (
    FACTORIO_AVATAR_BAKER_OT_make_builtin_poses,
    FACTORIO_AVATAR_BAKER_OT_import_clips,
    FACTORIO_AVATAR_BAKER_OT_use_bundled_clips,
)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
