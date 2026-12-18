# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender operators of the rig area. Only Blender imports this module (it needs bpy)."""

import bpy

from .bone_map import SCENE_ARMATURE, missing_required, pick_armature
from .detect import TOPOLOGY, VRM_ADDON, apply_detected_map, digitigrade_legs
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


class FACTORIO_AVATAR_BAKER_OT_map_bones(bpy.types.Operator):
    """Pick the avatar's armature (unless one is set) and map its bones to the humanoid set:
    from the VRM add-on's humanoid data when present, else by bone names (exact, then
    normalised naming schemes), else by skeleton shape. Replaces the stored mapping"""

    bl_idname = "factorio_avatar_baker.map_bones"
    bl_label = "Map Bones"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        armature = getattr(scene, SCENE_ARMATURE)
        if armature is None or armature.name not in scene.objects:
            armature = pick_armature(scene.objects)
            if armature is None:
                self.report({"ERROR"}, "No armature in this scene")
                return {"CANCELLED"}
            setattr(scene, SCENE_ARMATURE, armature)
        table, mapping = apply_detected_map(armature)
        missing = missing_required(armature)
        if table == VRM_ADDON:
            source = "VRM add-on map"
        elif table == TOPOLOGY:
            source = "skeleton shape"
        else:
            source = f"{table} names" if table else "no known names"
        warnings = []
        if missing:
            warnings.append(f"missing required: {', '.join(missing)}")
        digitigrade = digitigrade_legs(armature, mapping)
        if digitigrade:
            warnings.append(
                f"digitigrade legs ({', '.join(digitigrade)}): mapping still works, "
                "results may need tweaks"
            )
        if warnings:
            self.report(
                {"WARNING"},
                f"{armature.name}: {len(mapping)} bones mapped ({source}); " + "; ".join(warnings),
            )
        else:
            self.report({"INFO"}, f"{armature.name}: {len(mapping)} bones mapped ({source})")
        return {"FINISHED"}


_CLASSES = (FACTORIO_AVATAR_BAKER_OT_make_factorio_copy, FACTORIO_AVATAR_BAKER_OT_map_bones)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
