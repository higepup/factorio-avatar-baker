# SPDX-License-Identifier: GPL-3.0-or-later
"""Operators of the panel that no other area has: outfit Save/Load per tier and Preview
Pose. The panel's other buttons are the rig and motion operators. Only Blender imports this
module (it needs bpy)."""

import bpy

from ..contract.animations import TIERS, animation, tier
from ..motion.actions import PoseError
from ..render import look
from ..render import scene as render_scene
from ..render.passes import PassError
from ..rig.bone_map import missing_required
from .preview import clamp_frame, direction_for, facing_heading, preview_range
from .props import SCENE_PREVIEW, animation_of

_TIER_ITEMS = [(t.id, t.label, f"The {t.label} tier") for t in TIERS]


class FACTORIO_AVATAR_BAKER_OT_save_outfit(bpy.types.Operator):
    """Save what is visible now and every shape key value as this tier's outfit"""

    bl_idname = "factorio_avatar_baker.save_outfit"
    bl_label = "Save Outfit"
    bl_options = {"REGISTER", "UNDO"}

    tier: bpy.props.EnumProperty(name="Tier", items=_TIER_ITEMS)

    def execute(self, context):
        try:
            look.save(context.scene, self.tier)
        except ValueError as error:  # stored outfits from another version
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Saved the {tier(self.tier).label} outfit")
        return {"FINISHED"}


class FACTORIO_AVATAR_BAKER_OT_load_outfit(bpy.types.Operator):
    """Put this tier's saved outfit back (a tier with nothing saved uses No armor's)"""

    bl_idname = "factorio_avatar_baker.load_outfit"
    bl_label = "Load Outfit"
    bl_options = {"REGISTER", "UNDO"}

    tier: bpy.props.EnumProperty(name="Tier", items=_TIER_ITEMS)

    def execute(self, context):
        try:
            used = look.apply(context.scene, self.tier)
        except ValueError as error:  # stored outfits from another version
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        label = tier(self.tier).label
        if used is None:
            fallback = tier(look.FALLBACK_TIER).label
            self.report({"WARNING"}, f"Nothing saved for {label} or {fallback}: press Save first")
            return {"CANCELLED"}
        if used != self.tier:
            self.report({"INFO"}, f"Nothing saved for {label}: loaded {tier(used).label}")
        else:
            self.report({"INFO"}, f"Loaded the {label} outfit")
        return {"FINISHED"}


def face(armature, heading, directions):
    """Turn the armature about the world Z axis (through the anchor) to face the sprite
    direction closest to ``heading``. Returns that direction."""
    from mathutils import Matrix

    from ..motion.actions import Rig
    from ..render.passes import heading_deg, turn_z

    direction = direction_for(heading, directions)
    base = armature.matrix_world.copy()
    forward = base.to_3x3() @ Rig(armature).frame.col[1]
    turn = turn_z(heading_deg(forward.x, forward.y), direction, directions)
    armature.matrix_world = Matrix.Rotation(turn, 4, "Z") @ base
    return direction


def set_timeline(scene, frame_range):
    """Play exactly ``frame_range`` (whole frames): scene start/end, the preview range off
    (a stale one would cut playback short), current frame kept inside."""
    start, end = frame_range
    scene.use_preview_range = False
    # Set in an order that never has start > end (Blender would push the other one).
    if start > scene.frame_end:
        scene.frame_end = end
        scene.frame_start = start
    else:
        scene.frame_start = start
        scene.frame_end = end
    current = clamp_frame(scene.frame_current, frame_range)
    if current != scene.frame_current:
        scene.frame_set(current)


class FACTORIO_AVATAR_BAKER_OT_preview_pose(bpy.types.Operator):
    """Show one frame of the chosen animation through the sprite camera, with the tier's
    outfit and prop. Sets the timeline to the clip, so Space plays it in a loop"""

    bl_idname = "factorio_avatar_baker.preview_pose"
    bl_label = "Preview Pose"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        from ..render.passes import posed

        scene = context.scene
        settings = getattr(scene, SCENE_PREVIEW)
        armature = render_scene.armature_of(scene)
        if armature is None:
            self.report({"ERROR"}, "No armature picked: map the bones first")
            return {"CANCELLED"}
        missing = missing_required(armature)
        if missing:
            self.report({"ERROR"}, f"Map the bones first; missing: {', '.join(missing)}")
            return {"CANCELLED"}
        tier_id = settings.tier
        name = animation_of(settings)
        anim = animation(tier_id, name)
        frame = min(settings.frame, anim.frames - 1)
        try:
            render_scene.build(scene, armature)
            with posed(scene, tier_id, name, 0, frame):
                pass  # posed puts the heading back; the preview facing is set below
            direction = face(armature, facing_heading(settings.facing), anim.directions)
        except (PoseError, PassError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        action = armature.animation_data.action
        frame_range = preview_range(tuple(action.frame_range), anim.loop)
        set_timeline(scene, frame_range)
        _look_through_camera(context)
        self.report(
            {"INFO"},
            f"{tier(tier_id).label} · {name} frame {frame + 1}/{anim.frames}, direction "
            f"{direction}/{anim.directions}; timeline {frame_range[0]}–{frame_range[1]} "
            f"({action.name})",
        )
        return {"FINISHED"}


def _look_through_camera(context):
    """Switch the 3D view the button was pressed in to the scene camera (none headless)."""
    space = getattr(context, "space_data", None)
    if space is not None and getattr(space, "type", None) == "VIEW_3D":
        space.region_3d.view_perspective = "CAMERA"


_CLASSES = (
    FACTORIO_AVATAR_BAKER_OT_save_outfit,
    FACTORIO_AVATAR_BAKER_OT_load_outfit,
    FACTORIO_AVATAR_BAKER_OT_preview_pose,
)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
