# SPDX-License-Identifier: GPL-3.0-or-later
"""Bone detection by name: normalised names and naming-scheme tables. No bpy at import.

An armature that carries the VRM add-on's humanoid map is mapped from that data first
(:func:`armature_map`, ``rig/vrm_addon.py``); everything else is mapped by name. When neither
maps every required bone, the skeleton's shape is the last resort (``rig/topology.py``).

Exact names come first (``bone_map.known_map``). When those don't map every required bone,
each bone name is normalised (:func:`normalise`) and matched against the scheme tables in
:data:`SCHEMES`. Schemes aren't mixed: the one that maps the most required bones wins, then
the most bones, then the earlier one.

A scheme table is ``{humanoid bone: candidate keys}``: normalised names in preference order
(MMD's ``足D`` before ``足``). Tables are written as real left-side or centre bone names and
normalised once at import; the right side uses the same keys with the other side. The Mixamo,
CATS and prototype schemes are built from the exact tables in ``bone_map``.
Name sources and credits: ``NOTICE`` and ``docs/bone-mapping.md``.
"""

import re
import unicodedata
from types import MappingProxyType

from ..contract import humanoid
from . import bone_map, topology
from .vrm_addon import vrm_addon_humanoid

#: Source name :func:`armature_map` returns for a map read from the VRM add-on's data.
VRM_ADDON = "vrm_addon"

#: Source name :func:`armature_map` returns for a map found by skeleton shape.
TOPOLOGY = "topology"

LEFT, RIGHT = humanoid.LEFT_PREFIX, humanoid.RIGHT_PREFIX

_SIDE_TOKENS = {"l": LEFT, "left": LEFT, "r": RIGHT, "right": RIGHT}
_SIDE_CHARS = {"左": LEFT, "右": RIGHT}  # MMD: 左腕, 右ひざD

# Word boundaries inside a token: camelCase, ABCWord, letter/digit, Latin/other script.
_BOUNDARY = re.compile(
    r"(?<=[a-z])(?=[A-Z])"
    r"|(?<=[A-Z])(?=[A-Z][a-z])"
    r"|(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])"
    r"|(?<=[^\x00-\x7f])(?=[A-Za-z])|(?<=[A-Za-z])(?=[^\x00-\x7f])"
)
_SEPARATOR = re.compile(r"[\W_]+")

#: Prefixes dropped from the normalised name, repeatedly: Mixamo namespaces written with ``_``,
#: ``ValveBiped.``, ``Bip01 `` / ``Bip001 ``, Rigify ``DEF-``, VRoid ``J_Bip_C_`` / ``J_Adj_L_``.
#: (A ``namespace:`` is cut from the raw name first.)
_PREFIX = re.compile(r"^(?:mixamorig(?: \d+)?|valve biped|bip 0*1|def|j (?:bip|adj|sec)(?: c)?) ")

#: Names with these prefixes are never deform bones: Rigify ORG-/MCH-, widgets.
_HELPER_PREFIX = re.compile(r"^(?:org|mch|wgt|vis)(?: |$)")

#: Tokens that mark helper bones: IK targets, twist and corrective bones (MMD ＩＫ, Unreal ik_).
_HELPER_TOKENS = frozenset({"ik", "twist", "corrective"})
_HELPER_CHARS = ("捩",)  # MMD twist: 腕捩, 手捩


def normalise(name: str) -> tuple[str | None, str] | None:
    """``(side, key)`` for a bone name, or ``None`` for a helper bone or an empty name.

    ``side`` is ``"left"``, ``"right"`` or ``None``; ``key`` is the rest as lowercase words
    joined by single spaces, digits kept as written (``spine_01`` → ``spine 01``, ``Spine1``
    → ``spine 1``). Unicode is NFKC-folded first, so full-width ``ＩＫ``/``１`` read as
    ``IK``/``1``.

    >>> normalise("mixamorig:LeftForeArm")
    ('left', 'fore arm')
    >>> normalise("ValveBiped.Bip01_R_Finger01")
    ('right', 'finger 01')
    >>> normalise("左足D")
    ('left', '足 d')
    """
    text = unicodedata.normalize("NFKC", name)
    if any(char in text for char in _HELPER_CHARS):
        return None
    text = text.rsplit(":", 1)[-1]
    text = _BOUNDARY.sub(" ", text)
    tokens = [token for token in _SEPARATOR.split(text.lower()) if token]
    joined = " ".join(tokens)
    if _HELPER_PREFIX.match(joined):
        return None
    while True:
        stripped = _PREFIX.sub("", joined, count=1)
        if stripped == joined:
            break
        joined = stripped
    tokens = joined.split()
    if not tokens or _HELPER_TOKENS.intersection(tokens):
        return None

    side = None
    if tokens[0] in _SIDE_TOKENS and len(tokens) > 1:
        side = _SIDE_TOKENS[tokens.pop(0)]
    elif tokens[-1] in _SIDE_TOKENS and len(tokens) > 1:
        side = _SIDE_TOKENS[tokens.pop()]
    elif tokens[0][0] in _SIDE_CHARS and len(tokens[0]) > 1:
        side = _SIDE_CHARS[tokens[0][0]]
        tokens[0] = tokens[0][1:]
    return side, " ".join(tokens)


# --- scheme tables -------------------------------------------------------------------


def _scheme(center: dict, sided: dict, base: MappingProxyType | None = None) -> MappingProxyType:
    """Build a scheme table from real bone names (a string or a tuple in preference order).

    ``center`` is keyed by centre humanoid bones, ``sided`` by the humanoid name without its
    side (``UpperArm``) and holds left-side names. ``base`` (an exact ``bone_map`` table) adds
    its centre and left names as the first candidates.
    """
    raw: dict[str, list[str]] = {}
    if base is not None:
        for bone, name in base.items():
            if not bone.startswith(RIGHT):
                raw.setdefault(bone, []).append(name)
    for bone, names in center.items():
        raw.setdefault(bone, []).extend((names,) if isinstance(names, str) else names)
    for part, names in sided.items():
        bone = LEFT + part
        raw.setdefault(bone, []).extend((names,) if isinstance(names, str) else names)

    keys: dict[str, tuple[str, ...]] = {}
    for bone, names in raw.items():
        assert bone in humanoid.PARENT, bone
        expected = humanoid.side(bone)
        found = []
        for name in names:
            normalised = normalise(name)
            assert normalised is not None and normalised[0] == expected, (name, normalised)
            if normalised[1] not in found:
                found.append(normalised[1])
        keys[bone] = tuple(found)
        if expected == LEFT:
            keys[humanoid.mirror(bone)] = tuple(found)
    return MappingProxyType({bone: keys[bone] for bone in humanoid.BONES if bone in keys})


def _fingers(names) -> dict:
    """``{ThumbMetacarpal: names[0][0], ...}`` from five rows of three names, thumb first."""
    parts = [("Thumb", ("Metacarpal", "Proximal", "Distal"))] + [
        (finger, ("Proximal", "Intermediate", "Distal"))
        for finger in ("Index", "Middle", "Ring", "Little")
    ]
    table = {}
    for (finger, joints), row in zip(parts, names, strict=True):
        for joint, name in zip(joints, row, strict=True):
            table[finger + joint] = name
    return table


def _numbered(pattern: str, words, numbers) -> list[list[str]]:
    return [[pattern.format(word=word, n=n) for n in numbers] for word in words]


#: Mixamo, from the exact table (``mixamorig:`` and ``mixamorig_`` prefixes, any case).
MIXAMO = _scheme({}, {}, bone_map.MIXAMO)

#: CATS / VRChat standard, from the exact table: ``Left elbow``, ``Thumb0_L``, ``Eye_L``.
CATS = _scheme({}, {}, bone_map.CATS)

#: The prototype's mixed-case VRChat base, from the exact table, plus the Unity Humanoid names
#: it lacks (``UpperChest``, ``LeftEye``). Covers Unity-style names in general:
#: ``LeftUpperArm``, ``upper_arm.L``, ``Left Thumb Proximal`` (= VRM 1.0 ThumbMetacarpal).
PROTOTYPE = _scheme({"upperChest": "UpperChest"}, {"Eye": "LeftEye"}, bone_map.PROTOTYPE)

#: VRM 1.0 / this repo's contract names (``contract/humanoid.py``) in any case or separator:
#: ``leftUpperArm``, ``left_upper_arm``. Maps one to one, so ``leftThumbProximal`` stays the
#: proximal. Comes after ``prototype``: the keys are the same except the thumb, so a tie goes
#: to the Unity reading and this scheme wins only when it maps more (VRM-style thumbs).
VRM = _scheme(
    {bone: bone for bone in humanoid.BONES if humanoid.side(bone) is None},
    {bone[len(LEFT) :]: bone for bone in humanoid.BONES if humanoid.side(bone) == LEFT},
)

#: VRoid Studio: ``J_Bip_C_Hips``, ``J_Bip_L_UpperArm``, ``J_Adj_L_FaceEye``; Thumb1 = metacarpal.
VROID = _scheme(
    {
        "hips": "J_Bip_C_Hips",
        "spine": "J_Bip_C_Spine",
        "chest": "J_Bip_C_Chest",
        "upperChest": "J_Bip_C_UpperChest",
        "neck": "J_Bip_C_Neck",
        "head": "J_Bip_C_Head",
    },
    {
        "Eye": "J_Adj_L_FaceEye",
        "Shoulder": "J_Bip_L_Shoulder",
        "UpperArm": "J_Bip_L_UpperArm",
        "LowerArm": "J_Bip_L_LowerArm",
        "Hand": "J_Bip_L_Hand",
        "UpperLeg": "J_Bip_L_UpperLeg",
        "LowerLeg": "J_Bip_L_LowerLeg",
        "Foot": "J_Bip_L_Foot",
        "Toes": "J_Bip_L_ToeBase",
        **_fingers(
            _numbered("J_Bip_L_{word}{n}", ("Thumb", "Index", "Middle", "Ring", "Little"), "123")
        ),
    },
)

#: MMD (PMX/PMD as imported by mmd_tools). Semi-standard D bones (足D, ひざD, 足首D, 足先EX)
#: come first: they carry the leg weights when present. IK and twist (捩) bones are skipped by
#: :func:`normalise`; センター, グルーブ, 腰キャンセル, 肩P/肩C aren't in the table.
#: 親指０ (semi-standard) = metacarpal; without it, 親指１/２ map to proximal/distal.
MMD = _scheme(
    {
        "hips": "下半身",
        "spine": "上半身",
        "chest": "上半身2",
        "upperChest": "上半身3",
        "neck": "首",
        "head": "頭",
        "jaw": ("あご", "顎"),
    },
    {
        "Eye": "左目",
        "Shoulder": "左肩",
        "UpperArm": "左腕",
        "LowerArm": ("左ひじ", "左肘"),
        "Hand": "左手首",
        "UpperLeg": ("左足D", "左足"),
        "LowerLeg": ("左ひざD", "左ひざ"),
        "Foot": ("左足首D", "左足首"),
        "Toes": ("左足先EX", "左つま先"),
        **_fingers(
            [
                ["左親指０", "左親指１", "左親指２"],
                [(f"左人指{n}", f"左人差指{n}") for n in "１２３"],
                ["左中指１", "左中指２", "左中指３"],
                ["左薬指１", "左薬指２", "左薬指３"],
                ["左小指１", "左小指２", "左小指３"],
            ]
        ),
    },
)

#: Rigify deform bones (``DEF-`` is dropped by :func:`normalise`, ``ORG-``/``MCH-`` bones are
#: skipped, so a metarig's plain names match too). ``.001`` limb parts are twist segments and
#: stay unmapped. DEF-spine is the hips, DEF-spine.004/.005 the neck, DEF-spine.006 the head.
RIGIFY = _scheme(
    {
        "hips": "DEF-spine",
        "spine": "DEF-spine.001",
        "chest": "DEF-spine.002",
        "upperChest": "DEF-spine.003",
        "neck": "DEF-spine.004",
        "head": "DEF-spine.006",
        "jaw": "DEF-jaw",
    },
    {
        "Shoulder": "DEF-shoulder.L",
        "UpperArm": "DEF-upper_arm.L",
        "LowerArm": "DEF-forearm.L",
        "Hand": "DEF-hand.L",
        "UpperLeg": "DEF-thigh.L",
        "LowerLeg": "DEF-shin.L",
        "Foot": "DEF-foot.L",
        "Toes": "DEF-toe.L",
        **_fingers(
            _numbered(
                "DEF-{word}.0{n}.L", ("thumb", "f_index", "f_middle", "f_ring", "f_pinky"), "123"
            )
        ),
    },
)

#: 3ds Max Biped and Valve's ValveBiped (``Bip01 L UpperArm``, ``ValveBiped.Bip01_L_UpperArm``).
#: Bip01 itself is the root; Pelvis is the hips. Finger0/01/02 is the thumb, Finger1/11/12 the
#: index... Valve's top spine bone is Spine4.
BIPED = _scheme(
    {
        "hips": "Bip01 Pelvis",
        "spine": "Bip01 Spine",
        "chest": "Bip01 Spine1",
        "upperChest": ("Bip01 Spine4", "Bip01 Spine3", "Bip01 Spine2"),
        "neck": ("Bip01 Neck", "Bip01 Neck1"),
        "head": ("Bip01 Head", "Bip01 Head1"),
    },
    {
        "Shoulder": "Bip01 L Clavicle",
        "UpperArm": "Bip01 L UpperArm",
        "LowerArm": "Bip01 L Forearm",
        "Hand": "Bip01 L Hand",
        "UpperLeg": "Bip01 L Thigh",
        "LowerLeg": "Bip01 L Calf",
        "Foot": "Bip01 L Foot",
        "Toes": "Bip01 L Toe0",
        **_fingers(_numbered("Bip01 L Finger{word}{n}", "01234", ("", "1", "2"))),
    },
)

#: Unreal Engine mannequin (UE4 spine_01-03, UE5 spine_01-05). Twist, ik_ and corrective
#: bones are skipped; UE5 metacarpals other than the thumb's aren't humanoid bones.
UNREAL = _scheme(
    {
        "hips": "pelvis",
        "spine": "spine_01",
        "chest": "spine_02",
        "upperChest": ("spine_05", "spine_04", "spine_03"),
        "neck": "neck_01",
        "head": "head",
    },
    {
        "Shoulder": "clavicle_l",
        "UpperArm": "upperarm_l",
        "LowerArm": "lowerarm_l",
        "Hand": "hand_l",
        "UpperLeg": "thigh_l",
        "LowerLeg": "calf_l",
        "Foot": "foot_l",
        "Toes": "ball_l",
        **_fingers(
            _numbered("{word}_0{n}_l", ("thumb", "index", "middle", "ring", "pinky"), "123")
        ),
    },
)

#: Daz Genesis 3/8 (``lShldrBend``, ``abdomenLower``) and Genesis 1/2 (``lShldr``, ``abdomen``).
#: ``hip`` is the hips: it parents both the pelvis (legs) and the abdomen (spine). Twist bones
#: are skipped. Genesis 8 has two abdomen and two chest bones: abdomenUpper stays unmapped.
DAZ = _scheme(
    {
        "hips": "hip",
        "spine": ("abdomenLower", "abdomen"),
        "chest": ("chestLower", "abdomen2"),
        "upperChest": ("chestUpper", "chest"),
        "neck": ("neckLower", "neck"),
        "head": "head",
        "jaw": "lowerJaw",
    },
    {
        "Eye": "lEye",
        "Shoulder": "lCollar",
        "UpperArm": ("lShldrBend", "lShldr"),
        "LowerArm": ("lForearmBend", "lForeArm"),
        "Hand": "lHand",
        "UpperLeg": ("lThighBend", "lThigh"),
        "LowerLeg": "lShin",
        "Foot": "lFoot",
        "Toes": "lToe",
        **_fingers(_numbered("l{word}{n}", ("Thumb", "Index", "Mid", "Ring", "Pinky"), "123")),
    },
)

#: Scheme tables tried in this order (ties go to the earlier one).
SCHEMES: tuple[tuple[str, MappingProxyType], ...] = (
    ("mixamo", MIXAMO),
    ("cats", CATS),
    ("prototype", PROTOTYPE),
    ("vrm", VRM),
    ("vroid", VROID),
    ("mmd", MMD),
    ("rigify", RIGIFY),
    ("biped", BIPED),
    ("unreal", UNREAL),
    ("daz", DAZ),
)


# --- matching ------------------------------------------------------------------------


def normalised_index(bone_names) -> dict[tuple[str | None, str], str]:
    """``{(side, key): bone name}``; the first bone wins when two names normalise alike."""
    index: dict[tuple[str | None, str], str] = {}
    for name in bone_names:
        normalised = normalise(name)
        if normalised is not None:
            index.setdefault(normalised, name)
    return index


def match_scheme(table, index) -> dict[str, str]:
    """``{humanoid bone: armature bone}``: per humanoid bone the first candidate found in
    ``index`` (from :func:`normalised_index`) whose bone isn't mapped yet."""
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for bone, keys in table.items():
        side = humanoid.side(bone)
        for key in keys:
            name = index.get((side, key))
            if name is not None and name not in used:
                mapping[bone] = name
                used.add(name)
                break
    return mapping


def _score(mapping) -> tuple[int, int]:
    return sum(bone in mapping for bone in humanoid.REQUIRED), len(mapping)


def normalised_map(bone_names) -> tuple[str | None, dict[str, str]]:
    """The best scheme for ``bone_names`` by normalised names: ``(scheme name, map)``, or
    ``(None, {})`` if no scheme matches any bone."""
    index = normalised_index(bone_names)
    best_name, best_map, best_score = None, {}, (0, 0)
    for name, table in SCHEMES:
        mapping = match_scheme(table, index)
        score = _score(mapping)
        if score > best_score:
            best_name, best_map, best_score = name, mapping, score
    return best_name, best_map


def detect_map(bone_names) -> tuple[str | None, dict[str, str]]:
    """Map ``bone_names`` by name: ``(scheme name, {humanoid bone: armature bone})``.

    Exact names (``bone_map.known_map``) win unless normalised names map more required bones,
    or as many and more bones overall. ``(None, {})`` if nothing matches.
    """
    bone_names = list(bone_names)
    exact_name, exact_map = bone_map.known_map(bone_names)
    name, mapping = normalised_map(bone_names)
    if _score(mapping) > _score(exact_map):
        return name, mapping
    return exact_name, exact_map


def armature_map(armature) -> tuple[str | None, dict[str, str]]:
    """Map ``armature`` (object or data): ``(source, {humanoid bone: armature bone})``.

    The VRM add-on's stored map (source :data:`VRM_ADDON`) wins when it maps every required
    bone, or at least as well as the names do; otherwise :func:`detect_map` (source = scheme).
    When that still misses a required bone, the skeleton-shape map (source :data:`TOPOLOGY`,
    ``topology.topology_map``) replaces it if it scores better. Sources are never mixed.
    """
    data = bone_map._armature_data(armature)
    source, mapping = _vrm_or_names(data)
    if humanoid.missing_required(mapping):
        shape = topology.topology_map(topology.bones_from_armature(data), _is_helper)
        if _score(shape.mapping) > _score(mapping):
            return TOPOLOGY, shape.mapping
    return source, mapping


def _vrm_or_names(data) -> tuple[str | None, dict[str, str]]:
    vrm_map = vrm_addon_humanoid(data)
    if vrm_map and not humanoid.missing_required(vrm_map):
        return VRM_ADDON, vrm_map
    scheme, mapping = detect_map(bone.name for bone in data.bones)
    if vrm_map and _score(vrm_map) >= _score(mapping):
        return VRM_ADDON, vrm_map
    return scheme, mapping


def _is_helper(name) -> bool:
    """IK, twist, ORG-/MCH- bones and the like, by name (:func:`normalise`)."""
    return normalise(name) is None


def digitigrade_legs(armature, mapping) -> tuple[str, ...]:
    """Sides (``"left"``, ``"right"``) whose mapped leg has extra segments before the foot
    (``topology.digitigrade_legs``), for a map from any source."""
    data = bone_map._armature_data(armature)
    return topology.digitigrade_legs(topology.bones_from_armature(data), mapping, _is_helper)


def apply_detected_map(armature) -> tuple[str | None, dict[str, str]]:
    """Map ``armature`` with :func:`armature_map` and store the result (replacing the stored
    map); returns ``armature_map``'s result."""
    source, mapping = armature_map(armature)
    bone_map.write_map(armature, mapping)
    return source, mapping
