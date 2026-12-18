# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender operators of the motion area. Only Blender imports this module (it needs bpy)."""

import bpy

from ..rig.bone_map import SCENE_ARMATURE
from .actions import PoseError, make_builtin_actions


class FACTORIO_AVATAR_BAKER_OT_make_builtin_poses(bpy.types.Operator):
    """Make the built-in action of every Factorio animation for the avatar's armature.
    Replaces earlier built-in actions; your own clips are not touched"""

    bl_idname = "factorio_avatar_baker.make_builtin_poses"
    bl_label = "Make Built-in Poses"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        armature = getattr(context.scene, SCENE_ARMATURE)
        if armature is None:
            self.report({"ERROR"}, "No armature picked: map the bones first")
            return {"CANCELLED"}
        try:
            actions = make_builtin_actions(armature)
        except PoseError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{armature.name}: {len(actions)} built-in actions")
        return {"FINISHED"}


_CLASSES = (FACTORIO_AVATAR_BAKER_OT_make_builtin_poses,)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
