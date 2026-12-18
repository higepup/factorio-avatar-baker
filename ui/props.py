# SPDX-License-Identifier: GPL-3.0-or-later
"""Registered properties of the panel. Only Blender imports this module (it needs bpy).

- ``Scene.factorio_avatar_baker_preview``: what Preview Pose shows (tier, animation,
  facing, frame). Read by attribute; ``scene["..."]`` doesn't see it on 5.0+.
"""

import bpy

from ..contract.animations import TIERS
from .preview import DEFAULT_FACING, FACINGS, all_preview_animations, preview_animations

SCENE_PREVIEW = "factorio_avatar_baker_preview"

#: name → stable enum number (index over all tiers), so a pick survives a tier switch.
_NUMBERS = {name: i for i, name in enumerate(all_preview_animations())}
#: Dynamic enum items must stay referenced from Python, or Blender shows garbage labels.
_ITEMS = {
    t.id: [
        (name, name.replace("_", " ").capitalize(), f"Preview {name}", _NUMBERS[name])
        for name in preview_animations(t.id)
    ]
    for t in TIERS
}


def _animation_items(settings, _context):
    return _ITEMS.get(settings.tier, _ITEMS[TIERS[0].id])


def animation_of(settings) -> str:
    """The picked animation, or the tier's first one if the pick isn't in this tier."""
    names = preview_animations(settings.tier)
    picked = settings.animation
    return picked if picked in names else names[0]


class FACTORIO_AVATAR_BAKER_PG_preview(bpy.types.PropertyGroup):
    """What Preview Pose shows"""

    tier: bpy.props.EnumProperty(
        name="Tier",
        description="Armor tier: its outfit and animations",
        items=[(t.id, t.label, f"Preview the {t.label} tier") for t in TIERS],
    )
    animation: bpy.props.EnumProperty(
        name="Animation", description="Factorio animation to preview", items=_animation_items
    )
    facing: bpy.props.EnumProperty(
        name="Facing",
        description="Direction the avatar faces; the sprite camera looks from the south",
        items=[(ident, label, f"Face {label.lower()}") for ident, label, _h in FACINGS],
        default=DEFAULT_FACING,
    )
    frame: bpy.props.IntProperty(
        name="Frame",
        description="Sprite frame to show (0-based); past the animation's last frame shows "
        "its last frame",
        min=0,
        soft_max=26,
    )


def register():
    bpy.utils.register_class(FACTORIO_AVATAR_BAKER_PG_preview)
    setattr(
        bpy.types.Scene,
        SCENE_PREVIEW,
        bpy.props.PointerProperty(type=FACTORIO_AVATAR_BAKER_PG_preview),
    )


def unregister():
    delattr(bpy.types.Scene, SCENE_PREVIEW)
    bpy.utils.unregister_class(FACTORIO_AVATAR_BAKER_PG_preview)
