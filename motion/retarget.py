# SPDX-License-Identifier: GPL-3.0-or-later
"""Clips (FBX files: Mixamo, Quaternius, any mapped humanoid rig) → actions on the avatar's
mapped armature.

Only Blender imports this module (it needs bpy and mathutils).

World-space retarget ([decision 0006](../docs/decisions/0006-world-space-retarget.md)):
the source armature's bones are mapped to the humanoid set the way an avatar is
(``detect.armature_map``: by name in any known scheme, else by skeleton shape), and
both rigs get a :class:`~.actions.Rig`: a character frame found from the rest pose and a
limb alignment that turns A-pose, T-pose or bent rests into the same reference pose (arms
and legs straight down). Per key time and humanoid bone the source gives a world rotation
relative to that reference pose, in character axes::

    W = C_s⁻¹ · posed · (align_s · rest_s)⁻¹ · C_s

which is exactly what a built-in pose gives, so the target side is
:meth:`Rig.bases_world <.actions.Rig.bases_world>` (``C_t · W · C_t⁻¹ · align_t · rest_t``,
walked down the target armature). Humanoid bones the source lacks follow their humanoid
parent. The hips offset from rest is measured in source leg lengths and played in target
leg lengths, so the feet travel as far, relative to the body, as in the clip; its horizontal
drift from the first key to the last is removed linearly (the clip plays in place).

The source pose is read from the clip's channelbag and evaluated here (no ``frame_set``, no
depsgraph): the target scene's meshes are never evaluated while importing.
"""

import math
import re
import time
from pathlib import Path

import bpy
from bpy_extras import anim_utils
from mathutils import Euler, Matrix, Quaternion, Vector

from ..contract import humanoid
from ..rig import bone_map, detect
from .actions import PoseError, Rig, curves_from_bases, write_curves

#: Name of the action made from ``<file>.fbx``: ``mx_<file>``.
CLIP_PREFIX = "mx_"
#: Custom property on a clip action: the file stem it was imported from.
CLIP_KEY = "fab_clip"
#: Custom property on a clip action: the armature data it was made for.
CLIP_ARMATURE = "fab_armature"

_PATH = re.compile(r'^pose\.bones\["((?:[^"\\]|\\.)*)"\]\.(\w+)$')
_CHANNELS = ("location", "rotation_quaternion", "rotation_euler", "rotation_axis_angle", "scale")
_DEFAULTS = {
    "location": (0.0, 0.0, 0.0),
    "rotation_quaternion": (1.0, 0.0, 0.0, 0.0),
    "rotation_euler": (0.0, 0.0, 0.0),
    "rotation_axis_angle": (0.0, 0.0, 1.0, 0.0),
    "scale": (1.0, 1.0, 1.0),
}
#: Imported data blocks removed after each clip.
_IMPORTED = (
    "objects",
    "armatures",
    "meshes",
    "materials",
    "images",
    "textures",
    "actions",
    "cameras",
    "lights",
    "collections",
    "node_groups",
)


class ClipError(ValueError):
    """A clip can't be imported (no armature, no animation, required bones missing)."""


def _unescape(name):
    return re.sub(r"\\(.)", r"\1", name)


# --- reading the source clip --------------------------------------------------------------


class Source:
    """An imported clip: the source armature's rig, its curves and key times."""

    def __init__(self, armature, action, slot=None):
        #: Where the map came from: a scheme name (``"mixamo"``, ``"unreal"``, ...) or
        #: ``detect.TOPOLOGY``.
        self.scheme, mapping = detect.armature_map(armature)
        try:
            self.rig = Rig(armature, mapping)
        except PoseError as error:
            raise ClipError(str(error)) from None
        self.armature = armature
        self.bones = armature.data.bones
        if slot is None:
            slot = action.slots[0] if len(action.slots) else None
        channelbag = anim_utils.action_get_channelbag_for_slot(action, slot) if slot else None
        if channelbag is None:
            raise ClipError(f"{action.name}: no keys for {armature.name}")
        # {bone: {channel: [fcurve or None per index]}}
        self.curves = {}
        times = set()
        for fcurve in channelbag.fcurves:
            match = _PATH.match(fcurve.data_path)
            if not match or match.group(2) not in _CHANNELS:
                continue
            bone, channel = _unescape(match.group(1)), match.group(2)
            if self.bones.get(bone) is None:
                continue
            slots = self.curves.setdefault(bone, {}).setdefault(
                channel, [None] * len(_DEFAULTS[channel])
            )
            if fcurve.array_index < len(slots):
                slots[fcurve.array_index] = fcurve
            points = fcurve.keyframe_points
            co = [0.0] * (2 * len(points))
            points.foreach_get("co", co)
            times.update(round(x, 4) for x in co[::2])
        if not times:
            raise ClipError(f"{action.name}: no keys")
        self.times = key_times(min(times), max(times))
        self.modes = {pb.name: pb.rotation_mode for pb in armature.pose.bones}

    def _value(self, bone, channel, frame):
        curves = self.curves.get(bone, {}).get(channel)
        default = _DEFAULTS[channel]
        if curves is None:
            return default
        return [c.evaluate(frame) if c else d for c, d in zip(curves, default, strict=True)]

    def _basis(self, bone, frame):
        location = Vector(self._value(bone, "location", frame))
        mode = self.modes[bone]
        if mode == "QUATERNION":
            rotation = Quaternion(self._value(bone, "rotation_quaternion", frame))
            rotation.normalize()
        elif mode == "AXIS_ANGLE":
            angle, *axis = self._value(bone, "rotation_axis_angle", frame)
            rotation = Quaternion(Vector(axis), angle)
        else:
            rotation = Euler(self._value(bone, "rotation_euler", frame), mode).to_quaternion()
        scale = Vector(self._value(bone, "scale", frame))
        return Matrix.LocRotScale(location, rotation, scale)

    def posed(self, frame):
        """``{armature bone: posed matrix}`` in the source armature's space at ``frame``."""
        posed = {}
        stack = [bone for bone in self.bones if bone.parent is None]
        while stack:
            bone = stack.pop()
            rest = bone.matrix_local
            if bone.parent is None:
                chain = rest
            else:
                chain = posed[bone.parent.name] @ bone.parent.matrix_local.inverted() @ rest
            posed[bone.name] = chain @ self._basis(bone.name, frame)
            stack.extend(bone.children)
        return posed

    def world(self, frame):
        """``({humanoid bone: world rotation in character axes}, hips offset)`` at ``frame``.

        The offset is in character axes and source leg lengths, travel not yet removed.
        """
        rig = self.rig
        posed = self.posed(frame)
        frame_q = rig.frame_q
        frame_inv = frame_q.inverted()
        world = {}
        for bone in humanoid.BONES:
            name = rig.map.get(bone)
            if name is None:
                world[bone] = world[humanoid.PARENT[bone]]  # hips is always mapped
                continue
            rest = self.bones[name].matrix_local.to_quaternion()
            current = posed[name].to_3x3().normalized().to_quaternion()
            delta = current @ (rig.align[bone] @ rest).inverted()
            world[bone] = frame_inv @ delta @ frame_q
        hips = rig.map["hips"]
        moved = posed[hips].translation - self.bones[hips].matrix_local.translation
        offset = rig.frame.transposed() @ moved / rig.leg_length
        return world, offset


def key_times(first, last):
    """Every whole frame from ``first`` to ``last``, both ends included exactly."""
    inner = range(math.floor(first) + 1, math.ceil(last))
    return [first, *(float(f) for f in inner), last] if last > first else [first]


def remove_travel(times, offsets):
    """Subtract the horizontal (x, y) hips drift from the first key to the last, linearly."""
    if len(times) < 2 or times[-1] == times[0]:
        return [Vector(o) for o in offsets]
    drift = offsets[-1] - offsets[0]
    drift.z = 0.0
    span = times[-1] - times[0]
    return [o - drift * ((t - times[0]) / span) for t, o in zip(times, offsets, strict=True)]


def retarget(source, target_rig, own_pose):
    """``[(frame, {target bone: matrix_basis})]`` for every source key time."""
    samples = [source.world(t) for t in source.times]
    offsets = remove_travel(source.times, [offset for _world, offset in samples])
    return [
        (t, target_rig.bases_world(world, offset, own_pose))
        for t, (world, _o), offset in zip(source.times, samples, offsets, strict=True)
    ]


# --- clip actions ---------------------------------------------------------------------------


def clip_action_name(stem):
    return CLIP_PREFIX + stem


def find_clip_action(armature, stem):
    for action in bpy.data.actions:
        if action.get(CLIP_KEY) == stem and action.get(CLIP_ARMATURE) == armature.data.name:
            return action
    return None


def _clear(action):
    for layer in list(action.layers):
        action.layers.remove(layer)
    for slot in list(action.slots):
        action.slots.remove(slot)


def make_clip_action(armature, stem, source, rig=None):
    """Retarget ``source`` onto ``armature`` as the action ``mx_<stem>``.

    An earlier import of the same file for this armature is rewritten in place, so a pick
    in ``Scene.factorio_avatar_baker_actions`` keeps pointing at it. Not assigned; fake user.
    """
    rig = rig or Rig(armature)
    own_pose = {pb.name: pb.matrix_basis.copy() for pb in armature.pose.bones}
    curves = curves_from_bases(armature.pose.bones, retarget(source, rig, own_pose))
    action = find_clip_action(armature, stem)
    if action is None:
        action = bpy.data.actions.new(clip_action_name(stem))
    else:
        _clear(action)
    action.use_fake_user = True
    action[CLIP_KEY] = stem
    action[CLIP_ARMATURE] = armature.data.name
    slot = action.slots.new(id_type="OBJECT", name=armature.name)
    write_curves(action, slot, curves)
    action.use_frame_range = True
    action.frame_start, action.frame_end = source.times[0], source.times[-1]
    return action


# --- FBX files ------------------------------------------------------------------------------


def clip_files(folder):
    """The ``.fbx`` files directly in ``folder``, sorted by name."""
    folder = Path(folder)
    return sorted(
        (p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".fbx"),
        key=lambda p: p.name.lower(),
    )


def _snapshot():
    return {kind: set(getattr(bpy.data, kind)) for kind in _IMPORTED}


def _remove_new(before, keep):
    new = [
        i
        for kind in _IMPORTED
        for i in getattr(bpy.data, kind)
        if i not in before[kind] and i != keep
    ]
    if new:
        bpy.data.batch_remove(new)


def import_clip(armature, path, rig=None):
    """Import one FBX file and retarget it onto ``armature``: the ``mx_<stem>`` action.

    Everything the FBX importer made is removed again; the scene's frame rate, frame range,
    selection and active object are restored.
    """
    path = Path(path)
    context = bpy.context
    scene = context.scene
    view_layer = context.view_layer
    kept = (scene.render.fps, scene.render.fps_base, scene.frame_start, scene.frame_end)
    active = view_layer.objects.active
    selected = [obj for obj in view_layer.objects if obj.select_get()]
    before = _snapshot()
    action = None
    try:
        result = bpy.ops.import_scene.fbx(filepath=str(path), use_anim=True)
        if "FINISHED" not in result:
            raise ClipError(f"{path.name}: the FBX importer failed")
        new = [obj for obj in bpy.data.objects if obj not in before["objects"]]
        source_obj = bone_map.pick_armature(new)
        if source_obj is None:
            raise ClipError(f"{path.name}: no armature in the file")
        animation = source_obj.animation_data
        if animation is None or animation.action is None:
            raise ClipError(f"{path.name}: no animation in the file")
        source = Source(source_obj, animation.action, animation.action_slot)
        action = make_clip_action(armature, path.stem, source, rig)
        return action
    finally:
        _remove_new(before, action)
        view_layer.update()  # else its object list still holds the removed objects (None)
        scene.render.fps, scene.render.fps_base, scene.frame_start, scene.frame_end = kept
        for obj in view_layer.objects:
            obj.select_set(obj in selected)
        view_layer.objects.active = active


def import_clips(armature, folder):
    """Import every FBX file in ``folder`` onto ``armature``.

    Returns ``(actions, errors, seconds)``: ``{stem: action}``, ``{file name: message}`` and
    ``{stem: import time}``. Raises :class:`PoseError` if the armature itself isn't mapped.
    """
    rig = Rig(armature)
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    actions, errors, seconds = {}, {}, {}
    for path in clip_files(folder):
        start = time.perf_counter()
        try:
            actions[path.stem] = import_clip(armature, path, rig)
        except (ClipError, RuntimeError) as error:
            errors[path.name] = str(error)
        else:
            seconds[path.stem] = time.perf_counter() - start
    return actions, errors, seconds
