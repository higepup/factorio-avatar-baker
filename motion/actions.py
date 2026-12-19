# SPDX-License-Identifier: GPL-3.0-or-later
"""Built-in poses (``motion/poses.py``) → Blender actions on a mapped armature.

Only Blender imports this module (it needs bpy and mathutils).

For every mapped humanoid bone the pose gives a world rotation ``W`` in character axes.
In the armature's space the bone ends up at::

    rotation = C · W · C⁻¹ · align · rest        position = where its parent puts it
                                                (hips: + the pose's offset)

- ``C``: the character frame in armature space, found from the rest pose (right = right
  upper leg − left upper leg, up = hips → head), so the facing is detected, never assumed.
- ``align``: turns upper/lower arms and legs from their rest direction to straight down
  (A-pose, T-pose and bent rests all become the same reference pose); hands, fingers, feet
  and toes keep their rest angle to the segment above.

That target is turned into each bone's own basis by walking down the armature from the
roots, so no depsgraph update is needed. Bones without a humanoid mapping (tail, ears,
hair, twist bones) are not keyed: they keep the file's own pose, and bones below them
follow it.

Keys are written through the layered-action API (``Action.layers`` → keyframe strip →
channelbag for the armature's slot), which 4.5 and 5.x share; ``Action.fcurves`` is gone
in 5.0 and is never used here.
"""

import bpy
from mathutils import Matrix, Quaternion, Vector

from ..contract import humanoid
from ..rig import bone_map
from . import poses
from .props import GUN_HOLD, SCENE_ACTIONS

#: Custom property on a built-in action: its key in :func:`poses.builtins`.
BUILTIN_KEY = "fab_builtin"
#: Custom property on a built-in action: the armature data it was made for.
BUILTIN_ARMATURE = "fab_armature"

#: Limb segments aligned to point straight down in the reference pose, with the bone whose
#: head ends the segment.
SEGMENTS = {}
for _side in (humanoid.LEFT_PREFIX, humanoid.RIGHT_PREFIX):
    SEGMENTS[_side + "UpperArm"] = _side + "LowerArm"
    SEGMENTS[_side + "LowerArm"] = _side + "Hand"
    SEGMENTS[_side + "UpperLeg"] = _side + "LowerLeg"
    SEGMENTS[_side + "LowerLeg"] = _side + "Foot"
del _side


class PoseError(ValueError):
    """The armature can't take built-in poses or clips (required bones missing)."""


# --- the rig's reference pose ----------------------------------------------------------


class Rig:
    """What the conversion needs from one armature's rest pose and bone map."""

    def __init__(self, armature, mapping=None):
        """``mapping``: ``{humanoid bone: armature bone}``; default the stored bone map."""
        if mapping is None:
            missing = bone_map.missing_required(armature)
            mapping = bone_map.valid_map(armature)
        else:
            bones = armature.data.bones
            mapping = {h: b for h, b in mapping.items() if bones.get(b) is not None}
            missing = [bone for bone in humanoid.REQUIRED if bone not in mapping]
        if missing:
            raise PoseError(f"{armature.name}: required bones not mapped: {', '.join(missing)}")
        self.armature = armature
        self.bones = armature.data.bones
        self.map = mapping  # humanoid -> armature bone
        self.humanoid_of = {name: bone for bone, name in self.map.items()}
        self.frame = self._character_frame()
        self.frame_q = self.frame.to_quaternion()
        self.leg_length = self._leg_length()
        self.align = self._alignment()

    def head(self, humanoid_bone):
        return self.bones[self.map[humanoid_bone]].head_local

    def _character_frame(self):
        up = self.head("head") - self.head("hips")
        right = self.head("rightUpperLeg") - self.head("leftUpperLeg")
        if up.length < 1e-9 or right.length < 1e-9:
            raise PoseError(f"{self.armature.name}: can't find up/right from the rest pose")
        up.normalize()
        right = right - up * right.dot(up)
        if right.length < 1e-9:
            raise PoseError(f"{self.armature.name}: the hips are in line with the head")
        right.normalize()
        forward = up.cross(right)
        return Matrix((right, forward, up)).transposed()  # columns: x, y, z

    def _leg_length(self):
        lengths = [
            (self.head(side + "LowerLeg") - self.head(side + "UpperLeg")).length
            + (self.head(side + "Foot") - self.head(side + "LowerLeg")).length
            for side in (humanoid.LEFT_PREFIX, humanoid.RIGHT_PREFIX)
        ]
        return sum(lengths) / len(lengths)

    def _alignment(self):
        """``{humanoid bone: Quaternion}`` turning the rest pose into the reference pose."""
        down = -self.frame.col[2]
        align = {}
        for bone in humanoid.BONES:
            end = SEGMENTS.get(bone)
            if end and bone in self.map and end in self.map:
                direction = self.head(end) - self.head(bone)
                if direction.length > 1e-9:
                    align[bone] = direction.rotation_difference(down)
                    continue
            parent = humanoid.PARENT[bone]
            align[bone] = align[parent] if parent else Quaternion()
        return align

    def to_armature(self, q):
        """A rotation in character axes, ``(w, x, y, z)``, in armature axes."""
        return self.frame_q @ Quaternion(q) @ self.frame_q.inverted()

    def bases(self, pose, own_pose):
        """``{armature bone: matrix_basis}`` of every mapped bone for ``pose``.

        ``own_pose``: ``{armature bone: matrix_basis}`` of the unmapped bones (the file's
        own pose), which mapped bones below them follow.
        """
        return self.bases_world(poses.world_rotations(pose), pose.offset, own_pose)

    def bases_world(self, world, offset, own_pose):
        """Like :meth:`bases`, from ``world``: ``{humanoid bone: world rotation}`` in
        character axes (every humanoid bone, relative to the reference pose) and ``offset``:
        the hips offset in character axes, in leg lengths."""
        offset = self.frame @ Vector(offset) * self.leg_length
        posed, bases = {}, {}
        stack = [bone for bone in self.bones if bone.parent is None]
        while stack:
            bone = stack.pop()
            rest = bone.matrix_local
            if bone.parent is None:
                chain = rest.copy()
            else:
                parent = bone.parent
                chain = posed[parent.name] @ parent.matrix_local.inverted() @ rest
            target = self.humanoid_of.get(bone.name)
            if target is None:
                posed[bone.name] = chain @ own_pose[bone.name]
            else:
                rotation = self.to_armature(world[target]) @ self.align[target]
                rotation = rotation @ rest.to_quaternion()
                position = chain.translation + (offset if target == "hips" else Vector())
                matrix = Matrix.Translation(position) @ rotation.to_matrix().to_4x4()
                posed[bone.name] = matrix
                bases[bone.name] = chain.inverted() @ matrix
            stack.extend(bone.children)
        return bases


# --- writing actions ---------------------------------------------------------------------


def _channels(pose_bone, basis, previous):
    """``[(data path, values)]`` to key for one bone, and the rotation to continue from."""
    location, rotation, _scale = basis.decompose()
    name = bpy.utils.escape_identifier(pose_bone.name)
    channels = []
    if not pose_bone.bone.use_connect:
        channels.append((f'pose.bones["{name}"].location', tuple(location)))
    mode = pose_bone.rotation_mode
    if mode == "QUATERNION":
        if previous is not None:
            rotation.make_compatible(previous)
        channels.append((f'pose.bones["{name}"].rotation_quaternion', tuple(rotation)))
        return channels, rotation
    if mode == "AXIS_ANGLE":
        axis, angle = rotation.to_axis_angle()
        channels.append((f'pose.bones["{name}"].rotation_axis_angle', (angle, *axis)))
        return channels, rotation
    euler = rotation.to_euler(mode, previous) if previous is not None else rotation.to_euler(mode)
    channels.append((f'pose.bones["{name}"].rotation_euler', tuple(euler)))
    return channels, euler


def curves_from_bases(pose_bones, keyed):
    """``keyed``: ``[(frame, {armature bone: matrix_basis})]`` in frame order → the curves
    for :func:`write_curves`. Quaternion signs stay continuous, Euler angles compatible."""
    curves, previous = {}, {}
    for frame, bases in keyed:
        for bone_name, basis in bases.items():
            pose_bone = pose_bones[bone_name]
            channels, previous[bone_name] = _channels(pose_bone, basis, previous.get(bone_name))
            for path, values in channels:
                for index, value in enumerate(values):
                    curves.setdefault((path, index), (bone_name, []))[1].append((frame, value))
    return curves


def write_curves(action, slot, curves):
    """``curves``: ``{(data path, index): (group, [(frame, value), ...])}``."""
    layer = action.layers.new("Layer")
    strip = layer.strips.new(type="KEYFRAME")
    channelbag = strip.channelbag(slot, ensure=True)
    groups = {}
    for (path, index), (group_name, keys) in curves.items():
        fcurve = channelbag.fcurves.new(path, index=index)
        group = groups.get(group_name)
        if group is None:
            group = groups[group_name] = channelbag.groups.new(group_name)
        fcurve.group = group
        points = fcurve.keyframe_points
        points.add(len(keys))
        points.foreach_set("co", [c for key in keys for c in key])
        for point in points:
            point.interpolation = "LINEAR"
        fcurve.update()


def builtin_action_name(armature, key):
    return f"FAB {key} ({armature.name})"


def make_builtin_action(armature, key, rig=None):
    """Create (or re-create) the built-in action ``key`` for ``armature``.

    The action is not assigned; it has a fake user so it's saved with the file.
    """
    builtin = poses.all_builtins()[key]
    rig = rig or Rig(armature)
    own_pose = {pb.name: pb.matrix_basis.copy() for pb in armature.pose.bones}
    pose_bones = armature.pose.bones

    keyed = (
        (frame, rig.bases(builtin.pose(builtin.phase(frame)), own_pose))
        for frame in builtin.key_frames()
    )
    curves = curves_from_bases(pose_bones, keyed)

    old = find_builtin_action(armature, key)
    if old is not None:
        bpy.data.actions.remove(old)
    action = bpy.data.actions.new(builtin_action_name(armature, key))
    action.use_fake_user = True
    action[BUILTIN_KEY] = key
    action[BUILTIN_ARMATURE] = armature.data.name
    slot = action.slots.new(id_type="OBJECT", name=armature.name)
    write_curves(action, slot, curves)
    start, end = builtin.frame_range
    action.use_frame_range = True
    action.frame_start, action.frame_end = start, end
    action.use_cyclic = builtin.animation.loop
    return action


def find_builtin_action(armature, key):
    for action in bpy.data.actions:
        if action.get(BUILTIN_KEY) == key and action.get(BUILTIN_ARMATURE) == armature.data.name:
            return action
    return None


def make_builtin_actions(armature, hold=poses.PISTOL):
    """Create (or re-create) every built-in action for ``armature`` with the gun ``hold``:
    ``{key: action}``. The other hold's gun actions are left as they are."""
    rig = Rig(armature)
    return {key: make_builtin_action(armature, key, rig) for key in poses.builtins(hold)}


# --- which action plays an animation -----------------------------------------------------


def chosen_action(scene, animation_name):
    """The action the user picked for ``animation_name``, or ``None`` (= built-in)."""
    name = poses.SHARED.get(animation_name, animation_name)
    return getattr(getattr(scene, SCENE_ACTIONS), name)


def gun_hold(scene):
    """How the built-in gun animations hold the gun: ``poses.PISTOL`` or ``poses.RIFLE``."""
    hold = getattr(getattr(scene, SCENE_ACTIONS), GUN_HOLD, poses.DEFAULT_HOLD)
    return hold if hold in poses.HOLDS else poses.DEFAULT_HOLD


def action_for(scene, armature, tier_id, animation_name):
    """The action that plays ``animation_name`` on ``tier_id``: the user's pick, else the
    built-in one for the scene's gun hold (made now if it doesn't exist yet)."""
    action = chosen_action(scene, animation_name)
    if action is not None:
        return action
    key = poses.builtin_key(tier_id, animation_name, gun_hold(scene))
    return find_builtin_action(armature, key) or make_builtin_action(armature, key)


def assign_action(armature, action):
    """Play ``action`` on ``armature``, with a slot that suits it."""
    animation_data = armature.animation_data or armature.animation_data_create()
    animation_data.action = action
    if animation_data.action_slot is None:
        slots = animation_data.action_suitable_slots
        if slots:
            animation_data.action_slot = slots[0]


# --- the file's own pose -------------------------------------------------------------------

#: Custom property on the armature object: the file's own pose, ``{bone: {channel: [v]}}``,
#: written by :func:`restore_file_pose`. It remembers what a played action overwrote.
FILE_POSE = "fab_file_pose"
#: Pose-bone transform channels an action can key; reset to the file's pose between actions.
POSE_CHANNELS = ("location", "rotation_quaternion", "rotation_euler", "rotation_axis_angle",
                 "scale")


def action_fcurves(action):
    """Every F-curve of a (slotted) action: layers → strips → channelbags."""
    curves = []
    for layer in getattr(action, "layers", ()):
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", ()):
                curves.extend(bag.fcurves)
    return curves


def bone_channel(data_path):
    """``(bone name, channel)`` of a pose-bone transform data path, else ``(None, None)``."""
    prefix = 'pose.bones["'
    if not data_path.startswith(prefix):
        return None, None
    end = data_path.find('"]', len(prefix))
    if end < 0:
        return None, None
    channel = data_path[end + 3:]
    if channel not in POSE_CHANNELS:
        return None, None
    return data_path[len(prefix):end].replace('\\"', '"'), channel


def keyed_channels(action) -> set:
    """``{(bone, channel, index)}``: the pose-bone transform channels ``action`` keys."""
    return set(_keyed_curves(action))


def _keyed_curves(action) -> dict:
    """``{(bone, channel, index): fcurve}`` of the pose-bone transform channels ``action``
    keys (the first F-curve found for a channel)."""
    curves = {}
    for fcurve in action_fcurves(action) if action is not None else ():
        bone, channel = bone_channel(fcurve.data_path)
        if bone is not None:
            curves.setdefault((bone, channel, fcurve.array_index), fcurve)
    return curves


#: How far a keyed channel's value may be from the action's own value at the scene frame and
#: still count as the action's (values are stored as 32-bit floats).
HAND_EDIT_TOLERANCE = 1e-4


def _scene_times(armature) -> set:
    """The frames (with subframe) the armature's action may have been last evaluated at: those
    of every scene using it (an armature linked into several scenes is posed by whichever was
    evaluated last); empty if it is in none."""
    return {scene.frame_current + scene.frame_subframe
            for scene in getattr(armature, "users_scene", ())}


def file_pose(armature) -> dict:
    """The file's own pose: ``{bone: {channel: [values]}}`` for every pose bone.

    The current values, except where the action assigned to the armature (left by Preview
    Pose or a render) keys a channel and the channel still shows that action's value at the
    scene frame: that value is the action's, so the one remembered in :data:`FILE_POSE`
    counts (the current one if nothing is remembered). A keyed channel whose value differs
    from the action's in any index (judged per channel, so a quaternion is never mixed) was
    set by hand after the action played (the owner turning the tail while Preview Pose's
    action is assigned, #90): the current value counts. Reads only.
    """
    data = armature.animation_data
    keyed = _keyed_curves(data.action) if data is not None else {}
    times = _scene_times(armature) if keyed else set()
    stored = armature.get(FILE_POSE)
    stored = stored.to_dict() if hasattr(stored, "to_dict") else {}
    pose = {}
    for pose_bone in armature.pose.bones:
        saved = stored.get(pose_bone.name, {})
        channels = {}
        for channel in POSE_CHANNELS:
            values = [float(v) for v in getattr(pose_bone, channel)]
            remembered = saved.get(channel)
            if remembered is not None and len(remembered) == len(values):
                curves = {index: keyed.get((pose_bone.name, channel, index))
                          for index in range(len(values))}
                curves = {index: fcurve for index, fcurve in curves.items() if fcurve}
                if curves and not _hand_set(values, curves, times):
                    for index in curves:
                        values[index] = float(remembered[index])
            channels[channel] = values
        pose[pose_bone.name] = channels
    return pose


def _hand_set(values, curves, times) -> bool:
    """Whether a channel (all its array indices together, so a quaternion is never half the
    action's) differs from its action's value in some keyed index at every one of ``times``
    (none: never)."""
    return bool(times) and not any(
        all(abs(values[index] - fcurve.evaluate(time)) <=
            HAND_EDIT_TOLERANCE * max(1.0, abs(values[index]))
            for index, fcurve in curves.items())
        for time in times)


def remember_file_pose(armature) -> dict:
    """Store the file's own pose (:func:`file_pose`) on the armature (:data:`FILE_POSE`)
    without moving any bone, so a hand edit of a channel the assigned action keys is kept
    once that action plays again (a frame change, or loading the file). Returns it."""
    pose = file_pose(armature)
    armature[FILE_POSE] = pose
    return pose


def restore_file_pose(armature) -> dict:
    """Put every pose channel back to the file's own pose (:func:`file_pose`) and remember
    it on the armature (:data:`FILE_POSE`), so the next action plays from it: channels the
    next action doesn't key show the file's pose, whatever played before."""
    pose = remember_file_pose(armature)
    for pose_bone in armature.pose.bones:
        for channel, values in pose[pose_bone.name].items():
            setattr(pose_bone, channel, values)
    return pose
