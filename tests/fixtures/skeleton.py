# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic humanoid skeletons with random bone names, for the topology tests. No bpy.

:func:`build` returns ``(bones, expected)``: bones as ``(name, parent, head, tail, deform)``
tuples in shuffled order, in armature space (metres), and the humanoid map the topology
fallback should find. The canonical rig is Z up, faces -Y, the character's left is +X;
``facing`` turns it (``"+Y"``: 180° about Z, ``"y_up"``: the FBX Y-up frame, facing +Z).

Used by tests/test_topology.py and tests/blender/topology_check.py.
"""

import math
import random

_FINGERS = ("Index", "Middle", "Ring", "Little")


def _transform(facing):
    if facing == "-Y":
        return lambda p: p
    if facing == "+Y":
        return lambda p: (-p[0], -p[1], p[2])
    if facing == "y_up":  # rotate -90° about X: Z up -> Y up, front -Y -> +Z
        return lambda p: (p[0], p[2], -p[1])
    raise ValueError(facing)


def build(
    seed=0,
    facing="-Y",
    arms="T",
    digitigrade=False,
    fingers=True,
    shoulders=True,
    neck=True,
    extras=True,
    split_pelvis=False,
):
    """A humanoid skeleton. ``arms``: ``"T"`` or ``"A"`` pose. ``extras`` adds a root,
    non-deform IK bones, end bones, a twist leaf, breasts, a skirt, a tail, hair and eyes.
    ``split_pelvis``: legs under a lower-body bone beside the spine (MMD style)."""
    rng = random.Random(seed)
    used = set()

    def name():
        while True:
            value = "".join(rng.choice("abcdefghjkmnpqrstuvwxyz0123456789") for _ in range(8))
            if value not in used:
                used.add(value)
                return value

    bones = []  # (name, parent, head, tail, deform)
    expected = {}

    def add(parent, head, tail, bone=None, deform=True):
        bone_name = name()
        bones.append((bone_name, parent, head, tail, deform))
        if bone:
            expected[bone] = bone_name
        return bone_name

    root = add(None, (0, 0, 0), (0, 0.1, 0)) if extras else None
    hips = add(root, (0, 0, 1.0), (0, 0, 1.1), "hips")
    spine = add(hips, (0, 0, 1.1), (0, 0, 1.2), "spine")
    chest = add(spine, (0, 0, 1.2), (0, 0, 1.32), "chest")
    top = add(chest, (0, 0, 1.32), (0, 0, 1.45), "upperChest")
    if neck:
        head_parent = add(top, (0, 0, 1.45), (0, -0.01, 1.55), "neck")
        head_base = (0, -0.01, 1.55)
    else:
        head_parent, head_base = top, (0, 0, 1.45)
    head = add(head_parent, head_base, (0, -0.01, 1.75), "head")
    if extras:
        add(head, (0, -0.01, 1.75), (0, -0.01, 1.85))  # head end
        hair = add(head, (0, 0.06, 1.72), (0, 0.12, 1.6))
        hair = add(hair, (0, 0.12, 1.6), (0, 0.14, 1.45))
        add(hair, (0, 0.14, 1.45), (0, 0.15, 1.3))
    lower_body = add(hips, (0, 0, 1.0), (0, 0, 0.9)) if split_pelvis else hips

    for side, sign in (("left", 1), ("right", -1)):
        if extras:
            add(head, (sign * 0.03, -0.09, 1.65), (sign * 0.03, -0.11, 1.65), side + "Eye")
            breast = add(chest, (sign * 0.08, -0.08, 1.3), (sign * 0.08, -0.14, 1.28))
            add(breast, (sign * 0.08, -0.14, 1.28), (sign * 0.08, -0.16, 1.27))
            skirt = hips
            for z in (0.98, 0.85, 0.72):
                skirt = add(skirt, (sign * 0.14, -0.06, z), (sign * 0.16, -0.07, z - 0.13))

        # Arm in the XZ plane from the shoulder joint; A-pose turns it 40° down.
        angle = math.radians(40 if arms == "A" else 0)

        def arm_point(distance, forward=0.0, drop=0.0, _sign=sign, _angle=angle):
            x = 0.15 + distance * math.cos(_angle) + drop * math.sin(_angle)
            z = 1.42 - distance * math.sin(_angle) + drop * math.cos(_angle)
            return (_sign * x, forward, z)

        parent = top
        if shoulders:
            parent = add(top, (sign * 0.03, 0, 1.42), arm_point(0), side + "Shoulder")
        upper = add(parent, arm_point(0), arm_point(0.27), side + "UpperArm")
        if extras:
            add(upper, arm_point(0.13), arm_point(0.2))  # twist leaf
        lower = add(upper, arm_point(0.27), arm_point(0.52), side + "LowerArm")
        hand = add(lower, arm_point(0.52), arm_point(0.6), side + "Hand")
        if fingers:
            thumb = [arm_point(0.54, -0.03, -0.01), arm_point(0.57, -0.06, -0.01)]
            thumb += [arm_point(0.6, -0.08, -0.01), arm_point(0.62, -0.09, -0.01)]
            parent_bone = hand
            for index, joint in enumerate(("Metacarpal", "Proximal", "Distal")):
                parent_bone = add(
                    parent_bone, thumb[index], thumb[index + 1], f"{side}Thumb{joint}"
                )
            for finger, forward in zip(_FINGERS, (-0.03, -0.01, 0.01, 0.03), strict=True):
                parent_bone = hand
                for index, joint in enumerate(("Proximal", "Intermediate", "Distal")):
                    parent_bone = add(
                        parent_bone,
                        arm_point(0.6 + 0.03 * index, forward),
                        arm_point(0.63 + 0.03 * index, forward),
                        f"{side}{finger}{joint}",
                    )
                if extras:
                    add(parent_bone, arm_point(0.69, forward), arm_point(0.71, forward))
        elif extras:
            add(hand, arm_point(0.6), arm_point(0.66))  # hand end

        x = sign * 0.09
        if digitigrade:
            joints = [(x, 0, 0.98), (x, -0.12, 0.65), (x, 0.08, 0.33), (x, 0.0, 0.06)]
            joints += [(x, -0.1, 0.02), (x, -0.16, 0.02)]
            parts = ("UpperLeg", "LowerLeg", None, "Foot", "Toes")
        else:
            joints = [(x, 0, 0.98), (x, -0.01, 0.53), (x, 0, 0.09), (x, -0.12, 0.02)]
            joints += [(x, -0.18, 0.02)]
            parts = ("UpperLeg", "LowerLeg", "Foot", "Toes")
        parent = lower_body
        for index, part in enumerate(parts):
            parent = add(parent, joints[index], joints[index + 1], part and side + part)
        if extras:
            end = joints[-1]
            add(parent, end, (end[0], end[1] - 0.04, end[2]))  # toe end
            add(root, (x, -0.1, 0.0), (x, -0.1, 0.1), deform=False)  # IK target

    if extras:
        tail = add(hips, (0, 0.1, 0.95), (0, 0.25, 0.85))
        add(tail, (0, 0.25, 0.85), (0, 0.4, 0.7))

    turn = _transform(facing)
    bones = [(n, p, turn(h), turn(t), d) for n, p, h, t, d in bones]
    rng.shuffle(bones)
    return bones, expected
