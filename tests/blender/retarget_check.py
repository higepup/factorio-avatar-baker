# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for clip import and retarget (motion/retarget.py, the import_clips operator).

No Mixamo files: builds a Mixamo-named source rig (T-pose, Z-up, facing -Y as the FBX
importer leaves Mixamo rigs) with a synthetic run that travels forward and keeps each foot
planted while it is on the ground, exports it to FBX (plus a standing idle and a broken
file), then imports the folder onto a target rig with another rest pose (A-pose arms, bent
knees, facing +Y, other proportions and bone rolls, Unity names, an unmapped tail).

Source rigs are described by ``SourceRig`` (names, facing, size, rest arms, root, extra
bones); ``retarget_sources_check.py`` reuses it for other rigs.

Checks: one ``mx_<file>`` action per clip, the run in place, planted feet that don't slide
(once the removed travel is added back, at the target's scale), hips motion scaled by leg
length, T-pose arms mapped onto A-pose arms, continuous quaternion signs, linear keys, the
import time per clip, nothing of the FBX left behind, a re-import that updates in place.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/retarget_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
"""

import importlib.util
import math
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "factorio_avatar_baker"
PREFIX = "mixamorig:"

# The run: one cycle of FRAMES frames, STRIDE metres forward, each foot on the ground for
# half the cycle.
FRAMES = 24
STRIDE = 1.0
DROP = 0.08  # hips lower than in the rest pose while running
BOB = 0.02
LIFT = 0.10  # foot height in the middle of a swing
CLIP_FPS = 30
MAX_SECONDS = 20.0


def load_package():
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


class Axes:
    """A rig's character axes (right, forward, up) in armature space."""

    def __init__(self, right, forward, up):
        self.right, self.forward, self.up = Vector(right), Vector(forward), Vector(up)

    def point(self, r, f, u):
        return self.right * r + self.forward * f + self.up * u

    def character(self, v):
        return Vector((v.dot(self.right), v.dot(self.forward), v.dot(self.up)))


SOURCE_AXES = Axes((-1, 0, 0), (0, -1, 0), (0, 0, 1))  # Mixamo in Blender: faces -Y
TARGET_AXES = Axes((1, 0, 0), (0, 1, 0), (0, 0, 1))  # faces +Y


def build(name, joints, axes, roll=0.0):
    """An armature from ``{bone: (parent, head in character metres)}``."""
    data = bpy.data.armatures.new(name)
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    children = {}
    for bone, (parent, _head) in joints.items():
        children.setdefault(parent, []).append(bone)
    for bone, (parent, head) in joints.items():
        edit = data.edit_bones.new(bone)
        edit.head = axes.point(*head)
        kids = children.get(bone)
        if kids:
            edit.tail = axes.point(*joints[kids[0]][1])
        else:
            edit.tail = edit.head + (edit.head - axes.point(*joints[parent][1])).normalized() * 0.05
        edit.roll = roll
    for bone, (parent, _head) in joints.items():
        if parent:
            data.edit_bones[bone].parent = data.edit_bones[parent]
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


class SourceRig:
    """How a synthetic source rig is built: bone names, facing, size, arm rest, extras.

    ``names`` maps the Mixamo short names below (``LeftUpLeg``) to the rig's bone names;
    a short name missing from it isn't built. ``scale`` multiplies every length, the run's
    included, so the clip is the same in leg lengths. ``arm_angle``: degrees below
    horizontal of the rest arms (0 = T-pose). ``root``: a bone at the origin above the
    hips that carries the horizontal travel (root motion), the hips keeping the bob.
    ``extra``: ``{bone: (parent, head in unscaled character metres)}``, never keyed.
    """

    def __init__(self, names, axes, scale=1.0, arm_angle=0.0, root=None, extra=None):
        self.names, self.axes, self.scale = dict(names), axes, scale
        self.arm_angle, self.root, self.extra = arm_angle, root, dict(extra or {})

    def __getitem__(self, short):
        return self.names[short]


def mixamo_joints():
    """Mixamo short names, T-pose. Thigh 0.40, shin 0.42: leg length 0.82."""
    j = {
        "Hips": (None, (0, 0, 0.95)),
        "Spine": ("Hips", (0, 0, 1.05)),
        "Spine1": ("Spine", (0, 0, 1.15)),
        "Spine2": ("Spine1", (0, 0, 1.27)),
        "Neck": ("Spine2", (0, 0, 1.45)),
        "Head": ("Neck", (0, 0, 1.52)),
        "HeadTop_End": ("Head", (0, 0, 1.70)),
    }
    for side, s in (("Left", -1), ("Right", 1)):
        j.update(
            {
                f"{side}Shoulder": ("Spine2", (0.05 * s, 0, 1.40)),
                f"{side}Arm": (f"{side}Shoulder", (0.17 * s, 0, 1.40)),
                f"{side}ForeArm": (f"{side}Arm", (0.45 * s, 0, 1.40)),
                f"{side}Hand": (f"{side}ForeArm", (0.70 * s, 0, 1.40)),
                f"{side}UpLeg": ("Hips", (0.09 * s, 0, 0.90)),
                f"{side}Leg": (f"{side}UpLeg", (0.09 * s, 0, 0.50)),
                f"{side}Foot": (f"{side}Leg", (0.09 * s, 0, 0.08)),
                f"{side}ToeBase": (f"{side}Foot", (0.09 * s, 0.13, 0.01)),
            }
        )
    return j


MIXAMO_SOURCE = SourceRig({short: PREFIX + short for short in mixamo_joints()}, SOURCE_AXES)


def source_joints(rig=MIXAMO_SOURCE):
    """``{bone: (parent, head in character metres)}`` of a source rig."""
    j = mixamo_joints()
    a = math.radians(rig.arm_angle)
    for side, s in (("Left", -1), ("Right", 1)):  # turn the arms down by arm_angle
        shoulder = Vector(j[f"{side}Arm"][1])
        for short, length in ((f"{side}ForeArm", 0.28), (f"{side}Hand", 0.53)):
            head = shoulder + Vector((math.cos(a) * s, 0, -math.sin(a))) * length
            j[short] = (j[short][0], tuple(head))
    joints = {}
    if rig.root:
        joints[rig.root] = (None, (0, 0, 0))
    for short, (parent, head) in j.items():
        if short not in rig.names:
            continue
        parent = rig[parent] if parent else rig.root
        joints[rig[short]] = (parent, tuple(x * rig.scale for x in head))
    for bone, (parent, head) in rig.extra.items():
        joints[bone] = (parent, tuple(x * rig.scale for x in head))
    return joints


def target_joints(thigh=0.45, shin=0.42):
    """Unity names, A-pose arms, knees bent forward 4 cm, taller than the source, hips
    higher above the hip joints. The default thigh/shin ratio differs from the source's."""
    knee_forward = 0.04
    knee = 0.92 - math.sqrt(thigh**2 - knee_forward**2)
    ankle = knee - math.sqrt(shin**2 - knee_forward**2)
    j = {
        "Hips": (None, (0, 0.0, 1.00)),
        "Spine": ("Hips", (0, 0, 1.12)),
        "Chest": ("Spine", (0, 0, 1.25)),
        "Neck": ("Chest", (0, 0, 1.50)),
        "Head": ("Neck", (0, 0, 1.58)),
        "HeadEnd": ("Head", (0, 0, 1.78)),
        "Tail": ("Hips", (0, -0.12, 0.98)),
    }
    for side, s in (("Left", -1), ("Right", 1)):
        a = math.radians(40)  # arms 40° below horizontal
        shoulder = Vector((0.18 * s, 0, 1.44))
        elbow = shoulder + Vector((math.cos(a) * s, 0, -math.sin(a))) * 0.27
        wrist = elbow + Vector((math.cos(a) * s, 0, -math.sin(a))) * 0.25
        j.update(
            {
                f"{side}Shoulder": ("Chest", (0.04 * s, 0, 1.44)),
                f"{side}UpperArm": (f"{side}Shoulder", tuple(shoulder)),
                f"{side}LowerArm": (f"{side}UpperArm", tuple(elbow)),
                f"{side}Hand": (f"{side}LowerArm", tuple(wrist)),
                f"{side}UpperLeg": ("Hips", (0.11 * s, 0, 0.92)),
                f"{side}LowerLeg": (f"{side}UpperLeg", (0.11 * s, knee_forward, knee)),
                f"{side}Foot": (f"{side}LowerLeg", (0.11 * s, 0, ankle)),
                f"{side}Toes": (f"{side}Foot", (0.11 * s, 0.14, 0.01)),
            }
        )
    return j


# --- the synthetic run -----------------------------------------------------------------------


def smooth(x):
    return x * x * (3 - 2 * x)


def foot_target(p, phase):
    """Ankle (forward, height above rest) of a foot at cycle phase ``p`` (0..1) for a foot
    whose stance starts at ``phase``. Returns (forward, lift, planted)."""
    q = (p - phase) % 1.0
    stance_at = STRIDE / 4 + STRIDE * phase  # forward position while planted
    cycles = math.floor(p - phase)  # earlier cycles: one stride each
    if q < 0.5:
        return stance_at + STRIDE * cycles, 0.0, True
    s = (q - 0.5) / 0.5
    return stance_at + STRIDE * (cycles + smooth(s)), LIFT * math.sin(math.pi * s), False


def hips_position(p, run):
    if not run:
        return 0.0, 0.0
    return STRIDE * p, -DROP + BOB * math.cos(4 * math.pi * p)


def two_bone(hip, ankle, a, b, forward):
    """Knee position for a thigh ``a`` and shin ``b`` from ``hip`` to ``ankle``, bending
    towards ``forward``."""
    d = ankle - hip
    length = min(d.length, a + b - 1e-6)
    axis = d.normalized()
    cos_alpha = (a * a + length * length - b * b) / (2 * a * length)
    alpha = math.acos(max(-1.0, min(1.0, cos_alpha)))
    bend = (forward - axis * forward.dot(axis)).normalized()
    return hip + axis * (a * math.cos(alpha)) + bend * (a * math.sin(alpha))


def key_source(obj, run, rig=MIXAMO_SOURCE):
    """Key the source rig: hips travel (run) or stand still (idle), legs planted by IK,
    arms hanging down and swinging (from the rest arms)."""
    axes, k = rig.axes, rig.scale
    bones = obj.data.bones
    rest = {b.name: b.matrix_local.copy() for b in bones}
    short_of = {name: short for short, name in rig.names.items()}
    up = axes.up
    for frame in range(1, FRAMES + 2):
        p = (frame - 1) / FRAMES
        forward, drop = hips_position(p, run)
        travel, bob = axes.forward * forward * k, up * drop * k
        if rig.root:
            moves = {rig.root: travel, rig["Hips"]: bob}
        else:
            moves = {rig["Hips"]: travel + bob}
        targets = {}  # short name -> world rotation delta
        for side, phase in (("Left", 0.0), ("Right", 0.5)):
            hip = rest[rig[f"{side}UpLeg"]].translation + travel + bob
            if run:
                f, lift, _planted = foot_target(p, phase)
            else:
                f, lift = 0.0, 0.0
            ankle = rest[rig[f"{side}Foot"]].translation + (axes.forward * f + up * lift) * k
            knee = two_bone(hip, ankle, 0.40 * k, 0.42 * k, axes.forward)
            down = -up
            targets[f"{side}UpLeg"] = down.rotation_difference(knee - hip)
            targets[f"{side}Leg"] = down.rotation_difference(ankle - knee)
            swing = math.radians(30) * math.sin(2 * math.pi * (p + phase)) if run else 0.0
            arm = Matrix.Rotation(swing, 3, axes.right) @ (-up)  # hanging, swung
            out_dir = (
                rest[rig[f"{side}ForeArm"]].translation - rest[rig[f"{side}Arm"]].translation
            ).normalized()  # the rest arm's direction
            targets[f"{side}Arm"] = out_dir.rotation_difference(arm)
            targets[f"{side}ForeArm"] = out_dir.rotation_difference(arm)
            targets[f"{side}Hand"] = out_dir.rotation_difference(arm)
        posed, deltas = {}, {}
        for bone in obj.data.bones:  # parents come first
            name = bone.name
            if bone.parent is None:
                chain = rest[name].copy()
            else:
                parent = bone.parent.name
                chain = posed[parent] @ rest[parent].inverted() @ rest[name]
            position = chain.translation + moves.get(name, Vector())
            if name in rig.extra:  # fingers and leaf bones turn with their parent
                delta = deltas[bone.parent.name]
            else:
                delta = targets.get(short_of.get(name), Quaternion())
            deltas[name] = delta
            rotation = delta @ rest[name].to_quaternion()
            matrix = Matrix.Translation(position) @ rotation.to_matrix().to_4x4()
            posed[name] = matrix
            pose_bone = obj.pose.bones[name]
            pose_bone.matrix_basis = chain.inverted() @ matrix
            pose_bone.keyframe_insert("rotation_quaternion", frame=frame)
            if name in moves:
                pose_bone.keyframe_insert("location", frame=frame)


def skin(obj):
    """A mesh skinned to every bone (one vertex each), so the FBX file carries a bind pose
    and the importer takes the T-pose as rest, as with Mixamo's "With Skin" downloads."""
    bones = obj.data.bones
    mesh = bpy.data.meshes.new("Skin")
    mesh.from_pydata([tuple(b.head_local) for b in bones], [], [])
    body = bpy.data.objects.new("Skin", mesh)
    bpy.context.scene.collection.objects.link(body)
    body.parent = obj
    body.modifiers.new("Armature", "ARMATURE").object = obj
    for index, bone in enumerate(bones):
        body.vertex_groups.new(name=bone.name).add([index], 1.0, "REPLACE")


def export_clip(obj, action, path):
    obj.animation_data.action = action
    if obj.animation_data.action_slot is None:
        obj.animation_data.action_slot = obj.animation_data.action_suitable_slots[0]
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, FRAMES + 1
    scene.render.fps = CLIP_FPS
    for other in bpy.data.objects:
        other.select_set(other == obj or other.parent == obj)
    bpy.context.view_layer.objects.active = obj
    result = bpy.ops.export_scene.fbx(
        filepath=str(path),
        use_selection=True,
        object_types={"ARMATURE", "MESH"},
        add_leaf_bones=False,
        bake_anim=True,
        bake_anim_use_all_actions=False,
        bake_anim_use_nla_strips=False,
        bake_anim_simplify_factor=0.0,
    )
    assert result == {"FINISHED"}, result


def make_clips(folder, rig=MIXAMO_SOURCE, prefix="", broken=True):
    """Export ``<prefix>Running.fbx`` and ``<prefix>Idle.fbx`` from a fresh file."""
    bpy.ops.wm.read_homefile(use_empty=True)
    source = build("source", source_joints(rig), rig.axes)
    skin(source)
    source.animation_data_create()
    actions = {}
    for name, run in (("Running", True), ("Idle", False)):
        action = bpy.data.actions.new(name)
        source.animation_data.action = action
        source.animation_data.action_slot = None
        key_source(source, run, rig)
        actions[name] = action
    for name, action in actions.items():
        export_clip(source, action, folder / f"{prefix}{name}.fbx")
    if broken:
        (folder / "Broken.fbx").write_bytes(b"not an fbx file")
        (folder / "notes.txt").write_text("not a clip")


# --- checks ------------------------------------------------------------------------------------


def play(obj, action, frame):
    from factorio_avatar_baker.motion.actions import assign_action

    assign_action(obj, action)
    whole = math.floor(frame)
    bpy.context.scene.frame_set(whole, subframe=frame - whole)


def at(obj, bone):
    return TARGET_AXES.character(obj.pose.bones[bone].head)


def tail_dir(obj, bone):
    pb = obj.pose.bones[bone]
    return TARGET_AXES.character(pb.tail - pb.head).normalized()


def planted_drift(obj, action, leg_length):
    """How far a foot moves while it's planted in the clip, once the removed travel (at the
    rig's scale) is added back: the largest spread on any axis, in metres."""
    first, _last = action.frame_range
    speed = STRIDE * leg_length / 0.82 / FRAMES  # removed travel per frame
    worst = 0.0
    for side, phase in (("Left", 0.0), ("Right", 0.5)):
        planted = []
        for frame in range(int(first), int(first) + FRAMES):
            p = (frame - first) / FRAMES
            if phase <= p < phase + 0.5:  # one stance: planted in the clip
                play(obj, action, frame)
                planted.append(at(obj, f"{side}Foot") + Vector((0, speed * (frame - first), 0)))
        assert len(planted) == FRAMES // 2, (side, len(planted))
        for axis in range(3):
            spread = max(g[axis] for g in planted) - min(g[axis] for g in planted)
            worst = max(worst, spread)
    return worst


def main():
    package = load_package()
    from factorio_avatar_baker.motion import retarget
    from factorio_avatar_baker.motion.actions import Rig
    from factorio_avatar_baker.motion.props import SCENE_ACTIONS
    from factorio_avatar_baker.rig import detect

    package.register()
    work = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_retarget_"))
    folder = work / "clips"
    folder.mkdir(parents=True, exist_ok=True)
    make_clips(folder)

    # The avatar file: no source rig in it.
    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = 60
    scene.frame_start, scene.frame_end = 5, 50
    target = build("Avatar", target_joints(), TARGET_AXES, roll=0.7)
    body = bpy.data.objects.new("Body", bpy.data.meshes.new("Body"))
    scene.collection.objects.link(body)
    body.modifiers.new("Armature", "ARMATURE").object = target
    tail = target.pose.bones["Tail"]
    tail.rotation_mode = "XYZ"
    tail.rotation_euler = (0.3, 0.0, 0.2)
    own_tail = tail.matrix_basis.copy()
    target.pose.bones["Head"].rotation_mode = "XYZ"  # Euler keys too

    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    rig = Rig(target)
    objects = set(bpy.data.objects)
    counts = {kind: len(getattr(bpy.data, kind)) for kind in ("armatures", "meshes", "collections")}

    start = time.perf_counter()
    result = bpy.ops.factorio_avatar_baker.import_clips(directory=str(folder))
    elapsed = time.perf_counter() - start
    assert result == {"FINISHED"}, result

    # One mx_<file> action per clip; the broken file is skipped; nothing imported is left.
    run = bpy.data.actions.get("mx_Running")
    idle = bpy.data.actions.get("mx_Idle")
    assert run is not None and idle is not None, list(bpy.data.actions)
    assert "mx_Broken" not in bpy.data.actions
    assert set(bpy.data.objects) == objects, set(bpy.data.objects) - objects
    for kind, count in counts.items():
        assert len(getattr(bpy.data, kind)) == count, kind
    assert {a.name for a in bpy.data.actions} == {"mx_Running", "mx_Idle"}, list(bpy.data.actions)
    assert scene.render.fps == 60 and (scene.frame_start, scene.frame_end) == (5, 50)
    assert bpy.context.view_layer.objects.active == target

    # Time per clip (two clips and a broken file in that call).
    per_clip = elapsed / 2
    assert per_clip < MAX_SECONDS, per_clip
    start = time.perf_counter()
    again = retarget.import_clip(target, folder / "Running.fbx")
    single = time.perf_counter() - start
    assert single < MAX_SECONDS, single
    assert again == run  # re-import updates in place
    print(f"import time per clip: {per_clip:.2f} s (operator), {single:.2f} s (one run clip)")

    # Layered action, one slot, linear keys, continuous quaternion signs, tail not keyed.
    assert run.is_action_layered and len(run.slots) == 1 and len(run.layers) == 1
    assert run.use_fake_user and run.get(retarget.CLIP_KEY) == "Running"
    bag = run.layers[0].strips[0].channelbag(run.slots[0])
    paths = {fc.data_path for fc in bag.fcurves}
    assert not any('"Tail"' in p for p in paths), paths
    assert any('"Head"].rotation_euler' in p for p in paths), paths
    quats = {}
    for fc in bag.fcurves:
        assert all(k.interpolation == "LINEAR" for k in fc.keyframe_points), fc.data_path
        if fc.data_path.endswith("rotation_quaternion"):
            quats.setdefault(fc.data_path, [None] * 4)[fc.array_index] = fc
    assert quats
    for path, curves in quats.items():
        keys = [
            [c.keyframe_points[i].co[1] for c in curves]
            for i in range(len(curves[0].keyframe_points))
        ]
        for a, b in zip(keys, keys[1:], strict=False):
            assert sum(x * y for x, y in zip(a, b, strict=True)) >= 0, path
    first, last = run.frame_range
    assert len(curves[0].keyframe_points) == FRAMES + 1, len(curves[0].keyframe_points)

    # In place: the hips don't travel; they bob by the clip's bob at the target's scale.
    scale = rig.leg_length / 0.82
    hips = []
    for frame in range(int(first), int(last) + 1):
        play(target, run, frame)
        hips.append(at(target, "Hips"))
    rest_hips = TARGET_AXES.character(target.data.bones["Hips"].head_local)
    horizontal = max(abs(h.y - hips[0].y) for h in hips) + max(abs(h.x) for h in hips)
    assert horizontal < 0.005, horizontal
    drops = [rest_hips.z - h.z for h in hips]
    assert abs(min(drops) - (DROP - BOB) * scale) < 0.003, (min(drops), scale)
    assert abs(max(drops) - (DROP + BOB) * scale) < 0.003, (max(drops), scale)

    # Feet: a thigh/shin ratio other than the clip's moves the planted foot a little
    # (rotations are copied, lengths are not); measured 14 mm on a 0.87 m leg.
    drift = planted_drift(target, run, rig.leg_length)
    print(f"planted foot drift: {drift * 1000:.1f} mm (leg length {rig.leg_length:.3f} m)")
    assert drift < 0.025 * rig.leg_length, drift

    # Arms: T-pose source arms hanging down → the target's A-pose arms hang down too.
    play(target, idle, idle.frame_range[0])
    for side, sign in (("Left", -1), ("Right", 1)):
        arm = at(target, f"{side}LowerArm") - at(target, f"{side}UpperArm")
        assert math.degrees(arm.angle(Vector((0, 0, -1)))) < 2, (side, arm)
        leg = at(target, f"{side}Foot") - at(target, f"{side}UpperLeg")
        assert math.degrees(leg.angle(Vector((0, 0, -1)))) < 2, (side, leg)
        assert sign * at(target, f"{side}Hand").x > 0
    for row_a, row_b in zip(tail.matrix_basis, own_tail, strict=True):
        assert (Vector(row_a) - Vector(row_b)).length < 1e-6  # unmapped: own pose

    # The user's pick survives a re-import.
    getattr(scene, SCENE_ACTIONS).running = run
    assert bpy.ops.factorio_avatar_baker.import_clips(directory=str(folder)) == {"FINISHED"}
    assert getattr(scene, SCENE_ACTIONS).running == run
    assert bpy.data.actions.get("mx_Running") == run and len(bpy.data.actions) == 2

    # Same thigh/shin ratio as the clip (other size, rest pose, facing, rolls): the planted
    # foot doesn't move at all.
    twin = build("Twin", target_joints(0.40 * 1.1, 0.42 * 1.1), TARGET_AXES, roll=-0.4)
    twin.location.x = 3.0
    detect.apply_detected_map(twin)
    twin_run = retarget.import_clip(twin, folder / "Running.fbx")
    assert twin_run not in (run, idle) and twin_run.get(retarget.CLIP_ARMATURE) == "Twin"
    drift = planted_drift(twin, twin_run, Rig(twin).leg_length)
    print(f"planted foot drift, same leg ratio: {drift * 1000:.3f} mm")
    assert drift < 0.001, drift
    assert retarget.find_clip_action(target, "Running") == run

    # No clips in the folder, or not a folder: cancelled with an error.
    empty = work / "empty"
    empty.mkdir(exist_ok=True)
    for directory in (empty, work / "missing"):
        try:
            result = bpy.ops.factorio_avatar_baker.import_clips(directory=str(directory))
        except RuntimeError:  # an operator called from Python raises on an error report
            result = {"CANCELLED"}
        assert result == {"CANCELLED"}, directory

    package.unregister()
    print("ALL CHECKS PASSED", bpy.app.version_string)


if __name__ == "__main__":
    # os._exit: the PyPI bpy module can hang at interpreter exit.
    try:
        main()
    except BaseException:
        traceback.print_exc()
        code = 1
    else:
        code = 0
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
