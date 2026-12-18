# SPDX-License-Identifier: GPL-3.0-or-later
"""Registered properties of the rig area. Only Blender imports this module (it needs bpy).

- ``Armature.factorio_avatar_baker_bone_map``: one string per humanoid bone, holding the
  name of the armature bone it maps to ("" = unmapped). Read and write it by attribute
  (``rig/bone_map.py``); ``data["..."]`` doesn't see registered properties on 5.0+.
- ``Scene.factorio_avatar_baker_armature``: the armature object the tool works on.
"""

import bpy

from ..contract import humanoid
from .bone_map import PROPERTY

SCENE_ARMATURE = "factorio_avatar_baker_armature"


def _bone_map_class():
    annotations = {
        bone: bpy.props.StringProperty(
            name=bone, description=f"Armature bone mapped to the humanoid bone {bone}"
        )
        for bone in humanoid.BONES
    }
    return type(
        "FACTORIO_AVATAR_BAKER_PG_bone_map",
        (bpy.types.PropertyGroup,),
        {"__annotations__": annotations, "__doc__": "Humanoid bone → armature bone"},
    )


FACTORIO_AVATAR_BAKER_PG_bone_map = _bone_map_class()


def _is_armature(_scene, obj):
    return obj.type == "ARMATURE"


def register():
    bpy.utils.register_class(FACTORIO_AVATAR_BAKER_PG_bone_map)
    setattr(
        bpy.types.Armature,
        PROPERTY,
        bpy.props.PointerProperty(type=FACTORIO_AVATAR_BAKER_PG_bone_map),
    )
    setattr(
        bpy.types.Scene,
        SCENE_ARMATURE,
        bpy.props.PointerProperty(
            type=bpy.types.Object,
            name="Armature",
            description="The avatar's armature",
            poll=_is_armature,
        ),
    )


def unregister():
    delattr(bpy.types.Scene, SCENE_ARMATURE)
    delattr(bpy.types.Armature, PROPERTY)
    bpy.utils.unregister_class(FACTORIO_AVATAR_BAKER_PG_bone_map)
