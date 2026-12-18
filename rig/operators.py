# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender operators of the rig area. Only Blender imports this module (it needs bpy)."""

import os
from pathlib import Path

import bpy

from .bone_map import SCENE_ARMATURE, missing_required, pick_armature
from .detect import TOPOLOGY, VRM_ADDON, apply_detected_map, digitigrade_legs
from .textures import find_textures, missing_base_colour
from .working_copy import WorkingCopyError, copy_of, make_working_copy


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
        missing = missing_base_colour(context.scene)
        if missing:
            self.report(
                {"WARNING"},
                f"Base-colour texture missing on {len(missing)} material(s): "
                f"{', '.join(missing)}. Use Find Textures with the avatar's texture folder",
            )
        return {"FINISHED"}


class FACTORIO_AVATAR_BAKER_OT_find_textures(bpy.types.Operator):
    """Link missing base-colour textures from a folder, by file or material name.
    Materials without exactly one matching file are listed, never guessed"""

    bl_idname = "factorio_avatar_baker.find_textures"
    bl_label = "Find Textures"
    bl_options = {"REGISTER", "UNDO"}

    directory: bpy.props.StringProperty(
        name="Texture Folder",
        description="Folder with the avatar's textures; subfolders are searched too",
        subtype="DIR_PATH",
    )
    filter_folder: bpy.props.BoolProperty(default=True, options={"HIDDEN", "SKIP_SAVE"})
    filter_image: bpy.props.BoolProperty(default=True, options={"HIDDEN", "SKIP_SAVE"})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        if not copy_of(bpy.data.scenes):
            self.report({"ERROR"}, "Make a Factorio copy first; the original is not changed")
            return {"CANCELLED"}
        folder = bpy.path.abspath(self.directory) if self.directory else ""
        if not folder or not os.path.isdir(folder):
            self.report({"ERROR"}, f"Not a folder: {self.directory or '(none)'}")
            return {"CANCELLED"}
        report = find_textures(context.scene, Path(folder))
        level = "WARNING" if report.unmatched else "INFO"
        self.report({level}, report.summary())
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


_CLASSES = (
    FACTORIO_AVATAR_BAKER_OT_make_factorio_copy,
    FACTORIO_AVATAR_BAKER_OT_map_bones,
    FACTORIO_AVATAR_BAKER_OT_find_textures,
)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
