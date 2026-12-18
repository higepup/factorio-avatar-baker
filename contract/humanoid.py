# SPDX-License-Identifier: GPL-3.0-or-later
"""VRM 1.0 humanoid bone set as plain data. No bpy.

Names, required flags and parents follow the VRM 1.0 humanoid specification
(https://github.com/vrm-c/vrm-specification/blob/master/specification/VRMC_vrm-1.0/humanoid.md),
which matches Unity Humanoid. Every other stage speaks in these names; mapping to an
armature's own bone names is the rig stage's job.
"""

from types import MappingProxyType

LEFT_PREFIX = "left"
RIGHT_PREFIX = "right"

# (bone, spec parent, required), parents before children. Sided bones are listed once,
# for the left side, with "{side}" standing for "left" / "right".
_SPEC = (
    # Torso
    ("hips", None, True),
    ("spine", "hips", True),
    ("chest", "spine", False),
    ("upperChest", "chest", False),
    ("neck", "upperChest", False),
    # Head
    ("head", "neck", True),
    ("{side}Eye", "head", False),
    ("jaw", "head", False),
    # Legs
    ("{side}UpperLeg", "hips", True),
    ("{side}LowerLeg", "{side}UpperLeg", True),
    ("{side}Foot", "{side}LowerLeg", True),
    ("{side}Toes", "{side}Foot", False),
    # Arms
    ("{side}Shoulder", "upperChest", False),
    ("{side}UpperArm", "{side}Shoulder", True),
    ("{side}LowerArm", "{side}UpperArm", True),
    ("{side}Hand", "{side}LowerArm", True),
    # Fingers
    ("{side}ThumbMetacarpal", "{side}Hand", False),
    ("{side}ThumbProximal", "{side}ThumbMetacarpal", False),
    ("{side}ThumbDistal", "{side}ThumbProximal", False),
    ("{side}IndexProximal", "{side}Hand", False),
    ("{side}IndexIntermediate", "{side}IndexProximal", False),
    ("{side}IndexDistal", "{side}IndexIntermediate", False),
    ("{side}MiddleProximal", "{side}Hand", False),
    ("{side}MiddleIntermediate", "{side}MiddleProximal", False),
    ("{side}MiddleDistal", "{side}MiddleIntermediate", False),
    ("{side}RingProximal", "{side}Hand", False),
    ("{side}RingIntermediate", "{side}RingProximal", False),
    ("{side}RingDistal", "{side}RingIntermediate", False),
    ("{side}LittleProximal", "{side}Hand", False),
    ("{side}LittleIntermediate", "{side}LittleProximal", False),
    ("{side}LittleDistal", "{side}LittleIntermediate", False),
)


def _expand():
    bones, parents, required = [], {}, []
    for name, parent, is_required in _SPEC:
        sides = (LEFT_PREFIX, RIGHT_PREFIX) if "{side}" in name else (None,)
        for side in sides:
            bone = name.format(side=side)
            bones.append(bone)
            parents[bone] = parent.format(side=side) if parent else None
            if is_required:
                required.append(bone)
    return tuple(bones), parents, tuple(required)


_BONES, _PARENTS, _REQUIRED = _expand()

#: All 55 humanoid bones, parents before children (torso, head, legs, arms, fingers).
BONES: tuple[str, ...] = _BONES

#: The 15 bones every humanoid must map, in ``BONES`` order.
REQUIRED: tuple[str, ...] = _REQUIRED

#: The 40 optional bones, in ``BONES`` order.
OPTIONAL: tuple[str, ...] = tuple(b for b in BONES if b not in _REQUIRED)

#: Parent of each bone per the spec (``None`` for hips). The parent may be optional and
#: absent from a given rig; use :func:`effective_parent` for that case.
PARENT: MappingProxyType = MappingProxyType(_PARENTS)

#: (left, right) pairs, in ``BONES`` order.
PAIRS: tuple[tuple[str, str], ...] = tuple(
    (b, RIGHT_PREFIX + b[len(LEFT_PREFIX) :]) for b in BONES if b.startswith(LEFT_PREFIX)
)

#: Bones on the centre line (no side).
CENTER: tuple[str, ...] = tuple(b for b in BONES if not b.startswith((LEFT_PREFIX, RIGHT_PREFIX)))

_MIRROR = {**dict(PAIRS), **{right: left for left, right in PAIRS}}


def mirror(bone: str) -> str:
    """The other side's bone; centre bones map to themselves."""
    if bone not in PARENT:
        raise KeyError(bone)
    return _MIRROR.get(bone, bone)


def side(bone: str) -> str | None:
    """``"left"``, ``"right"`` or ``None`` for a centre bone."""
    if bone not in PARENT:
        raise KeyError(bone)
    for prefix in (LEFT_PREFIX, RIGHT_PREFIX):
        if bone.startswith(prefix):
            return prefix
    return None


def effective_parent(bone: str, present) -> str | None:
    """Nearest spec ancestor of ``bone`` that is in ``present``.

    VRM allows optional bones to be missing; then a bone hangs off the closest ancestor
    that exists (e.g. ``head`` under ``spine`` when neck, upperChest and chest are absent).
    """
    parent = PARENT[bone]
    while parent is not None and parent not in present:
        parent = PARENT[parent]
    return parent


def missing_required(present) -> tuple[str, ...]:
    """Required bones not in ``present``, in ``BONES`` order."""
    return tuple(b for b in REQUIRED if b not in present)
