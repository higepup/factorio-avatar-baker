# SPDX-License-Identifier: GPL-3.0-or-later
"""Operators of the panel that no other area has: the bone fix per humanoid bone, outfit
Save/Load per tier, Preview Pose, and Render / Stop / Write Mod / Export Zip. The panel's
other buttons are the rig and motion operators. Only Blender imports this module (it needs
bpy)."""

from pathlib import Path

import bpy
from bpy_extras.io_utils import ExportHelper

from ..contract import humanoid
from ..contract.animations import TIERS, animation, tier
from ..motion.actions import PoseError, remember_file_pose
from ..output.export import export_zip
from ..output.mod import ModError, written_folder_name
from ..render import look
from ..render import scene as render_scene
from ..render.fingerprint import unit_sources
from ..render.passes import PassError
from ..rig.bone_map import missing_required, read_map, write_map
from ..rig.working_copy import copy_of
from . import mapping
from . import render as render_ui
from .preview import clamp_frame, direction_for, facing_heading, preview_range
from .props import SCENE_OUTPUT, SCENE_PREVIEW, animation_of, resolution_of

_TIER_ITEMS = [(t.id, t.label, f"The {t.label} tier") for t in TIERS]


# --- bone map fixes -------------------------------------------------------------------------

#: The "(none)" entry of the bone dropdown. Enum identifiers can't be empty, so a reserved
#: name is used; an armature bone of this exact name isn't offered.
UNMAPPED = "__unmapped__"

#: Dynamic enum items must stay referenced from Python, or Blender shows garbage labels.
_bone_items_cache = []


def _bone_items(_self, context):
    armature = render_scene.armature_of(context.scene) if context is not None else None
    names = [bone.name for bone in armature.data.bones] if armature is not None else []
    items = [(UNMAPPED, "(none)", "Leave this humanoid bone unmapped", "X", 0)]
    items += [(name, name, f"Map to the armature bone {name}", "BONE_DATA", index + 1)
              for index, name in enumerate(names) if name != UNMAPPED]
    _bone_items_cache[:] = items
    return _bone_items_cache


class FACTORIO_AVATAR_BAKER_OT_set_bone(bpy.types.Operator):
    """Pick the armature bone for this humanoid bone (a bone used by another humanoid bone
    moves here). Map Bones again replaces every fix"""

    bl_idname = "factorio_avatar_baker.set_bone"
    bl_label = "Set Bone"
    bl_options = {"REGISTER", "UNDO"}
    bl_property = "armature_bone"

    humanoid_bone: bpy.props.EnumProperty(
        name="Humanoid Bone",
        items=[(bone, mapping.bone_label(bone), f"The humanoid bone {bone}")
               for bone in humanoid.BONES],
        options={"SKIP_SAVE"},
    )
    armature_bone: bpy.props.EnumProperty(
        name="Armature Bone", items=_bone_items, options={"SKIP_SAVE"}
    )

    @classmethod
    def poll(cls, context):
        if render_scene.armature_of(context.scene) is None:
            cls.poll_message_set("Map Bones first: no armature picked")
            return False
        return True

    def invoke(self, context, event):
        context.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        armature = render_scene.armature_of(context.scene)
        bone = self.humanoid_bone
        name = "" if self.armature_bone == UNMAPPED else self.armature_bone
        stored, taken_from = mapping.assign(read_map(armature), bone, name)
        write_map(armature, stored)
        label = mapping.bone_label(bone)
        if not name:
            self.report({"INFO"}, f"{label}: unmapped")
        elif taken_from:
            self.report({"INFO"}, f"{label}: {name} (moved from "
                                  f"{mapping.bone_label(taken_from).lower()})")
        else:
            self.report({"INFO"}, f"{label}: {name}")
        missing = missing_required(armature)
        if missing:
            self.report({"WARNING"}, f"Still missing: {', '.join(missing)}")
        return {"FINISHED"}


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


@bpy.app.handlers.persistent
def _remember_pose_on_save(_filepath=None, *_args):
    """Before every save, remember each scene armature's own pose (``fab_file_pose``): a hand
    edit of a channel Preview Pose's still-assigned action keys would be lost when the file
    is opened again (loading plays the action over it), so it goes into the file (#90)."""
    for scene in bpy.data.scenes:
        armature = render_scene.armature_of(scene)
        if armature is not None and armature.animation_data is not None \
                and armature.animation_data.action is not None:
            remember_file_pose(armature)


def _look_through_camera(context):
    """Switch the 3D view the button was pressed in to the scene camera (none headless)."""
    space = getattr(context, "space_data", None)
    if space is not None and getattr(space, "type", None) == "VIEW_3D":
        space.region_3d.view_perspective = "CAMERA"


# --- crop-box fit ---------------------------------------------------------------------------


def run_fit_check(scene, tier_ids=None):
    """``render.fit.check`` → ``ui.render.fit_lines`` (the panel's warning box). Returns the
    lines. A warning only: callers go on whatever it finds."""
    from ..render import fit

    lines = fit.summary(fit.check(scene, tier_ids))
    render_ui.fit_job = render_ui.fit_error = None
    render_ui.fit_lines = lines
    return lines


#: Seconds of fit check per timer tick of the modal Check Fit (at least one evaluation).
FIT_SLICE = 0.1

#: Events the modal Check Fit lets through: looking around, never editing (the scene is
#: posed between two slices and put back at the end, so an edit there would be lost).
_FIT_PASS = frozenset({
    "MOUSEMOVE", "INBETWEEN_MOUSEMOVE", "MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE",
    "WHEELINMOUSE", "WHEELOUTMOUSE", "TRACKPADPAN", "TRACKPADZOOM", "MOUSEROTATE",
    "MOUSESMARTZOOM", "NDOF_MOTION", "WINDOW_DEACTIVATE",
})


class FACTORIO_AVATAR_BAKER_OT_check_fit(bpy.types.Operator):
    """Check that every tier's avatar, posed for each animation and direction, stays inside
    the sprite crop boxes; parts that stick out (a tail, ears) are cut off. Render checks too"""

    bl_idname = "factorio_avatar_baker.check_fit"
    bl_label = "Check Fit"
    bl_options = {"REGISTER"}  # reads the scene and puts it back: nothing to undo

    @classmethod
    def poll(cls, context):
        armature = render_scene.armature_of(context.scene)
        if armature is None:
            cls.poll_message_set("Map Bones first: no armature picked")
            return False
        if missing_required(armature):
            cls.poll_message_set("Map every required bone first")
            return False
        if render_ui.fit_progress is not None:
            cls.poll_message_set("A fit check is running")
            return False
        return True

    def _build(self, scene):
        """The camera and props (they count as part of the sprite)."""
        if render_scene.CAMERA not in render_scene.own_objects(scene):
            render_scene.build(scene, render_scene.armature_of(scene))

    def _report_lines(self, lines):
        if lines:
            self.report({"WARNING"}, f"{len(lines)} crop-box warning(s): {lines[0]}")
        else:
            self.report({"INFO"}, "The avatar fits every crop box")

    def execute(self, context):
        """In one go (scripts, headless): the button itself runs :meth:`invoke`."""
        scene = context.scene
        try:
            self._build(scene)
            lines = run_fit_check(scene)
        except (PoseError, PassError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self._report_lines(lines)
        return {"FINISHED"}

    def invoke(self, context, event):
        """The button: the same check in slices of ``FIT_SLICE`` seconds on a timer, so
        Blender keeps drawing (progress in the panel) and Esc stops it; editing waits."""
        from ..render import fit

        window = getattr(context, "window", None)
        if window is None:
            return self.execute(context)
        try:
            self._build(context.scene)
        except (PoseError, PassError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self._steps = fit.steps(context.scene)
        render_ui.forget_fit()
        render_ui.fit_progress = (0, 0)
        wm = context.window_manager
        self._timer = wm.event_timer_add(0.01, window=window)
        wm.modal_handler_add(self)
        _status(context, "Checking the crop-box fit (Esc stops)")
        _redraw()
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        import time

        from ..render import fit

        if event.type == "ESC":
            self._steps.close()  # puts the scene back
            self._end(context)
            self.report({"INFO"}, "Check Fit stopped")
            return {"CANCELLED"}
        if event.type != "TIMER":
            return {"PASS_THROUGH"} if event.type in _FIT_PASS else {"RUNNING_MODAL"}
        # Every window timer arrives as TIMER (smooth view's too): run a slice, but let the
        # event through so another operator's timer isn't swallowed.
        deadline = time.perf_counter() + FIT_SLICE
        try:
            while True:
                render_ui.fit_progress = next(self._steps)
                if time.perf_counter() >= deadline:
                    break
        except StopIteration as done:
            self._end(context)
            render_ui.fit_lines = fit.summary(done.value)
            self._report_lines(render_ui.fit_lines)
            return {"FINISHED"}
        except Exception as error:  # noqa: BLE001 - the generator has put the scene back
            self._end(context)
            self.report({"ERROR"}, f"Check Fit failed: {error}")
            return {"CANCELLED"}
        _redraw()
        return {"PASS_THROUGH"}

    def cancel(self, context):
        """Blender ends the modal (a file is loaded, the window closes): put the scene back
        while it still exists, and drop the timer."""
        try:
            self._steps.close()
        except Exception:  # noqa: BLE001 - the old file's data may already be gone
            pass
        self._end(context)

    def _end(self, context):
        if self._timer is not None:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        render_ui.fit_progress = None
        _status(context, None)
        _redraw()


def _status(context, text):
    """The status bar text (``None`` puts Blender's back)."""
    workspace = getattr(context, "workspace", None)
    if workspace is not None:
        workspace.status_text_set(text)


# --- render ---------------------------------------------------------------------------------

ALL_TIERS = "ALL"


def _tick():
    """``bpy.app.timers`` callback: advances the session and the background fit check,
    redraws the sidebars."""
    session = render_ui.current
    busy = session is not None and session.tick()
    checking = render_ui.poll_fit()
    _redraw()
    return render_ui.TICK if busy or checking else None


def _redraw():
    wm = getattr(bpy.context, "window_manager", None)
    for window in getattr(wm, "windows", ()):
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def _follow(session):
    render_ui.current = session
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=render_ui.TICK, persistent=True)


def file_changed() -> bool:
    """Unsaved changes in the open file (``bpy.data.is_dirty``). Headless, it doesn't follow
    edits as the UI does (a Python write pushes no undo step), so tests replace this."""
    return bpy.data.is_dirty


def _output(context):
    """``(ModSpec, mod folder, frame folder)`` of the scene's settings; raises ``ModError``
    with a message for the user."""
    settings = getattr(context.scene, SCENE_OUTPUT)
    resolution = resolution_of(settings)
    spec = render_ui.mod_spec(settings.character_name, settings.mod_name, settings.skin_id,
                              settings.title, resolution)
    if not bpy.data.filepath:
        raise ModError("Save the file first (Make Factorio Copy)")
    if not settings.output_dir.strip():
        raise ModError("Pick an output folder")
    folder = Path(bpy.path.abspath(settings.output_dir)).resolve()
    return spec, folder / spec.name, render_ui.frames_dir(bpy.data.filepath, resolution)


class FACTORIO_AVATAR_BAKER_OT_render(bpy.types.Operator):
    """Render the avatar's sprites in background Blenders, then pack the sheets and write the
    mod folder. Frames already rendered from the same avatar, outfit and action are kept"""

    bl_idname = "factorio_avatar_baker.render"
    bl_label = "Render"
    bl_options = {"REGISTER"}  # no undo push: that would mark the file changed

    tier: bpy.props.EnumProperty(
        name="Tier",
        items=[(ALL_TIERS, "Everything", "Every tier")] + _TIER_ITEMS,
        default=ALL_TIERS,
    )

    @classmethod
    def poll(cls, context):
        """Greyed until an armature is picked and every required bone is mapped."""
        armature = render_scene.armature_of(context.scene)
        if armature is None:
            cls.poll_message_set("Map Bones first: no armature picked")
            return False
        missing = missing_required(armature)
        if missing:
            cls.poll_message_set(f"Map every required bone first; missing: {', '.join(missing)}")
            return False
        return True

    def execute(self, context):
        from ..render import fit_job, workers

        scene = context.scene
        if render_ui.busy():
            self.report({"ERROR"}, "A render is running: one at a time (Stop it first)")
            return {"CANCELLED"}
        try:
            spec, mod_dir, frame_dir = _output(context)
        except ModError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        if not copy_of(bpy.data.scenes):
            self.report({"ERROR"}, "Render works in the Factorio copy: Make Factorio Copy first")
            return {"CANCELLED"}
        armature = render_scene.armature_of(scene)
        if armature is None:
            self.report({"ERROR"}, "No armature picked: map the bones first")
            return {"CANCELLED"}
        missing = missing_required(armature)
        if missing:
            self.report({"ERROR"}, f"Map the bones first; missing: {', '.join(missing)}")
            return {"CANCELLED"}

        # The render starts from the saved file: save it when it has changes. The stamps key
        # on a content hash of what the frames show (decision 0027), not on the file, so a
        # save that changes nothing visible (names, Preview Pose) keeps the frames rendered.
        # The workers open a stripped render copy made from it (decision 0030); this file is
        # never written by that.
        built = render_scene.CAMERA in render_scene.own_objects(scene)
        if file_changed() or not built:
            render_scene.build(scene, armature)
            bpy.ops.wm.save_mainfile()
        blend = bpy.data.filepath
        source = unit_sources(scene)
        tiers = None if self.tier == ALL_TIERS else [self.tier]
        units = workers.select_units(tiers=tiers)
        label = "Everything" if tiers is None else tier(self.tier).label
        command = None if render_ui.child_command is None else render_ui.child_command(blend)
        settings = getattr(scene, SCENE_OUTPUT)
        try:
            job = workers.start_render(frame_dir, units, settings.workers, source, blend=blend,
                                       scene=scene.name, engine_id=settings.engine,
                                       command=command, copy=True,
                                       quality=settings.quality,
                                       resolution=resolution_of(settings))
        except workers.RenderBusy as error:
            job = workers.attach(frame_dir)
            if job is None or not workers.render_running(frame_dir):
                self.report({"ERROR"}, str(error))
                return {"CANCELLED"}
            label = "Earlier render"
            self.report({"INFO"}, "A render started earlier is still running: following it")
        else:
            self.report({"INFO"}, f"Rendering {label.lower()} with {len(job.processes)} "
                                  f"worker(s) into {frame_dir}")
            # Crop-box fit: in one more background Blender on the render copy (decision
            # 0035), so Render returns at once; the panel's timer shows the lines when
            # they're written. A warning only: the render goes ahead whatever it finds.
            try:
                render_ui.follow_fit(fit_job.start(
                    frame_dir, job.job, source, tiers, blend=blend, scene=scene.name,
                    command=command, previous=render_ui.fit_job))
            except Exception as error:  # noqa: BLE001 - the check must never stop a render
                render_ui.forget_fit()
                render_ui.fit_error = str(error)
                self.report({"WARNING"}, f"Crop-box check failed to start: {error}")
        _follow(render_ui.RenderSession(frame_dir, mod_dir, spec, label, job))
        return {"FINISHED"}


class FACTORIO_AVATAR_BAKER_OT_stop_render(bpy.types.Operator):
    """Stop the render after each worker's current frame; Render resumes it later"""

    bl_idname = "factorio_avatar_baker.stop_render"
    bl_label = "Stop"
    bl_options = {"REGISTER"}

    def execute(self, context):
        session = render_ui.current
        if session is None or session.phase != render_ui.RENDERING:
            self.report({"WARNING"}, "No render is running")
            return {"CANCELLED"}
        session.stop()
        self.report({"INFO"}, "Stopping after the current frames")
        return {"FINISHED"}


class FACTORIO_AVATAR_BAKER_OT_write_mod(bpy.types.Operator):
    """Pack the frames already rendered and write the mod folder, without rendering (e.g.
    after changing the title)"""

    bl_idname = "factorio_avatar_baker.write_mod"
    bl_label = "Write Mod"
    bl_options = {"REGISTER"}

    def execute(self, context):
        if render_ui.busy():
            self.report({"ERROR"}, "A render is running: wait for it to finish")
            return {"CANCELLED"}
        try:
            spec, mod_dir, frame_dir = _output(context)
        except ModError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        if not frame_dir.is_dir():
            self.report({"ERROR"}, "Nothing rendered yet: press Render first")
            return {"CANCELLED"}

        _follow(render_ui.RenderSession(frame_dir, mod_dir, spec, "Write Mod"))
        self.report({"INFO"}, f"Writing {mod_dir}")
        return {"FINISHED"}


class FACTORIO_AVATAR_BAKER_OT_export_zip(bpy.types.Operator, ExportHelper):
    """Zip the mod folder as last written (Render or Write Mod), with the <name>_<version>
    folder inside that Factorio expects, to share it with friends"""

    bl_idname = "factorio_avatar_baker.export_zip"
    bl_label = "Export Zip"
    bl_options = {"REGISTER"}

    filename_ext = ".zip"
    filter_glob: bpy.props.StringProperty(default="*.zip", options={"HIDDEN"})

    def _mod(self, context):
        """``(mod folder, mod name)``; raises ``ModError`` with a message for the user."""
        if render_ui.busy():
            raise ModError("A render is running: wait for it to finish")
        spec, mod_dir, _frame_dir = _output(context)
        return mod_dir, spec.name

    def invoke(self, context, _event):
        try:
            mod_dir, name = self._mod(context)
            folder = written_folder_name(mod_dir, name)
        except ModError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        # Next to the working copy, not in the output folder: that may be Factorio's mods
        # folder, where the zip and the folder of the same mod would clash.
        self.filepath = str(Path(bpy.data.filepath).with_name(folder + self.filename_ext))
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        try:
            mod_dir, name = self._mod(context)
            result = export_zip(mod_dir, bpy.path.abspath(self.filepath), name)
        except (ModError, OSError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Exported {result.zip_path} ({result.folder})")
        return {"FINISHED"}


_CLASSES = (
    FACTORIO_AVATAR_BAKER_OT_set_bone,
    FACTORIO_AVATAR_BAKER_OT_save_outfit,
    FACTORIO_AVATAR_BAKER_OT_load_outfit,
    FACTORIO_AVATAR_BAKER_OT_preview_pose,
    FACTORIO_AVATAR_BAKER_OT_check_fit,
    FACTORIO_AVATAR_BAKER_OT_render,
    FACTORIO_AVATAR_BAKER_OT_stop_render,
    FACTORIO_AVATAR_BAKER_OT_write_mod,
    FACTORIO_AVATAR_BAKER_OT_export_zip,
)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    if _remember_pose_on_save not in bpy.app.handlers.save_pre:
        bpy.app.handlers.save_pre.append(_remember_pose_on_save)


def unregister():
    if _remember_pose_on_save in bpy.app.handlers.save_pre:
        bpy.app.handlers.save_pre.remove(_remember_pose_on_save)
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
