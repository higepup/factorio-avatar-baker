# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender operators of the rig area. Only Blender imports this module (it needs bpy)."""

import bpy

from .working_copy import WorkingCopyError, make_working_copy


class FACTORIO_AVATAR_BAKER_OT_make_factorio_copy(bpy.types.Operator):
    """Save a separate .blend next to this file and switch to it. The original is not changed"""

    bl_idname = "factorio_avatar_baker.make_factorio_copy"
    bl_label = "Make Factorio Copy"
    bl_options = {"REGISTER"}

    def execute(self, context):
        try:
            path, created = make_working_copy()
        except WorkingCopyError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        if created:
            self.report({"INFO"}, f"Now working in {path.name}; the original is unchanged")
        else:
            self.report({"INFO"}, f"{path.name} is already a Factorio copy")
        return {"FINISHED"}


_CLASSES = (FACTORIO_AVATAR_BAKER_OT_make_factorio_copy,)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
