# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check: clips from source rigs other than Mixamo (motion/retarget.py).

No Quaternius files: builds the same synthetic run and idle as ``retarget_check.py`` on two
other source rigs, exports them to FBX and imports the folder onto the same target rig.

- ``UAL_*``: Quaternius Universal Animation Library bone names (Unreal-style ``pelvis``,
  ``spine_01``-``03``, ``neck_01``, ``Head``, ``upperarm_l``, ``thigh_l``, ``ball_l``), a
  ``root`` bone that carries the travel (root motion), finger chains with ``*_04_leaf_*``
  tips and ``ball_leaf_*`` bones, A-pose arms, facing +X, 15 % larger than the Mixamo rig.
  Mapped by name (the ``unreal`` scheme).
- ``Shape_*``: bone names no scheme knows (``Joint00``...), facing -Y, T-pose, 10 %
  smaller. Mapped by skeleton shape (``detect.TOPOLOGY``).

Checks per source: an action per clip, the run in place, the hips bob at the target's
scale, planted feet that don't slide, hanging arms and straight legs in the idle.

Run: blender -b --factory-startup --python-exit-code 1 --python
tests/blender/retarget_sources_check.py (or with a Python that has the ``bpy`` module).
tests/test_blender.py runs it under pytest.
"""

import math
import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import retarget_check as base  # noqa: E402

ARM_ANGLE = 45.0  # UAL rest arms, degrees below horizontal

UAL_NAMES = {
    "Hips": "pelvis",
    "Spine": "spine_01",
    "Spine1": "spine_02",
    "Spine2": "spine_03",
    "Neck": "neck_01",
    "Head": "Head",
}
for _side, _s in (("Left", "l"), ("Right", "r")):
    UAL_NAMES.update(
        {
            f"{_side}Shoulder": f"clavicle_{_s}",
            f"{_side}Arm": f"upperarm_{_s}",
            f"{_side}ForeArm": f"lowerarm_{_s}",
            f"{_side}Hand": f"hand_{_s}",
            f"{_side}UpLeg": f"thigh_{_s}",
            f"{_side}Leg": f"calf_{_s}",
            f"{_side}Foot": f"foot_{_s}",
            f"{_side}ToeBase": f"ball_{_s}",
        }
    )


def ual_extra():
    """Finger chains (index, thumb) with leaf tips and ball leaves, unscaled metres."""
    extra = {}
    a = math.radians(ARM_ANGLE)
    for side, s in (("l", -1), ("r", 1)):
        direction = Vector((math.cos(a) * s, 0, -math.sin(a)))
        hand = Vector((0.17 * s, 0, 1.40)) + direction * 0.53
        for finger, offset in (("index", Vector()), ("thumb", Vector((0, 0.03, 0)))):
            parent = f"hand_{side}"
            for n in range(1, 5):
                name = f"{finger}_0{n}_leaf_{side}" if n == 4 else f"{finger}_0{n}_{side}"
                head = hand + offset + direction * (0.04 + 0.03 * n)
                extra[name] = (parent, tuple(head))
                parent = name
        extra[f"ball_leaf_{side}"] = (f"ball_{side}", (0.09 * s, 0.20, 0.01))
    return extra


UAL_SOURCE = base.SourceRig(
    UAL_NAMES,
    base.Axes((0, -1, 0), (1, 0, 0), (0, 0, 1)),  # faces +X
    scale=1.15,
    arm_angle=ARM_ANGLE,
    root="root",
    extra=ual_extra(),
)

SHAPE_SOURCE = base.SourceRig(
    {short: f"Joint{i:02d}" for i, short in enumerate(base.mixamo_joints())},
    base.SOURCE_AXES,
    scale=0.9,
)


def check_source_map(rig, expected):
    """The built source rig maps the way the import will map it."""
    from factorio_avatar_baker.contract import humanoid
    from factorio_avatar_baker.rig import detect

    bpy.ops.wm.read_homefile(use_empty=True)
    obj = base.build("source", base.source_joints(rig), rig.axes)
    source, mapping = detect.armature_map(obj)
    assert source == expected, (source, mapping)
    assert not humanoid.missing_required(mapping), mapping
    return mapping


def check_clips(target, rig, prefix):
    run = bpy.data.actions.get(f"mx_{prefix}Running")
    idle = bpy.data.actions.get(f"mx_{prefix}Idle")
    assert run is not None and idle is not None, list(bpy.data.actions)
    first, last = run.frame_range
    assert last - first == base.FRAMES, (first, last)

    # In place, bob at the target's scale: the clip's bob is the same in source leg lengths
    # whatever the source's size.
    scale = rig.leg_length / 0.82
    hips = []
    for frame in range(int(first), int(last) + 1):
        base.play(target, run, frame)
        hips.append(base.at(target, "Hips"))
    rest_hips = base.TARGET_AXES.character(target.data.bones["Hips"].head_local)
    horizontal = max(abs(h.y - hips[0].y) for h in hips) + max(abs(h.x) for h in hips)
    assert horizontal < 0.005, (prefix, horizontal)
    drops = [rest_hips.z - h.z for h in hips]
    assert abs(min(drops) - (base.DROP - base.BOB) * scale) < 0.003, (prefix, min(drops))
    assert abs(max(drops) - (base.DROP + base.BOB) * scale) < 0.003, (prefix, max(drops))

    drift = base.planted_drift(target, run, rig.leg_length)
    print(f"{prefix}: planted foot drift {drift * 1000:.1f} mm")
    assert drift < 0.025 * rig.leg_length, (prefix, drift)

    base.play(target, idle, idle.frame_range[0])
    for side, sign in (("Left", -1), ("Right", 1)):
        arm = base.at(target, f"{side}LowerArm") - base.at(target, f"{side}UpperArm")
        assert math.degrees(arm.angle(Vector((0, 0, -1)))) < 2, (prefix, side, arm)
        leg = base.at(target, f"{side}Foot") - base.at(target, f"{side}UpperLeg")
        assert math.degrees(leg.angle(Vector((0, 0, -1)))) < 2, (prefix, side, leg)
        assert sign * base.at(target, f"{side}Hand").x > 0, (prefix, side)


def main():
    package = base.load_package()
    from factorio_avatar_baker.motion.actions import Rig
    from factorio_avatar_baker.rig import detect

    package.register()
    work = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_sources_"))
    folder = work / "clips"
    folder.mkdir(parents=True, exist_ok=True)

    ual_map = check_source_map(UAL_SOURCE, "unreal")
    assert ual_map["hips"] == "pelvis" and ual_map["leftThumbMetacarpal"] == "thumb_01_l"
    assert "root" not in ual_map.values()
    assert not any("leaf" in name for name in ual_map.values()), ual_map
    shape_map = check_source_map(SHAPE_SOURCE, detect.TOPOLOGY)
    assert detect.detect_map(shape_map.values())[1] == {}  # no names to go by

    base.make_clips(folder, UAL_SOURCE, "UAL_", broken=False)
    base.make_clips(folder, SHAPE_SOURCE, "Shape_", broken=False)

    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    target = base.build("Avatar", base.target_joints(), base.TARGET_AXES, roll=0.7)
    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    rig = Rig(target)
    objects = set(bpy.data.objects)
    assert bpy.ops.factorio_avatar_baker.import_clips(directory=str(folder)) == {"FINISHED"}
    assert set(bpy.data.objects) == objects, set(bpy.data.objects) - objects
    names = {a.name for a in bpy.data.actions}
    assert names == {f"mx_{p}{n}" for p in ("UAL_", "Shape_") for n in ("Running", "Idle")}, names
    assert scene.objects.get("root") is None

    check_clips(target, rig, "UAL_")
    check_clips(target, rig, "Shape_")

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
