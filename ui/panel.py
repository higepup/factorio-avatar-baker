# SPDX-License-Identifier: GPL-3.0-or-later
"""The sidebar tab "Factorio" (3D view, N panel). Only Blender imports this module.

One parent panel with a sub-panel per step: Avatar (working copy, textures, bones),
Outfits (Save/Load per tier), Animations (built-in poses, clip import, the clip per
animation) and Preview. Buttons call the rig and motion operators and the panel's own
(``ui/operators.py``); nothing is done here but drawing.
"""

import bpy

from ..contract.animations import TIERS
from ..motion.poses import ACTION_ANIMATIONS
from ..motion.props import SCENE_ACTIONS
from ..render import look
from ..rig.bone_map import SCENE_ARMATURE, missing_required
from ..rig.working_copy import copy_of
from .props import SCENE_PREVIEW

CATEGORY = "Factorio"
OPS = "factorio_avatar_baker"


def _saved_tiers(scene):
    try:
        return set(look.saved_tiers(scene))
    except (ValueError, KeyError):  # a store from another version: show nothing saved
        return set()


class _Panel:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = CATEGORY


class FACTORIO_AVATAR_BAKER_PT_main(_Panel, bpy.types.Panel):
    bl_idname = "FACTORIO_AVATAR_BAKER_PT_main"
    bl_label = "Factorio Avatar Baker"

    def draw(self, context):
        layout = self.layout
        if copy_of(bpy.data.scenes):
            layout.label(text="Working in the Factorio copy", icon="CHECKMARK")
        else:
            layout.label(text="Original file: make a copy first", icon="INFO")
        layout.operator(f"{OPS}.make_factorio_copy", icon="DUPLICATE")


class FACTORIO_AVATAR_BAKER_PT_avatar(_Panel, bpy.types.Panel):
    bl_idname = "FACTORIO_AVATAR_BAKER_PT_avatar"
    bl_parent_id = FACTORIO_AVATAR_BAKER_PT_main.bl_idname
    bl_label = "Avatar"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        layout.operator(f"{OPS}.find_textures", icon="TEXTURE")
        layout.prop(scene, SCENE_ARMATURE, text="Armature")
        layout.operator(f"{OPS}.map_bones", icon="ARMATURE_DATA")
        armature = getattr(scene, SCENE_ARMATURE)
        if armature is not None:
            missing = missing_required(armature)
            if missing:
                layout.label(text=f"Missing: {', '.join(missing)}", icon="ERROR")
            else:
                layout.label(text="All required bones mapped", icon="CHECKMARK")


class FACTORIO_AVATAR_BAKER_PT_outfits(_Panel, bpy.types.Panel):
    bl_idname = "FACTORIO_AVATAR_BAKER_PT_outfits"
    bl_parent_id = FACTORIO_AVATAR_BAKER_PT_main.bl_idname
    bl_label = "Outfits"

    def draw(self, context):
        layout = self.layout
        saved = _saved_tiers(context.scene)
        column = layout.column(align=True)
        for t in TIERS:
            row = column.row(align=True)
            row.label(text=t.label, icon="CHECKMARK" if t.id in saved else "BLANK1")
            row.operator(f"{OPS}.save_outfit", text="Save").tier = t.id
            load = row.row(align=True)
            load.enabled = t.id in saved or look.FALLBACK_TIER in saved
            load.operator(f"{OPS}.load_outfit", text="Load").tier = t.id


class FACTORIO_AVATAR_BAKER_PT_animations(_Panel, bpy.types.Panel):
    bl_idname = "FACTORIO_AVATAR_BAKER_PT_animations"
    bl_parent_id = FACTORIO_AVATAR_BAKER_PT_main.bl_idname
    bl_label = "Animations"

    def draw(self, context):
        layout = self.layout
        row = layout.row(align=True)
        row.operator(f"{OPS}.make_builtin_poses", icon="POSE_HLT")
        row.operator(f"{OPS}.import_clips", icon="IMPORT")
        actions = getattr(context.scene, SCENE_ACTIONS)
        column = layout.column(align=True)
        column.label(text="Clip per animation (empty = built-in):")
        for name in ACTION_ANIMATIONS:
            column.prop(actions, name)


class FACTORIO_AVATAR_BAKER_PT_preview(_Panel, bpy.types.Panel):
    bl_idname = "FACTORIO_AVATAR_BAKER_PT_preview"
    bl_parent_id = FACTORIO_AVATAR_BAKER_PT_main.bl_idname
    bl_label = "Preview"

    def draw(self, context):
        layout = self.layout
        settings = getattr(context.scene, SCENE_PREVIEW)
        column = layout.column(align=True)
        for name in ("tier", "animation", "facing", "frame"):
            column.prop(settings, name)
        layout.operator(f"{OPS}.preview_pose", icon="CAMERA_DATA")
        layout.label(text="Space plays the clip in a loop", icon="PLAY")


_CLASSES = (
    FACTORIO_AVATAR_BAKER_PT_main,
    FACTORIO_AVATAR_BAKER_PT_avatar,
    FACTORIO_AVATAR_BAKER_PT_outfits,
    FACTORIO_AVATAR_BAKER_PT_animations,
    FACTORIO_AVATAR_BAKER_PT_preview,
)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
