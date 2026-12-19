# SPDX-License-Identifier: GPL-3.0-or-later
"""The sidebar tab "Factorio" (3D view, N panel). Only Blender imports this module.

One parent panel with a sub-panel per step: Avatar (import hints, textures, armature,
Map Bones, digitigrade warning), Bones (the required bones, green found / red missing, a
dropdown each; Optional Bones below, closed), Outfits (Save/Load per tier), Animations
(built-in poses, bundled clips, clip import, the clip per animation), Preview, and Render
(mod names, output folder, look, engine and quality, render buttons, progress, Export Zip).
Buttons call the rig and motion operators and the panel's own (``ui/operators.py``);
nothing is done here but drawing.
"""

from pathlib import Path

import bpy

from ..contract.animations import TIERS
from ..motion import bundle, bundled
from ..motion.poses import ACTION_ANIMATIONS
from ..motion.props import GUN_HOLD, SCENE_ACTIONS
from ..output.mod import ModError
from ..render import look, toon
from ..render.scene import armature_of
from ..rig import detect
from ..rig.bone_map import SCENE_ARMATURE, missing_required, read_map, valid_map
from ..rig.working_copy import copy_of
from . import mapping
from . import render as render_ui
from .overlay import WM_OVERLAY
from .props import SCENE_OUTPUT, SCENE_PREVIEW, resolution_of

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


def _operator_exists(idname):
    category, name = idname.split(".")
    try:
        getattr(getattr(bpy.ops, category), name).get_rna_type()
    except (AttributeError, KeyError):
        return False
    return True


#: (armature data name, bone count, valid map) → digitigrade sides; the last one only, so a
#: redraw doesn't walk the skeleton again.
_digitigrade_cache = {}


def digitigrade_sides(armature):
    """``detect.digitigrade_legs`` for the stored map (valid entries), cached per map."""
    stored = valid_map(armature)
    key = (armature.data.name, len(armature.data.bones), tuple(stored.items()))
    if key not in _digitigrade_cache:
        _digitigrade_cache.clear()
        _digitigrade_cache[key] = detect.digitigrade_legs(armature, stored)
    return _digitigrade_cache[key]


class FACTORIO_AVATAR_BAKER_PT_avatar(_Panel, bpy.types.Panel):
    bl_idname = "FACTORIO_AVATAR_BAKER_PT_avatar"
    bl_parent_id = FACTORIO_AVATAR_BAKER_PT_main.bl_idname
    bl_label = "Avatar"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        if not any(obj.type == "ARMATURE" for obj in scene.objects):
            # Nothing imported yet: say which add-on opens VRM / PMX files.
            for importer in mapping.importer_hints(_operator_exists):
                row = layout.row(align=True)
                row.label(text=f"{importer.files} files: install {importer.addon}", icon="INFO")
                row.operator("wm.url_open", text="", icon="URL").url = importer.url
        layout.operator(f"{OPS}.find_textures", icon="TEXTURE")
        layout.prop(scene, SCENE_ARMATURE, text="Armature")
        layout.operator(f"{OPS}.map_bones", icon="ARMATURE_DATA")
        armature = armature_of(scene)
        if armature is None:
            return
        missing = missing_required(armature)
        if missing:
            box = layout.box()
            box.alert = True
            box.label(text=f"{len(missing)} required bone(s) missing: fix them below",
                      icon="ERROR")
            box.label(text="Render stays off until they are mapped")
        else:
            layout.label(text="All required bones mapped", icon="CHECKMARK")
        sides = digitigrade_sides(armature)
        if sides:
            box = layout.box()
            box.label(text=f"Digitigrade legs ({', '.join(sides)})", icon="ERROR")
            box.label(text="Mapping still works; results may need tweaks")


#: Row icons: bone colour sets 03 (green) and 01 (red).
ICONS = {mapping.FOUND: "COLORSET_03_VEC", mapping.MISSING: "COLORSET_01_VEC",
         mapping.UNMAPPED: "BLANK1"}


def draw_rows(layout, rows):
    column = layout.column(align=True)
    for row_data in rows:
        row = column.row(align=True)
        row.alert = row_data.state == mapping.MISSING
        split = row.split(factor=0.45, align=True)
        split.label(text=row_data.label, icon=ICONS[row_data.state])
        if row_data.stale:
            text = f"{row_data.stored} (not in armature)"
        else:
            text = row_data.stored or "(none)"
        op = split.operator(f"{OPS}.set_bone", text=text, icon="BONE_DATA")
        op.humanoid_bone = row_data.bone


class FACTORIO_AVATAR_BAKER_PT_bones(_Panel, bpy.types.Panel):
    bl_idname = "FACTORIO_AVATAR_BAKER_PT_bones"
    bl_parent_id = FACTORIO_AVATAR_BAKER_PT_main.bl_idname
    bl_label = "Bones"

    def draw(self, context):
        layout = self.layout
        armature = armature_of(context.scene)
        if armature is None:
            layout.label(text="Press Map Bones first", icon="INFO")
            return
        names = armature.data.bones.keys()
        draw_rows(layout, mapping.required_rows(read_map(armature), names))


class FACTORIO_AVATAR_BAKER_PT_optional_bones(_Panel, bpy.types.Panel):
    bl_idname = "FACTORIO_AVATAR_BAKER_PT_optional_bones"
    bl_parent_id = FACTORIO_AVATAR_BAKER_PT_bones.bl_idname
    bl_label = "Optional Bones"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        armature = armature_of(context.scene)
        if armature is None:
            return
        layout.label(text="Not needed; they improve the result")
        names = armature.data.bones.keys()
        draw_rows(layout, mapping.optional_rows(read_map(armature), names))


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
        if bundled.available():
            row = layout.row(align=True)
            row.operator(f"{OPS}.use_bundled_clips", icon="ACTION")
            row.operator("wm.url_open", text="", icon="URL").url = bundle.CREDIT_URL
            layout.label(text=bundle.CREDIT)
        else:
            layout.label(text="This build has no bundled clips", icon="INFO")
        actions = getattr(context.scene, SCENE_ACTIONS)
        row = layout.row()
        row.label(text="Built-in gun hold:")
        row.prop(actions, GUN_HOLD, expand=True)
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
        row = layout.row(align=True)
        row.prop(context.window_manager, WM_OVERLAY, text="Crop Boxes", toggle=True,
                 icon="SELECT_SET")
        row.operator(f"{OPS}.check_fit", icon="FULLSCREEN_EXIT")
        column = layout.column(align=True)
        for line in FIT_HINT:
            column.label(text=line)
        draw_fit(layout)


#: Why fixing the default pose works (docs/ui.md, "Crop-box fit").
FIT_HINT = (
    "Sticking out? Pose tail, ears or hair in Pose mode:",
    "no clip or built-in pose keys unmapped bones,",
    "so their pose carries into every animation.",
)


def draw_fit(layout, short=False):
    """The last fit check: a red box with one line per animation that sticks out, or a tick.
    ``short``: one line pointing to Preview (the Render panel)."""
    progress = render_ui.fit_progress
    if progress is not None:
        done, total = progress
        layout.label(text=f"Checking the fit: {done} / {total} poses (Esc stops)",
                     icon="SORTTIME")
        return
    if render_ui.fit_job is not None:
        layout.label(text="Checking the fit in the background...", icon="SORTTIME")
        return
    if render_ui.fit_error is not None and not short:
        layout.label(text=f"Crop-box check failed: {render_ui.fit_error}", icon="ERROR")
    lines = render_ui.fit_lines
    if lines is None:
        return
    if not lines:
        if not short:
            layout.label(text="Fits every crop box", icon="CHECKMARK")
        return
    box = layout.box()
    box.alert = True
    if short:
        box.label(text=f"{len(lines)} crop-box warning(s): see Preview", icon="ERROR")
        return
    for line in lines:
        box.label(text=line, icon="ERROR")


_PHASE_ICONS = {
    render_ui.DONE: "CHECKMARK",
    render_ui.STOPPED: "PAUSE",
    render_ui.FAILED: "ERROR",
}


class FACTORIO_AVATAR_BAKER_PT_render(_Panel, bpy.types.Panel):
    bl_idname = "FACTORIO_AVATAR_BAKER_PT_render"
    bl_parent_id = FACTORIO_AVATAR_BAKER_PT_main.bl_idname
    bl_label = "Render"

    def draw(self, context):
        layout = self.layout
        settings = getattr(context.scene, SCENE_OUTPUT)
        session = render_ui.current
        busy = session is not None and session.busy

        # The mod: its names and where it goes.
        column = layout.column(align=True)
        for name in ("character_name", "mod_name", "skin_id", "title"):
            column.prop(settings, name)
        resolution = resolution_of(settings)
        try:
            spec = render_ui.mod_spec(settings.character_name, settings.mod_name,
                                      settings.skin_id, settings.title, resolution)
        except ModError as error:
            spec = None
            layout.label(text=str(error), icon="ERROR")
        else:
            layout.label(text=f"Mod {spec.name} · skin {spec.skin_id}", icon="PACKAGE")
        layout.prop(settings, "output_dir")

        # How the sprites look and render.
        layout.separator()
        row = layout.row()
        row.prop(settings, "look", expand=True)
        row = layout.row()
        row.enabled = settings.look == toon.CLEAN_TOON
        row.prop(settings, "outline")
        row = layout.row()
        row.enabled = not busy  # a running render keeps its engine
        row.prop(settings, "engine")
        layout.prop(settings, "workers")
        row = layout.row()
        row.prop(settings, "quality", expand=True)
        row = layout.row()
        row.prop(settings, "resolution", expand=True)
        warning = ()
        if spec is not None and settings.output_dir.strip():
            mod_dir = Path(bpy.path.abspath(settings.output_dir)) / spec.name
            warning = render_ui.resolution_warning(mod_dir, resolution)
        if warning:
            box = layout.box()
            box.alert = True
            column = box.column(align=True)
            for index, line in enumerate(warning):
                column.label(text=line, icon="ERROR" if index == 0 else "BLANK1")
        elif resolution != 1:
            layout.label(text="2× takes about 3× as long to render", icon="INFO")
        draw_fit(layout, short=True)  # a warning only: Render stays enabled

        # Render, then the mod as a folder and as a zip to share.
        layout.separator()
        if busy:
            layout.progress(factor=session.fraction, type="BAR", text=session.status())
            if session.phase == render_ui.RENDERING:
                layout.operator(f"{OPS}.stop_render", icon="CANCEL")
            return
        layout.operator(f"{OPS}.render", text="Render Everything", icon="RENDER_ANIMATION"
                        ).tier = "ALL"
        column = layout.column(align=True)
        for t in TIERS:
            row = column.row(align=True)
            row.label(text=t.label)
            row.operator(f"{OPS}.render", text="Render", icon="RENDER_STILL").tier = t.id
        row = layout.row(align=True)
        row.operator(f"{OPS}.write_mod", icon="FILE_FOLDER")
        row.operator(f"{OPS}.export_zip", icon="PACKAGE")
        if session is not None and session.message:
            layout.label(text=session.message, icon=_PHASE_ICONS.get(session.phase, "INFO"))


_CLASSES = (
    FACTORIO_AVATAR_BAKER_PT_main,
    FACTORIO_AVATAR_BAKER_PT_avatar,
    FACTORIO_AVATAR_BAKER_PT_bones,
    FACTORIO_AVATAR_BAKER_PT_optional_bones,
    FACTORIO_AVATAR_BAKER_PT_outfits,
    FACTORIO_AVATAR_BAKER_PT_animations,
    FACTORIO_AVATAR_BAKER_PT_preview,
    FACTORIO_AVATAR_BAKER_PT_render,
)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
