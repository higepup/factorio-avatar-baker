# SPDX-License-Identifier: GPL-3.0-or-later
"""Armature pick, the known name tables and the stored bone map. No bpy at import.

The map is ``{humanoid bone: armature bone}`` (humanoid names from
``contract/humanoid.py``). It is stored on the armature *data* as a registered property
group with one string per humanoid bone (``rig/props.py``); every read and write here goes
through ``getattr``/``setattr``, because Blender 5.0 no longer exposes registered
properties as ``id["name"]``.

The functions take Blender objects duck-typed (``.type``, ``.modifiers``, ``.data``,
``.bones``...), so the pure-Python tests can feed them stand-ins.
"""

import re
from types import MappingProxyType

from ..contract import humanoid

PROPERTY = "factorio_avatar_baker_bone_map"
"""Attribute of ``bpy.types.Armature`` holding the stored map (``rig/props.py``)."""

SCENE_ARMATURE = "factorio_avatar_baker_armature"
"""Attribute of ``bpy.types.Scene``: the armature object the tool works on (``rig/props.py``)."""


def _sided(center: dict, left: dict, right: dict) -> MappingProxyType:
    table = dict(center)
    for side, names in (("left", left), ("right", right)):
        for bone, name in names.items():
            table[side + bone] = name
    assert set(table) <= set(humanoid.BONES), set(table) - set(humanoid.BONES)
    return MappingProxyType(table)


def _mixamo_side(side: str) -> dict:
    s = side
    table = {
        "Shoulder": f"{s}Shoulder",
        "UpperArm": f"{s}Arm",
        "LowerArm": f"{s}ForeArm",
        "Hand": f"{s}Hand",
        "UpperLeg": f"{s}UpLeg",
        "LowerLeg": f"{s}Leg",
        "Foot": f"{s}Foot",
        "Toes": f"{s}ToeBase",
        "Eye": f"{s}Eye",
    }
    # VRM 1.0 counts the thumb from the metacarpal: Mixamo Thumb1 = metacarpal.
    joints = {"Thumb": ("Metacarpal", "Proximal", "Distal")}
    for finger in ("Index", "Middle", "Ring", "Little"):
        joints[finger] = ("Proximal", "Intermediate", "Distal")
    for finger, parts in joints.items():
        mixamo = "Pinky" if finger == "Little" else finger
        for number, part in enumerate(parts, start=1):
            table[finger + part] = f"{s}Hand{mixamo}{number}"
    return table


#: Mixamo rig names (without the ``mixamorig:`` prefix, see :data:`MIXAMO_PREFIX`).
MIXAMO: MappingProxyType = _sided(
    {
        "hips": "Hips",
        "spine": "Spine",
        "chest": "Spine1",
        "upperChest": "Spine2",
        "neck": "Neck",
        "head": "Head",
    },
    _mixamo_side("Left"),
    _mixamo_side("Right"),
)

#: The FBX importer keeps Mixamo's namespace: ``mixamorig:Hips``, ``mixamorig1:Hips``...
MIXAMO_PREFIX = re.compile(r"^mixamorig\d*:")


def _cats_side(word: str, tag: str) -> dict:
    table = {
        "Shoulder": f"{word} shoulder",
        "UpperArm": f"{word} arm",
        "LowerArm": f"{word} elbow",
        "Hand": f"{word} wrist",
        "UpperLeg": f"{word} leg",
        "LowerLeg": f"{word} knee",
        "Foot": f"{word} ankle",
        "Toes": f"{word} toe",
        "Eye": f"Eye_{tag}",
    }
    joints = {"Thumb": ("Metacarpal", "Proximal", "Distal")}
    for finger in ("Index", "Middle", "Ring", "Little"):
        joints[finger] = ("Proximal", "Intermediate", "Distal")
    for finger, parts in joints.items():
        first = 0 if finger == "Thumb" else 1
        cats = finger if finger == "Thumb" else finger + "Finger"
        for number, part in enumerate(parts, start=first):
            table[finger + part] = f"{cats}{number}_{tag}"
    return table


#: CATS / VRChat standard names (what the CATS plugin renames a rig to).
CATS: MappingProxyType = _sided(
    {
        "hips": "Hips",
        "spine": "Spine",
        "chest": "Chest",
        "upperChest": "Upper Chest",
        "neck": "Neck",
        "head": "Head",
    },
    _cats_side("Left", "L"),
    _cats_side("Right", "R"),
)


def _prototype_side(word: str, tag: str) -> dict:
    table = {
        "Shoulder": f"shoulder_{tag}",
        "UpperArm": f"upper_arm_{tag}",
        "LowerArm": f"lower_arm_{tag}",
        "Hand": f"Hand.{tag}",
        "UpperLeg": f"upper_leg_{tag}",
        "LowerLeg": f"lower_leg_{tag}",
        "Foot": f"foot_{tag}",
        "Toes": f"{word} Toes",
    }
    # Unity-style finger names. The thumb is shifted by one like Mixamo Thumb1 and CATS
    # Thumb0: "Thumb Proximal" = VRM 1.0 ThumbMetacarpal, "Thumb Intermediate" = ThumbProximal.
    for vrm, unity in zip(
        ("Metacarpal", "Proximal", "Distal"), ("Proximal", "Intermediate", "Distal"), strict=True
    ):
        table["Thumb" + vrm] = f"{word} Thumb {unity}"
    for finger in ("Index", "Middle", "Ring", "Little"):
        for part in ("Proximal", "Intermediate", "Distal"):
            table[finger + part] = f"{word} {finger} {part}"
    return table


#: Mixed-case VRChat base rig the earlier prototype tool was built for: ``Head``,
#: ``upper_arm_L``, ``Hand.L``, ``Left Toes``, ``Left Index Proximal``. No upperChest, eyes, jaw.
PROTOTYPE: MappingProxyType = _sided(
    {
        "hips": "hips",
        "spine": "spine",
        "chest": "chest",
        "neck": "neck",
        "head": "Head",
    },
    _prototype_side("Left", "L"),
    _prototype_side("Right", "R"),
)

#: The known map: name tables tried in order, matched by exact bone name.
KNOWN_TABLES: tuple[tuple[str, MappingProxyType], ...] = (
    ("mixamo", MIXAMO),
    ("cats", CATS),
    ("prototype", PROTOTYPE),
)


def _key(table_name: str, bone_name: str) -> str:
    return MIXAMO_PREFIX.sub("", bone_name) if table_name == "mixamo" else bone_name


def match_table(table_name: str, table, bone_names) -> dict[str, str]:
    """``{humanoid bone: armature bone}`` for the names of ``table`` found in ``bone_names``.

    Exact names only (the Mixamo table also accepts the ``mixamorig:`` prefix). If a name
    occurs twice after stripping the prefix (two Mixamo namespaces in one rig), the first wins.
    """
    found: dict[str, str] = {}
    for bone_name in bone_names:
        found.setdefault(_key(table_name, bone_name), bone_name)
    return {bone: found[name] for bone, name in table.items() if name in found}


def known_map(bone_names) -> tuple[str | None, dict[str, str]]:
    """The best known table for ``bone_names``: ``(table name, map)``.

    Tables are not mixed. The one that maps the most required bones wins, then the most
    bones overall, then the earlier one in :data:`KNOWN_TABLES`. ``(None, {})`` if no
    table matches any bone.
    """
    bone_names = list(bone_names)
    best_name, best_map, best_score = None, {}, (0, 0)
    for table_name, table in KNOWN_TABLES:
        mapping = match_table(table_name, table, bone_names)
        score = (sum(bone in mapping for bone in humanoid.REQUIRED), len(mapping))
        if score > best_score:
            best_name, best_map, best_score = table_name, mapping, score
    return best_name, best_map


# --- armature pick -------------------------------------------------------------------


def skinning_armatures(mesh) -> set:
    """Armature objects that deform ``mesh``: its Armature modifiers' targets, or its parent
    when parented with type ``ARMATURE`` (the legacy way, no modifier)."""
    found = {
        modifier.object
        for modifier in mesh.modifiers
        if modifier.type == "ARMATURE" and modifier.object is not None
    }
    parent = mesh.parent
    if parent is not None and parent.type == "ARMATURE" and mesh.parent_type == "ARMATURE":
        found.add(parent)
    return {armature for armature in found if armature.type == "ARMATURE"}


def skinned_mesh_counts(objects) -> dict:
    """``{armature object: number of meshes it deforms}`` for every armature in ``objects``."""
    objects = list(objects)
    counts = {obj: 0 for obj in objects if obj.type == "ARMATURE"}
    for obj in objects:
        if obj.type == "MESH":
            for armature in skinning_armatures(obj):
                counts[armature] = counts.get(armature, 0) + 1
    return counts


def pick_armature(objects):
    """The armature with the most skinned meshes; ties go to the one with more bones, then
    to the name that sorts first. ``None`` if ``objects`` holds no armature."""
    counts = skinned_mesh_counts(objects)
    if not counts:
        return None
    return min(counts, key=lambda arm: (-counts[arm], -len(arm.data.bones), arm.name))


# --- stored map ----------------------------------------------------------------------


def _armature_data(armature):
    """Accept an armature object or its data."""
    return armature.data if getattr(armature, "type", None) == "ARMATURE" else armature


def _props(armature):
    return getattr(_armature_data(armature), PROPERTY)


def read_map(armature) -> dict[str, str]:
    """The stored map, ``{humanoid bone: armature bone}``, set entries only, in BONES order."""
    props = _props(armature)
    mapping = {}
    for bone in humanoid.BONES:
        value = getattr(props, bone)
        if value:
            mapping[bone] = value
    return mapping


def write_map(armature, mapping) -> None:
    """Replace the stored map with ``mapping``; humanoid bones not in it are cleared."""
    unknown = set(mapping) - set(humanoid.BONES)
    if unknown:
        raise KeyError(f"not humanoid bones: {sorted(unknown)}")
    props = _props(armature)
    for bone in humanoid.BONES:
        setattr(props, bone, mapping.get(bone, ""))


def valid_map(armature) -> dict[str, str]:
    """The stored map without entries whose armature bone no longer exists."""
    bones = _armature_data(armature).bones
    return {bone: name for bone, name in read_map(armature).items() if name in bones}


def missing_required(armature) -> tuple[str, ...]:
    """Required humanoid bones that are unmapped, or mapped to a bone the armature lacks."""
    return humanoid.missing_required(valid_map(armature))


def apply_known_map(armature) -> tuple[str | None, dict[str, str]]:
    """Map ``armature`` with the known tables and store the result; returns ``known_map``'s
    result. Overwrites the whole stored map."""
    table_name, mapping = known_map(bone.name for bone in _armature_data(armature).bones)
    write_map(armature, mapping)
    return table_name, mapping
