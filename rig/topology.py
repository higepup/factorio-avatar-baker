# SPDX-License-Identifier: GPL-3.0-or-later
"""Bone mapping by skeleton shape, facing detection and the digitigrade check. No bpy.

The last step of detection (``detect.armature_map``): when neither the VRM add-on's map nor
the bone names map every required bone, the armature's bones are mapped by their hierarchy
and rest positions alone. The algorithm (details in ``docs/bone-mapping.md``):

1. Keep deform bones that aren't helpers by name; a skipped bone's children hang off its
   nearest kept ancestor.
2. Limb pairs: at each bone, two child subtrees on opposite sides of the centre line (X)
   that mirror each other. The two pairs that reach farthest (and don't contain each other)
   are the legs and the arms; hips = the lowest common ancestor of their two branch bones.
3. Up = hips → arm branch. Legs: upper, lower, then extra steep leg segments (digitigrade),
   then the foot near the ground and the toes. Facing = where the feet point; the
   character's left is ``up × forward``, so a limb's side is the sign of its X.
4. Spine bones between hips and the arm branch (first = spine, second = chest, last =
   upperChest). Neck and head up the central branch; the head is where it branches.
5. Arms: the hand is where five finger chains fan out (else by segment lengths); the bones
   before it are lowerArm, upperArm, shoulder. Thumb = the finger farthest forward.

Bones come in as :class:`Bone` (armature space; :func:`bones_from_armature` reads Blender
bones duck-typed), so the tests run without Blender. Lateral axis is X, as Blender keeps it
for every importer; up and facing are detected.
"""

import math
from dataclasses import dataclass
from itertools import combinations

from ..contract import humanoid

LEFT, RIGHT = humanoid.LEFT_PREFIX, humanoid.RIGHT_PREFIX

#: A joint lower than this share of the leg's height above the ground is the ankle or below.
ANKLE_HEIGHT = 0.2

#: An extra leg segment (digitigrade) is at least this long compared to the lower leg.
EXTRA_SEGMENT = 0.25

#: Hand fan-out: at least this many child chains of two or more bones.
FAN_OUT = 3


@dataclass(frozen=True)
class Bone:
    """One armature bone in armature space."""

    name: str
    parent: str | None
    head: tuple[float, float, float]
    tail: tuple[float, float, float]
    deform: bool = True


@dataclass(frozen=True)
class TopologyMap:
    """Result of :func:`topology_map`."""

    mapping: dict[str, str]
    """``{humanoid bone: armature bone}``; empty when no humanoid shape was found."""
    facing: str | None
    """Armature-space axis the rig faces (``"-Y"``, ``"+Y"``, ``"+Z"``...), or ``None``."""
    digitigrade: tuple[str, ...]
    """Sides (``"left"``, ``"right"``) whose leg has extra segments before the foot."""


# --- vectors ---------------------------------------------------------------------------


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _length(a):
    return math.sqrt(_dot(a, a))


def _unit(a):
    length = _length(a)
    return _scale(a, 1.0 / length) if length > 1e-9 else (0.0, 0.0, 0.0)


def _reject(a, axis):
    """``a`` without its component along the unit vector ``axis``."""
    return _sub(a, _scale(axis, _dot(a, axis)))


def _axis_label(vector) -> str:
    index = max(range(3), key=lambda i: abs(vector[i]))
    return ("+" if vector[index] > 0 else "-") + "XYZ"[index]


X_AXIS = (1.0, 0.0, 0.0)
Z_AXIS = (0.0, 0.0, 1.0)


# --- input -----------------------------------------------------------------------------


def bones_from_armature(data) -> list[Bone]:
    """:class:`Bone` list from Blender armature data (``.bones`` with ``head_local``,
    ``tail_local``, ``parent``, ``use_deform``); ``[]`` if the bones carry no positions."""
    bones = []
    for bone in data.bones:
        head = getattr(bone, "head_local", None)
        tail = getattr(bone, "tail_local", None)
        if head is None or tail is None:
            return []
        parent = getattr(bone, "parent", None)
        bones.append(
            Bone(
                name=bone.name,
                parent=parent.name if parent is not None else None,
                head=tuple(float(v) for v in head),
                tail=tuple(float(v) for v in tail),
                deform=bool(getattr(bone, "use_deform", True)),
            )
        )
    return bones


class _Skeleton:
    """The kept bones as a tree, with cached subtree measures."""

    def __init__(self, bones, is_helper=None):
        bones = list(bones)
        by_name = {bone.name: bone for bone in bones}
        kept = [b for b in bones if b.deform and not (is_helper and is_helper(b.name))]
        if not kept:
            kept = [b for b in bones if b.deform] or bones
        kept_names = {b.name for b in kept}

        self.names = [b.name for b in kept]
        self.head = {b.name: b.head for b in kept}
        self.tail = {b.name: b.tail for b in kept}
        self.parent: dict[str, str | None] = {}
        self.children: dict[str, list[str]] = {name: [] for name in self.names}
        for bone in kept:
            parent, seen = bone.parent, set()
            while parent is not None and parent not in kept_names and parent not in seen:
                seen.add(parent)
                parent = by_name[parent].parent if parent in by_name else None
            parent = parent if parent in kept_names else None
            self.parent[bone.name] = parent
            if parent is not None:
                self.children[parent].append(bone.name)

        points = [*self.head.values(), *self.tail.values()]
        xs = sorted(p[0] for p in self.head.values())
        self.centre_x = xs[len(xs) // 2] if xs else 0.0
        if points:
            low = [min(p[i] for p in points) for i in range(3)]
            high = [max(p[i] for p in points) for i in range(3)]
            self.size = _length(_sub(high, low)) or 1.0
        else:
            self.size = 1.0
        self._subtree: dict[str, list[str]] = {}
        self._height: dict[str, int] = {}

    def subtree(self, name) -> list[str]:
        if name not in self._subtree:
            out, stack = [], [name]
            while stack:
                current = stack.pop()
                out.append(current)
                stack.extend(reversed(self.children[current]))
            self._subtree[name] = out
        return self._subtree[name]

    def height(self, name) -> int:
        """Bones on the longest path from ``name`` down to a leaf, ``name`` included."""
        if name not in self._height:
            for current in reversed(self.subtree(name)):
                kids = self.children[current]
                self._height[current] = 1 + max((self._height[k] for k in kids), default=0)
        return self._height[name]

    def mean(self, name):
        heads = [self.head[n] for n in self.subtree(name)]
        total = (0.0, 0.0, 0.0)
        for head in heads:
            total = _add(total, head)
        return _scale(total, 1.0 / len(heads))

    def reach(self, name, origin) -> float:
        """Farthest head or tail in the subtree of ``name`` from ``origin``."""
        return max(
            max(_length(_sub(self.head[n], origin)), _length(_sub(self.tail[n], origin)))
            for n in self.subtree(name)
        )

    def ancestors(self, name) -> list[str]:
        """``name`` and its ancestors, nearest first."""
        out = []
        while name is not None:
            out.append(name)
            name = self.parent[name]
        return out

    def main_chain(self, start) -> list[str]:
        """``start`` and, at each step, the child whose subtree reaches farthest from it."""
        chain = [start]
        origin = self.head[start]
        while self.children[chain[-1]]:
            chain.append(max(self.children[chain[-1]], key=lambda c: self.reach(c, origin)))
        return chain

    def joints(self, chain) -> list[tuple[float, float, float]]:
        """Heads of ``chain`` plus the last bone's tail (tails of imported bones may point
        anywhere, so segments run head to next head)."""
        return [self.head[n] for n in chain] + [self.tail[chain[-1]]]

    def side_offset(self, name) -> float:
        return self.mean(name)[0] - self.centre_x


# --- limb pairs ------------------------------------------------------------------------


@dataclass(frozen=True)
class _Pair:
    reach: float
    junction: str
    a: str
    b: str


def _mirrored(sk: _Skeleton, junction, a, b, off_centre=0.02) -> float | None:
    """Reach of the pair if subtrees ``a`` and ``b`` mirror each other across the centre,
    each at least ``off_centre`` × the rig's size off it."""
    offset_a, offset_b = sk.side_offset(a), sk.side_offset(b)
    tolerance = off_centre * sk.size
    if offset_a * offset_b >= 0 or min(abs(offset_a), abs(offset_b)) < tolerance:
        return None
    if abs(abs(offset_a) - abs(offset_b)) > 0.25 * max(abs(offset_a), abs(offset_b)):
        return None
    mean_a, mean_b = sk.mean(a), sk.mean(b)
    if math.hypot(mean_a[1] - mean_b[1], mean_a[2] - mean_b[2]) > 0.1 * sk.size:
        return None
    origin = sk.head[junction]
    reach_a, reach_b = sk.reach(a, origin), sk.reach(b, origin)
    if min(reach_a, reach_b) < 0.7 * max(reach_a, reach_b):
        return None
    return min(reach_a, reach_b)


def _best_pair(sk: _Skeleton, junction, children, min_height=2) -> _Pair | None:
    best = None
    kids = [c for c in children if sk.height(c) >= min_height]
    for a, b in combinations(kids, 2):
        reach = _mirrored(sk, junction, a, b)
        if reach is not None and (best is None or reach > best.reach):
            best = _Pair(reach, junction, a, b)
    return best


def _limb_pairs(sk: _Skeleton) -> list[_Pair]:
    """The best mirrored pair at each bone, farthest-reaching first."""
    pairs = []
    for name in sk.names:
        pair = _best_pair(sk, name, sk.children[name])
        if pair is not None:
            pairs.append(pair)
    pairs.sort(key=lambda p: -p.reach)
    return pairs


def _contains(sk: _Skeleton, pair: _Pair, name) -> bool:
    return name in sk.subtree(pair.a) or name in sk.subtree(pair.b)


def _has_hand(sk: _Skeleton, root) -> bool:
    chain = sk.main_chain(root)
    return any(len(_finger_chains(sk, n)) >= FAN_OUT for n in chain[2:])


def _legs_and_arms(sk: _Skeleton) -> tuple[_Pair, _Pair, str] | None:
    """``(legs, arms, hips)``, or ``None`` if the rig has no two limb pairs.

    With fingers, the arms are the farthest-reaching pair that ends in hands on both sides and
    the legs the farthest other pair that doesn't branch off above the arms (so long twin
    tails or ears don't count). Without, the two farthest-reaching pairs."""
    pairs = _limb_pairs(sk)

    def apart(p, q):
        return not _contains(sk, p, q.junction) and not _contains(sk, q, p.junction)

    handed = [p for p in pairs if _has_hand(sk, p.a) and _has_hand(sk, p.b)]
    if handed:
        arms = handed[0]
        legs = next(
            (
                p
                for p in pairs
                if p is not arms
                and apart(p, arms)
                and arms.junction not in sk.ancestors(p.junction)
            ),
            None,
        )
        if legs is None:
            return None
        pair_up = {id(legs): sk.ancestors(legs.junction), id(arms): sk.ancestors(arms.junction)}
        hips = next((n for n in pair_up[id(legs)] if n in pair_up[id(arms)]), None)
        return None if hips is None else (legs, arms, hips)

    if len(pairs) < 2:
        return None
    first = pairs[0]
    second = next((p for p in pairs[1:] if apart(first, p)), None)
    if second is None:
        return None
    up_first, up_second = sk.ancestors(first.junction), sk.ancestors(second.junction)
    hips = next((n for n in up_first if n in up_second), None)
    if hips is None:
        return None

    # The legs branch off at or nearer the hips (MMD: lower body beside upper body); on a tie,
    # the arms' branch is the one that also carries the neck.
    def rank(pair, path):
        others = [c for c in sk.children[pair.junction] if c not in (pair.a, pair.b)]
        rest = max((sk.reach(c, sk.head[pair.junction]) for c in others), default=0.0)
        return (path.index(hips), rest)

    if rank(first, up_first) <= rank(second, up_second):
        return first, second, hips
    return second, first, hips


# --- legs ------------------------------------------------------------------------------


def _split_leg(sk: _Skeleton, chain, up, skip_hip_joint=True) -> tuple[int, int]:
    """``(upper index, foot index)`` in a leg's main chain. Bones between the lower leg and
    the foot are extra (digitigrade) segments; the foot index may equal ``len(chain)``.
    ``skip_hip_joint``: a first bone shorter than half the next is a hip joint, not the thigh."""
    joints = sk.joints(chain)

    def segment(i):
        return _sub(joints[i + 1], joints[i])

    start = 0
    # A short hip joint before the thigh (CMU-style LHipJoint).
    while (
        skip_hip_joint
        and len(chain) - start >= 4
        and _length(segment(start)) < 0.5 * _length(segment(start + 1))
    ):
        start += 1
    heights = [_dot(p, up) for p in joints[start:]]
    ground, top = min(heights), heights[0]
    span = top - ground
    if span <= 1e-9:
        return start, min(start + 2, len(chain))
    lower_length = _length(segment(start + 1)) if len(chain) > start + 1 else 0.0
    index = start + 2
    while index < len(chain):
        relative = (_dot(joints[index], up) - ground) / span
        vector = segment(index)
        down = -_dot(vector, up)
        across = _length(_reject(vector, up))
        is_leg = (
            relative >= ANKLE_HEIGHT
            and down > across
            and _length(vector) >= EXTRA_SEGMENT * lower_length
        )
        if not is_leg:
            break
        index += 1
    return start, index


def _foot_vector(sk: _Skeleton, chain, foot_index, up):
    """Horizontal vector from the ankle to the farthest foot or toe joint."""
    if foot_index >= len(chain):
        return (0.0, 0.0, 0.0)
    joints = sk.joints(chain)[foot_index:]
    ankle = joints[0]
    vectors = [_reject(_sub(p, ankle), up) for p in joints[1:]]
    return max(vectors, key=_length, default=(0.0, 0.0, 0.0))


# --- arms and fingers ------------------------------------------------------------------


def _finger_chains(sk: _Skeleton, hand) -> list[str]:
    return [c for c in sk.children[hand] if sk.height(c) >= 2]


def _split_arm(sk: _Skeleton, chain) -> int | None:
    """Index of the hand in an arm's main chain, or ``None``."""
    for index, name in enumerate(chain):
        if index >= 2 and len(_finger_chains(sk, name)) >= FAN_OUT:
            return index
    if len(chain) < 3:
        return None
    joints = sk.joints(chain)
    lengths = [_length(_sub(joints[i + 1], joints[i])) for i in range(len(chain))]
    # No fingers: upper and lower arm are the longest neighbouring pair before a hand.
    upper = max(range(len(chain) - 2), key=lambda i: (lengths[i] + lengths[i + 1], -i))
    return upper + 2


_FINGERS = ("Index", "Middle", "Ring", "Little")


def _map_fingers(sk: _Skeleton, hand, side, forward, mapping):
    chains = _finger_chains(sk, hand)
    if not chains:
        return
    origin = sk.head[hand]
    chains = sorted(chains, key=lambda c: -sk.reach(c, origin))[:5]

    def forwardness(root):
        return _dot(sk.mean(root), forward)

    chains.sort(key=forwardness, reverse=True)
    thumb, others = chains[0], chains[1:]
    for joint, name in zip(
        ("Metacarpal", "Proximal", "Distal"), sk.main_chain(thumb), strict=False
    ):
        mapping[f"{side}Thumb{joint}"] = name
    for finger, root in zip(_FINGERS, others, strict=False):
        chain = sk.main_chain(root)
        # A palm bone (metacarpal) from the wrist before the finger proper.
        first_length = _length(_sub(sk.joints(chain)[1], sk.head[chain[0]]))
        if len(chain) >= 4 and _length(_sub(sk.head[chain[0]], origin)) < 0.5 * first_length:
            chain = chain[1:]
        for joint, name in zip(("Proximal", "Intermediate", "Distal"), chain, strict=False):
            mapping[f"{side}{finger}{joint}"] = name


# --- the map ---------------------------------------------------------------------------


def _spine_names(path) -> dict[str, str]:
    """Spine bones bottom-up → spine, chest, upperChest (first, second, last)."""
    mapping = {}
    if path:
        mapping["spine"] = path[0]
    if len(path) >= 2:
        mapping["chest"] = path[1]
    if len(path) >= 3:
        mapping["upperChest"] = path[-1]
    return mapping


def _map_head(sk: _Skeleton, arm_junction, arms: _Pair, up, forward, mapping):
    origin = sk.head[arm_junction]
    tolerance = 0.05 * sk.size
    central = [
        c
        for c in sk.children[arm_junction]
        if c not in (arms.a, arms.b)
        and abs(sk.side_offset(c)) < tolerance
        and _dot(_sub(sk.head[c], origin), up) > 0
    ]
    if not central:
        return
    path = [max(central, key=lambda c: sk.reach(c, origin))]
    while len(sk.children[path[-1]]) == 1:
        path.append(sk.children[path[-1]][0])
    if len(sk.children[path[-1]]) >= 2:
        head = path[-1]
    else:
        head = path[1] if len(path) >= 2 else path[0]
    mapping["head"] = head
    if head != path[0]:
        mapping["neck"] = path[0]
    # Eyes: the mirrored pair of short children farthest forward of the head.
    best = None
    kids = [c for c in sk.children[head] if sk.height(c) <= 2]
    for a, b in combinations(kids, 2):
        if _mirrored(sk, head, a, b, off_centre=0.005) is None:
            continue
        ahead = _dot(_sub(_scale(_add(sk.mean(a), sk.mean(b)), 0.5), sk.head[head]), forward)
        if ahead > 0 and (best is None or ahead > best[0]):
            best = (ahead, a, b)
    if best is not None:
        mapping.update(_sided(sk, "Eye", best[1], best[2], forward, up))


def _left_sign(up, forward) -> float:
    """+1 if the character's left is +X, -1 if -X."""
    return 1.0 if _cross(up, forward)[0] >= 0 else -1.0


def _sided(sk: _Skeleton, part, a, b, forward, up) -> dict[str, str]:
    sign = _left_sign(up, forward)
    left, right = (a, b) if sk.side_offset(a) * sign > 0 else (b, a)
    return {LEFT + part: left, RIGHT + part: right}


def topology_map(bones, is_helper=None) -> TopologyMap:
    """Map ``bones`` (:class:`Bone` list) to the humanoid set by skeleton shape.

    ``is_helper(name)`` marks bones to skip (IK, twist...); they and non-deform bones are
    left out, their children kept. Returns an empty map when no two limb pairs are found.
    """
    sk = _Skeleton(bones, is_helper)
    found = _legs_and_arms(sk) if sk.names else None
    if found is None:
        return TopologyMap({}, None, ())
    legs, arms, hips = found
    up = _unit(_sub(sk.head[arms.junction], sk.head[hips]))
    if _length(up) == 0:
        return TopologyMap({}, None, ())

    # Legs first: the feet give the facing.
    leg_parts = {}
    forward_sum = (0.0, 0.0, 0.0)
    for root in (legs.a, legs.b):
        chain = sk.main_chain(root)
        start, foot = _split_leg(sk, chain, up)
        leg_parts[root] = (chain, start, foot)
        forward_sum = _add(forward_sum, _foot_vector(sk, chain, foot, up))
    lateral = _unit(_reject(X_AXIS, up))
    forward = _unit(_reject(_reject(forward_sum, up), lateral))
    if _length(forward) == 0:  # feet point straight down: Blender's front (-Y when Z is up)
        forward = _unit(_cross(X_AXIS, up))

    mapping = {"hips": hips}
    digitigrade = []
    leg_sides = _sided(sk, "UpperLeg", legs.a, legs.b, forward, up)
    for side in (LEFT, RIGHT):
        chain, start, foot = leg_parts[leg_sides[side + "UpperLeg"]]
        parts = {"UpperLeg": start, "LowerLeg": start + 1, "Foot": foot, "Toes": foot + 1}
        for part, index in parts.items():
            if index < len(chain):
                mapping[side + part] = chain[index]
        if foot - start > 2:
            digitigrade.append(side)

    path = sk.ancestors(arms.junction)
    mapping.update(_spine_names(list(reversed(path[: path.index(hips)]))))
    _map_head(sk, arms.junction, arms, up, forward, mapping)

    arm_sides = _sided(sk, "Shoulder", arms.a, arms.b, forward, up)
    for side in (LEFT, RIGHT):
        chain = sk.main_chain(arm_sides[side + "Shoulder"])
        hand = _split_arm(sk, chain)
        if hand is None:
            continue
        parts = {"Hand": hand, "LowerArm": hand - 1, "UpperArm": hand - 2, "Shoulder": hand - 3}
        for part, index in parts.items():
            if index >= 0:
                mapping[side + part] = chain[index]
        _map_fingers(sk, chain[hand], side, forward, mapping)

    ordered = {bone: mapping[bone] for bone in humanoid.BONES if bone in mapping}
    return TopologyMap(ordered, _axis_label(forward), tuple(digitigrade))


def digitigrade_legs(bones, mapping, is_helper=None) -> tuple[str, ...]:
    """Sides whose leg, from the mapped upper leg down, has more than two segments before
    the foot, for a map from any source. ``()`` without hips, upper legs or positions."""
    sk = _Skeleton(bones, is_helper)
    hips = mapping.get("hips")
    if hips not in sk.head:
        return ()
    top = next(
        (
            mapping[b]
            for b in ("head", "neck", "upperChest", "chest", "spine")
            if mapping.get(b) in sk.head
        ),
        None,
    )
    up = _unit(_sub(sk.head[top], sk.head[hips])) if top else Z_AXIS
    if _length(up) == 0:
        up = Z_AXIS
    sides = []
    for side in (LEFT, RIGHT):
        upper = mapping.get(side + "UpperLeg")
        if upper not in sk.head:
            continue
        chain = sk.main_chain(upper)
        joints = sk.joints(chain)
        if len(chain) < 3 or _length(_sub(joints[1], joints[0])) == 0:
            continue
        start, foot = _split_leg(sk, chain, up, skip_hip_joint=False)
        if foot - start > 2:
            sides.append(side)
    return tuple(sides)
