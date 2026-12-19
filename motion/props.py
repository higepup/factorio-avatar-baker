# SPDX-License-Identifier: GPL-3.0-or-later
"""Registered properties of the motion area. Only Blender imports this module (it needs bpy).

- ``Scene.factorio_avatar_baker_actions``: per Factorio animation (``poses.ACTION_ANIMATIONS``)
  an ``Action`` pointer, the clip that plays it. Empty = the built-in pose. Read and write
  by attribute (``motion/actions.py``); ``scene["..."]`` doesn't see it on 5.0+.
  Its ``gun_hold`` (``"pistol"`` or ``"rifle"``) picks the built-in pose of the gun
  animations (``poses.GUN_ANIMATIONS``).
"""

import bpy

from .poses import ACTION_ANIMATIONS, DEFAULT_HOLD, PISTOL, RIFLE

SCENE_ACTIONS = "factorio_avatar_baker_actions"
GUN_HOLD = "gun_hold"

_HOLD_ITEMS = [
    (PISTOL, "Pistol", "One-handed: the right hand holds the gun, the left arm hangs", 0),
    (RIFLE, "Rifle", "Two-handed: gun forward at chest height, left hand on the barrel", 1),
]


def _label(name):
    return name.replace("_", " ").capitalize()


def _actions_class():
    annotations = {
        name: bpy.props.PointerProperty(
            type=bpy.types.Action,
            name=_label(name),
            description=f"Action that plays {name}; empty uses the built-in pose",
        )
        for name in ACTION_ANIMATIONS
    }
    annotations[GUN_HOLD] = bpy.props.EnumProperty(
        name="Gun Hold",
        description="How the built-in gun animations hold the gun. Changing it re-renders "
        "only the gun animations; a clip you picked plays as it is",
        items=_HOLD_ITEMS,
        default=DEFAULT_HOLD,
    )
    return type(
        "FACTORIO_AVATAR_BAKER_PG_actions",
        (bpy.types.PropertyGroup,),
        {"__annotations__": annotations, "__doc__": "Factorio animation → action"},
    )


FACTORIO_AVATAR_BAKER_PG_actions = _actions_class()


def register():
    bpy.utils.register_class(FACTORIO_AVATAR_BAKER_PG_actions)
    setattr(
        bpy.types.Scene,
        SCENE_ACTIONS,
        bpy.props.PointerProperty(type=FACTORIO_AVATAR_BAKER_PG_actions),
    )


def unregister():
    delattr(bpy.types.Scene, SCENE_ACTIONS)
    bpy.utils.unregister_class(FACTORIO_AVATAR_BAKER_PG_actions)
