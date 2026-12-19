# SPDX-License-Identifier: GPL-3.0-or-later
"""Registered properties of the panel. Only Blender imports this module (it needs bpy).

- ``Scene.factorio_avatar_baker_preview``: what Preview Pose shows (tier, animation,
  facing, frame). Read by attribute; ``scene["..."]`` doesn't see it on 5.0+.
- ``Scene.factorio_avatar_baker_output``: the mod (character name, mod name, skin id,
  title), its output folder, the material look and outline, the render engine, the number
  of render workers, the quality preset and the resolution. The look and outline are views
  of the scene's own custom properties (``render/toon.py``), which the render workers read:
  setting them applies the look to the materials at once.
"""

import bpy

from ..contract.animations import TIERS
from ..render import toon
from ..render.passes import DEFAULT_ENGINE, engine_choices
from .preview import DEFAULT_FACING, FACINGS, all_preview_animations, preview_animations

SCENE_PREVIEW = "factorio_avatar_baker_preview"
SCENE_OUTPUT = "factorio_avatar_baker_output"

#: Output folder default: next to the working copy.
DEFAULT_OUTPUT_DIR = "//factorio_mods"

#: Quality presets (``render.passes.QUALITIES``); Fast is the default (decision 0038).
QUALITY_ITEMS = [
    ("FAST", "Fast", "Few samples: the look the prototype found as good as more, quickest "
     "render (default)"),
    ("BEST", "Best", "4× the samples: less noise in colour and shadow; the render takes "
     "longer"),
]
#: Resolutions (``contract.camera.RESOLUTIONS``) as enum ids; 1× is the default.
RESOLUTION_ITEMS = [
    ("1", "1×", "Vanilla high-resolution sprite size (64 px per tile, default)"),
    ("2", "2×", "Twice the pixels each way (128 px per tile): about 3× the render time; "
     "changes the mod's Lua, so its version goes up"),
]


#: Material looks (``render.toon.LOOKS``), numbered for the enum's get/set.
LOOK_ITEMS = [
    (toon.ORIGINAL, toon.LOOKS[toon.ORIGINAL], "The avatar's own materials, as they render "
     "in Blender (default)", 0),
    (toon.CLEAN_TOON, toon.LOOKS[toon.CLEAN_TOON], "Base colour with three flat light bands, "
     "for models whose shaders don't render well; optional thin outline", 1),
]
_LOOK_IDS = [item[0] for item in LOOK_ITEMS]


def _get_look(settings):
    return _LOOK_IDS.index(toon.setting(settings.id_data)["look"])


def _set_look(settings, value):
    toon.set_look(settings.id_data, _LOOK_IDS[value])


def _get_outline(settings):
    return bool(settings.id_data.get(toon.OUTLINE_KEY, False))


def _set_outline(settings, value):
    scene = settings.id_data
    toon.set_look(scene, toon.setting(scene)["look"], outline=value)


def resolution_of(settings) -> int:
    """The picked resolution as an int (1 or 2)."""
    return int(settings.resolution)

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


class FACTORIO_AVATAR_BAKER_PG_output(bpy.types.PropertyGroup):
    """The mod a render writes, and how it renders"""

    character_name: bpy.props.StringProperty(
        name="Character",
        description="In-game name of the character; the mod name, skin id and title are made "
        "from it when left empty",
    )
    mod_name: bpy.props.StringProperty(
        name="Mod Name",
        description="Factorio mod name (4-49 letters, digits, - or _). Empty: <character>"
        "-character",
    )
    skin_id: bpy.props.StringProperty(
        name="Skin ID",
        description="skins-factored skin id (lower-case letters, digits, - or _). Empty: made "
        "from the character name",
    )
    title: bpy.props.StringProperty(
        name="Title",
        description="Title in Factorio's mod list. Empty: <character> character skin",
    )
    output_dir: bpy.props.StringProperty(
        name="Output Folder",
        description="Folder the mod folder is written into (the mod folder is named after the "
        "mod)",
        subtype="DIR_PATH",
        default=DEFAULT_OUTPUT_DIR,
    )
    look: bpy.props.EnumProperty(
        name="Look",
        description="Material look of the sprites. Switching it changes the materials at "
        "once and renders every frame again",
        items=LOOK_ITEMS,
        get=_get_look,
        set=_set_look,
    )
    outline: bpy.props.BoolProperty(
        name="Outline",
        description="A thin dark outline around the clean toon look",
        get=_get_outline,
        set=_set_outline,
    )
    engine: bpy.props.EnumProperty(
        name="Engine",
        description="Render engine of the sprites. Switching it renders every frame again",
        items=engine_choices(),
        default=DEFAULT_ENGINE,
    )
    workers: bpy.props.IntProperty(
        name="Workers",
        description="Background Blenders that render at the same time. Each loads the whole "
        "file: lower it if memory runs out",
        default=2,
        min=1,
        soft_max=8,
        max=32,
    )
    quality: bpy.props.EnumProperty(
        name="Quality",
        description="Render samples. Changing it re-renders every frame at the next Render",
        items=QUALITY_ITEMS,
        default="FAST",
    )
    resolution: bpy.props.EnumProperty(
        name="Resolution",
        description="Sprite resolution. 2× renders into its own frame folder, takes about 3× "
        "as long and changes the mod's Lua, so the mod version goes up",
        items=RESOLUTION_ITEMS,
        default="1",
    )


_CLASSES = (FACTORIO_AVATAR_BAKER_PG_preview, FACTORIO_AVATAR_BAKER_PG_output)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    setattr(
        bpy.types.Scene,
        SCENE_PREVIEW,
        bpy.props.PointerProperty(type=FACTORIO_AVATAR_BAKER_PG_preview),
    )
    setattr(
        bpy.types.Scene,
        SCENE_OUTPUT,
        bpy.props.PointerProperty(type=FACTORIO_AVATAR_BAKER_PG_output),
    )


def unregister():
    delattr(bpy.types.Scene, SCENE_OUTPUT)
    delattr(bpy.types.Scene, SCENE_PREVIEW)
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
