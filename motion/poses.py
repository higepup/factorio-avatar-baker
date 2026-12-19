# SPDX-License-Identifier: GPL-3.0-or-later
"""Built-in procedural poses, one per contract animation, in humanoid terms. No bpy.

A pose says how each humanoid bone (``contract/humanoid.py``) turns, never which armature
bone that is; ``motion/actions.py`` turns it into a Blender action for a mapped armature.

Axes are the character's own: ``x`` = its right, ``y`` = forward, ``z`` = up (right-handed).
Every bone's rotation is a rotation about those axes, applied in its parent's posed frame:
the world rotation of a bone is ``world(parent) @ local(bone)`` down the humanoid tree
(:func:`world_rotations`). The zero pose is the **reference pose**: standing upright, arms
and legs hanging straight down, every other bone as in the rig's rest pose. So:

- ``pitch`` (about x): positive swings a hanging limb forward (and leans the spine back);
- ``out``: moves a hanging limb away from the body (sideways), negative towards it;
- ``yaw`` (about z): positive turns the front to the character's left, seen from above.

The hips also move: an offset in character axes, in units of the rig's leg length.

A built-in pose is a function of the phase ``t`` (0..1 over the action). Loops end where
they start; take-off ends in the hover pose, landing starts in it and ends in the gun idle.
Mining strikes the ground at the contract's particle frames.

Quaternions are plain ``(w, x, y, z)`` tuples.
"""

import math
from dataclasses import dataclass, field
from types import MappingProxyType

from ..contract import animations as contract
from ..contract import humanoid

# --- quaternions ------------------------------------------------------------------------

IDENTITY = (1.0, 0.0, 0.0, 0.0)
_AXES = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}


def qmul(a, b):
    """``a @ b``: rotate by ``b`` first, then by ``a``."""
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    )


def axis_angle(axis, degrees):
    """Rotation by ``degrees`` about ``axis`` (``"x"``, ``"y"``, ``"z"`` or a unit vector)."""
    x, y, z = _AXES[axis] if isinstance(axis, str) else axis
    half = math.radians(degrees) / 2
    s = math.sin(half)
    return (math.cos(half), x * s, y * s, z * s)


def rotate(q, v):
    """Vector ``v`` rotated by quaternion ``q``."""
    w, x, y, z = qmul(qmul(q, (0.0, *v)), (q[0], -q[1], -q[2], -q[3]))
    return (x, y, z)


def slerp(a, b, t):
    """Shortest-path interpolation from ``a`` (t=0) to ``b`` (t=1)."""
    dot = sum(p * q for p, q in zip(a, b, strict=True))
    if dot < 0:
        b, dot = tuple(-q for q in b), -dot
    if dot > 0.9995:
        q = tuple(p + (r - p) * t for p, r in zip(a, b, strict=True))
    else:
        angle = math.acos(dot)
        sa = math.sin(angle)
        wa, wb = math.sin((1 - t) * angle) / sa, math.sin(t * angle) / sa
        q = tuple(wa * p + wb * r for p, r in zip(a, b, strict=True))
    norm = math.sqrt(sum(c * c for c in q))
    return tuple(c / norm for c in q)


def same_rotation(a, b, tolerance=1e-6):
    """True if ``a`` and ``b`` are the same rotation (``q`` and ``-q`` are)."""
    return 1.0 - abs(sum(p * q for p, q in zip(a, b, strict=True))) < tolerance


# --- poses ------------------------------------------------------------------------------


def side_sign(bone):
    """+1 for a left bone, -1 for a right one: ``out`` is a turn about y with this sign."""
    return -1.0 if humanoid.side(bone) == humanoid.RIGHT_PREFIX else 1.0


def rot(bone, pitch=0.0, out=0.0, yaw=0.0):
    """A bone's local rotation: ``out`` first, then ``pitch``, then ``yaw`` (degrees).

    ``out`` on a centre bone tilts it to the character's right.
    """
    q = axis_angle("y", out * side_sign(bone)) if out else IDENTITY
    if pitch:
        q = qmul(axis_angle("x", pitch), q)
    if yaw:
        q = qmul(axis_angle("z", yaw), q)
    return q


@dataclass(frozen=True)
class Pose:
    """Local rotations per humanoid bone (missing = none) and the hips offset."""

    rotations: MappingProxyType = field(default_factory=lambda: MappingProxyType({}))
    #: Hips offset in character axes, in leg lengths.
    offset: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def rotation(self, bone):
        return self.rotations.get(bone, IDENTITY)


def pose(offset=(0.0, 0.0, 0.0), **bones):
    """``pose(offset=(0, 0, -0.1), leftUpperLeg=dict(pitch=20), ...)``."""
    unknown = set(bones) - set(humanoid.BONES)
    if unknown:
        raise KeyError(f"not humanoid bones: {sorted(unknown)}")
    rotations = {bone: rot(bone, **angles) for bone, angles in bones.items()}
    return Pose(MappingProxyType(rotations), tuple(float(c) for c in offset))


def merge(*poses):
    """One pose from several: later poses add their rotations (after earlier ones, in the
    same local frame) and their hips offsets."""
    rotations, offset = {}, (0.0, 0.0, 0.0)
    for p in poses:
        for bone, q in p.rotations.items():
            rotations[bone] = qmul(rotations.get(bone, IDENTITY), q)
        offset = tuple(a + b for a, b in zip(offset, p.offset, strict=True))
    return Pose(MappingProxyType(rotations), offset)


def blend(a, b, t):
    """Pose between ``a`` (t=0) and ``b`` (t=1)."""
    bones = set(a.rotations) | set(b.rotations)
    rotations = {bone: slerp(a.rotation(bone), b.rotation(bone), t) for bone in bones}
    offset = tuple(p + (q - p) * t for p, q in zip(a.offset, b.offset, strict=True))
    return Pose(MappingProxyType(rotations), offset)


def smoothstep(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def keyed(t, keys):
    """Pose at ``t`` on a timeline ``[(t0, pose0), (t1, pose1), ...]`` (t ascending)."""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, p0), (t1, p1) in zip(keys, keys[1:], strict=False):
        if t <= t1:
            return blend(p0, p1, smoothstep((t - t0) / (t1 - t0)))
    return keys[-1][1]


def world_rotations(p):
    """``{humanoid bone: world rotation}`` for every humanoid bone, in character axes.

    Uses the spec parents, so a rotation given to a bone the rig lacks (e.g. ``chest``)
    still reaches its children.
    """
    world = {}
    for bone in humanoid.BONES:
        parent = humanoid.PARENT[bone]
        local = p.rotation(bone)
        world[bone] = qmul(world[parent], local) if parent else local
    return world


# --- the poses -----------------------------------------------------------------------

_TAU = 2 * math.pi
#: Hips height of the hover pose, in leg lengths.
HOVER_LIFT = 0.6


def _legs(upper, lower, foot, out=0.0, side=None):
    sides = (side,) if side else (humanoid.LEFT_PREFIX, humanoid.RIGHT_PREFIX)
    bones = {}
    for s in sides:
        bones[s + "UpperLeg"] = dict(pitch=upper, out=out)
        bones[s + "LowerLeg"] = dict(pitch=lower)
        bones[s + "Foot"] = dict(pitch=foot)
    return bones


def _stand(bend=2.0, out=2.0):
    """Legs nearly straight, knees soft, feet flat."""
    return pose(**_legs(bend, -2 * bend, bend, out=out))


def _relaxed_arms(out=8.0, elbow=10.0):
    return pose(
        leftUpperArm=dict(out=out),
        rightUpperArm=dict(out=out),
        leftLowerArm=dict(pitch=elbow),
        rightLowerArm=dict(pitch=elbow),
    )


#: How the built-in gun animations hold the gun (a panel choice; pistol is the default).
PISTOL = "pistol"
RIFLE = "rifle"
HOLDS = (PISTOL, RIFLE)
DEFAULT_HOLD = PISTOL

_PISTOL_ARMS = pose(
    rightUpperArm=dict(pitch=55, out=-8),
    rightLowerArm=dict(pitch=35),
    leftUpperArm=dict(out=8),
    leftLowerArm=dict(pitch=10),
)
#: Two-handed hold, tuned on the headless test rig (tests/blender/rifle_hold_check.py):
#: gun forward at chest height, left palm under the front of the barrel.
RIFLE_ARMS = dict(
    rightUpperArm=dict(pitch=25, out=-8, yaw=6),
    rightLowerArm=dict(pitch=75, out=9, yaw=24),
    rightHand=dict(out=16, yaw=-46),
    leftUpperArm=dict(pitch=58, out=-4),
    leftLowerArm=dict(pitch=32, yaw=-54),
)
_RIFLE_ARMS = pose(**RIFLE_ARMS)


def _gun_arms(hold=PISTOL):
    """The arms holding the gun (it sits in the right hand: ``render/scene.py``).

    ``PISTOL`` (design/features/animations.md): one-handed, right forearm level and forward,
    left arm hanging relaxed. ``RIFLE``: two-handed, gun forward at chest height, left hand
    under the front of the barrel.
    """
    if hold == PISTOL:
        return _PISTOL_ARMS
    if hold == RIFLE:
        return _RIFLE_ARMS
    raise KeyError(f"unknown gun hold {hold!r}")


def _breath(t, amount=1.0):
    b = math.sin(_TAU * t) * amount
    return pose(
        offset=(0.0, 0.0, -0.004 * (1 - math.cos(_TAU * t)) * amount),
        chest=dict(pitch=1.5 * b),
        upperChest=dict(pitch=1.0 * b),
        head=dict(pitch=-1.5 * b),
    )


def idle(t):
    return merge(_stand(), _relaxed_arms(out=8 + math.sin(_TAU * t)), _breath(t))


def idle_with_gun(t, hold=PISTOL):
    return merge(_stand(bend=4, out=4), _gun_arms(hold), _breath(t), pose(head=dict(pitch=-4)))


def _run_legs(t):
    """Legs, hips bob and hips sway of a jog in place; left leg forward at t=0.25."""
    s = math.sin(_TAU * t)
    bones = {}
    for side, phase in ((humanoid.LEFT_PREFIX, 0.0), (humanoid.RIGHT_PREFIX, 0.5)):
        swing = math.sin(_TAU * (t + phase))
        # Knee bends most while the leg passes under the body moving forward.
        tuck = 0.5 + 0.5 * math.cos(_TAU * (t + phase))
        bones.update(_legs(32 * swing, -(12 + 70 * tuck), 10 + 15 * tuck, out=3, side=side))
    return pose(
        offset=(0.0, 0.0, -0.05 + 0.03 * math.cos(2 * _TAU * t)),
        hips=dict(yaw=-6 * s),
        **bones,
    )


def running(t):
    s = math.sin(_TAU * t)
    upper = pose(
        spine=dict(pitch=-8),
        chest=dict(yaw=10 * s),
        head=dict(pitch=6),
        # Arms swing against the legs: left arm back while the left leg is forward.
        leftUpperArm=dict(pitch=-35 * s, out=10),
        rightUpperArm=dict(pitch=35 * s, out=10),
        leftLowerArm=dict(pitch=75),
        rightLowerArm=dict(pitch=75),
    )
    return merge(_run_legs(t), upper)


def running_with_gun(t, hold=PISTOL):
    s = math.sin(_TAU * t)
    upper = pose(spine=dict(pitch=-5), chest=dict(yaw=3 * s), head=dict(pitch=3))
    return merge(_run_legs(t), upper, _gun_arms(hold))


# Mining: both hands on the pickaxe, overhead swing, strike at the particle frame.
_MINE_HIT = pose(
    offset=(0.0, 0.03, -0.09),
    spine=dict(pitch=-14),
    chest=dict(pitch=-8),
    neck=dict(pitch=-6),
    head=dict(pitch=-8),
    rightUpperArm=dict(pitch=35, out=-10),
    rightLowerArm=dict(pitch=20),
    leftUpperArm=dict(pitch=30, out=-22),
    leftLowerArm=dict(pitch=25),
    **_legs(28, -50, 22, out=6),
)
_MINE_REST = pose(
    offset=(0.0, 0.0, -0.04),
    spine=dict(pitch=-4),
    head=dict(pitch=-4),
    rightUpperArm=dict(pitch=55, out=-8),
    rightLowerArm=dict(pitch=55),
    leftUpperArm=dict(pitch=45, out=-20),
    leftLowerArm=dict(pitch=60),
    **_legs(12, -24, 12, out=6),
)
_MINE_WINDUP = pose(
    offset=(0.0, -0.02, -0.02),
    spine=dict(pitch=6),
    chest=dict(pitch=4),
    head=dict(pitch=6),
    rightUpperArm=dict(pitch=165, out=-8),
    rightLowerArm=dict(pitch=45),
    leftUpperArm=dict(pitch=150, out=-18),
    leftLowerArm=dict(pitch=50),
    **_legs(8, -16, 8, out=6),
)


def hit_phases(anim):
    """Phases (0..1) where the pickaxe hits the ground: the contract's particle frames
    (1-based Lua) as fractions of the loop."""
    return tuple((frame - 1) / anim.frames for frame in anim.particle_frames)


def mining(t, hits):
    """Each stretch between two hits: recover, wind up, strike (hit exactly at a hit)."""
    t %= 1.0
    hits = sorted(h % 1.0 for h in hits) or [0.0]
    previous = max((h for h in hits if h <= t), default=hits[-1] - 1.0)
    following = min((h for h in hits if h > t), default=hits[0] + 1.0)
    return _mining_segment((t - previous) / (following - previous))


def _mining_segment(u):
    if u < 0.3:
        return blend(_MINE_HIT, _MINE_REST, smoothstep(u / 0.3))
    if u < 0.8:
        return blend(_MINE_REST, _MINE_WINDUP, smoothstep((u - 0.3) / 0.5))
    # Strike: accelerate into the ground.
    x = (u - 0.8) / 0.2
    return blend(_MINE_WINDUP, _MINE_HIT, x * x)


def hover(t=0.0, hold=PISTOL):
    """Mech flight: lifted, legs hanging, toes down, gun ready; a slight bob."""
    bob = 0.03 * math.sin(_TAU * t)
    legs = {
        **_legs(18, -40, -25, out=4, side=humanoid.LEFT_PREFIX),
        **_legs(8, -28, -30, out=4, side=humanoid.RIGHT_PREFIX),
    }
    return merge(
        pose(offset=(0.0, 0.0, HOVER_LIFT + bob), spine=dict(pitch=-3), **legs),
        _gun_arms(hold),
    )


_CROUCH = pose(
    offset=(0.0, 0.02, -0.16),
    spine=dict(pitch=-15),
    head=dict(pitch=10),
    **_legs(50, -95, 45, out=5),
)
_PUSH = pose(offset=(0.0, 0.0, 0.2), spine=dict(pitch=-4), **_legs(0, -4, -35, out=3))
_TOUCH = pose(offset=(0.0, 0.0, 0.0), **_legs(5, -10, -10, out=4))


def take_off(t, hold=PISTOL):
    arms = _gun_arms(hold)
    return keyed(t, [
        (0.0, idle_with_gun(0.0, hold)),
        (0.35, merge(_CROUCH, arms)),
        (0.55, merge(_PUSH, arms)),
        (1.0, hover(0.0, hold)),
    ])


def landing(t, hold=PISTOL):
    arms = _gun_arms(hold)
    return keyed(t, [
        (0.0, hover(0.0, hold)),
        (0.35, merge(_TOUCH, arms)),
        (0.6, merge(_CROUCH, arms)),
        (1.0, idle_with_gun(0.0, hold)),
    ])


def idle_with_gun_in_air(t, hold=PISTOL):
    return hover(t, hold)


# --- built-in actions per contract animation ------------------------------------------

_POSES = {
    "idle": idle,
    "idle_with_gun": idle_with_gun,
    "running": running,
    "running_with_gun": running_with_gun,
    "take_off": take_off,
    "landing": landing,
    "idle_with_gun_in_air": idle_with_gun_in_air,
}

#: Animations rendered from another animation's action (the flipped shadow is the shadow
#: of running_with_gun's mirrored pose).
SHARED = MappingProxyType({contract.FLIPPED_SHADOW: "running_with_gun"})


def _action_animations():
    names = []
    for tier in contract.TIERS:
        for anim in tier.animations:
            if anim.name not in SHARED and anim.name not in names:
                names.append(anim.name)
    return tuple(names)


#: Animations that get an action of their own (and an "action" setting), in contract order.
ACTION_ANIMATIONS: tuple[str, ...] = _action_animations()


#: Animations whose built-in pose holds the gun: they get one built-in action per hold.
GUN_ANIMATIONS = frozenset(
    name for name in ACTION_ANIMATIONS
    for tier in contract.TIERS
    if name in tier.animation_names and tier.animation(name).prop == contract.GUN
)


def _timing(anim):
    return anim.frames, anim.loop, anim.particle_frames


def builtin_key(tier_id, animation_name, hold=PISTOL):
    """Which built-in action plays ``animation_name`` on ``tier_id`` with the gun ``hold``.

    The animation's name, unless an earlier tier has the same animation with other timing
    (frames, loop, particle frames): then ``"<name>@<tier>"`` (mech mining hits twice).
    A gun animation held as a rifle adds ``"+rifle"``; the pistol keys stay plain, so
    actions made before the choice existed are still found.
    """
    if hold not in HOLDS:
        raise KeyError(f"unknown gun hold {hold!r}")
    name = SHARED.get(animation_name, animation_name)
    anim = contract.animation(tier_id, name)
    for tier in contract.TIERS:
        if name in tier.animation_names:
            first = tier.animation(name)
            break
    key = name if _timing(first) == _timing(anim) else f"{name}@{tier_id}"
    if hold != PISTOL and name in GUN_ANIMATIONS:
        key = f"{key}+{hold}"
    return key


@dataclass(frozen=True)
class Builtin:
    """One built-in action: which contract animation it plays, how long it is, and how its
    arms hold the gun (only gun animations use ``hold``)."""

    key: str
    animation: contract.Animation
    hold: str = PISTOL

    @property
    def name(self):
        return self.animation.name

    @property
    def frame_range(self):
        """``(1, 1 + frames)`` for a loop (the end repeats the start), ``(1, frames)`` once."""
        frames = self.animation.frames
        return (1.0, float(1 + frames if self.animation.loop else frames))

    def key_frames(self):
        """Every whole frame of the range: one key each."""
        start, end = self.frame_range
        return tuple(float(f) for f in range(int(start), int(end) + 1))

    def phase(self, frame):
        start, end = self.frame_range
        return (frame - start) / (end - start) if end > start else 0.0

    def pose(self, t):
        if self.name == "mining_with_tool":
            return mining(t, hit_phases(self.animation))
        if self.name in GUN_ANIMATIONS:
            return _POSES[self.name](t, self.hold)
        return _POSES[self.name](t)


def builtins(hold=PISTOL):
    """``{key: Builtin}``: the built-in action of every contract animation with the gun
    ``hold``, in contract order (non-gun animations are the same for every hold)."""
    found = {}
    for tier in contract.TIERS:
        for anim in tier.animations:
            key = builtin_key(tier.id, anim.name, hold)
            if key not in found:
                name = SHARED.get(anim.name, anim.name)
                found[key] = Builtin(key, contract.animation(tier.id, name), hold)
    return found


def all_builtins():
    """``{key: Builtin}`` over every hold: each key once."""
    found = {}
    for hold in HOLDS:
        found.update((k, b) for k, b in builtins(hold).items() if k not in found)
    return found
