# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the humanoid map the VRM add-on stored on an armature. No bpy at import.

The VRM Add-on for Blender (https://github.com/saturday06/VRM-Addon-for-Blender) keeps its
humanoid map on the armature data as ``vrm_addon_extension``: a VRM 0.x collection and a
VRM 1.0 group, the active one chosen by ``spec_version``. Each entry stores the bone as a
UUID that matches ``bone.vrm_addon_extension.uuid``, so renamed bones still resolve.

This module reads the **stored** ID properties, not the add-on's RNA, so it works with the
add-on installed, disabled or missing. Layout and versions: ``docs/bone-mapping.md``.
"""

from ..contract import humanoid

#: The ID property the add-on stores its data under (armature data and bones).
PROPERTY = "vrm_addon_extension"

#: ``spec_version`` is an enum stored as an int: 0 = "0.0", 1 = "1.0" (the default),
#: 2 = "KHR_character" (experimental; read like 1.0).
SPEC_VRM0 = 0

#: VRM 0.x thumb names -> VRM 1.0 (the add-on migrates them the same way).
VRM0_THUMB = (("ThumbProximal", "ThumbMetacarpal"), ("ThumbIntermediate", "ThumbProximal"))

_BONES = frozenset(humanoid.BONES)


def _stored(owner):
    """The ID properties stored on an ID or bone: ``bl_system_properties_get()`` on Blender
    5.0+ (registered properties are no longer ``id[...]`` there), the owner itself on 4.5."""
    get = getattr(owner, "bl_system_properties_get", None)
    stored = get() if get is not None else owner
    return stored if stored is not None else {}


def _get(group, key, default=None):
    """``group.get(key)`` that tolerates a missing group or a non-group value."""
    get = getattr(group, "get", None)
    if get is None:
        return default
    value = get(key)
    return default if value is None else value


def vrm0_name(name: str) -> str:
    """A VRM 0.x humanoid bone name as VRM 1.0 names it (only thumbs differ)."""
    for old, new in VRM0_THUMB:
        if name.endswith(old):
            return name[: -len(old)] + new
    return name


def snake_to_camel(key: str) -> str:
    """``left_thumb_metacarpal`` -> ``leftThumbMetacarpal`` (VRM 1.0 group keys)."""
    head, *rest = key.split("_")
    return head + "".join(word.title() for word in rest)


def _uuid_to_bone(bones) -> dict[str, str]:
    mapping = {}
    for bone in bones:
        uuid = _get(_get(_stored(bone), PROPERTY), "uuid")
        if uuid:
            mapping.setdefault(uuid, bone.name)
    return mapping


def _pairs(ext) -> list[tuple[str, str]]:
    """``[(VRM 1.0 bone name, bone uuid)]`` from the group ``spec_version`` names."""
    pairs = []
    if _get(ext, "spec_version", 1) == SPEC_VRM0:
        humanoid_group = _get(_get(ext, "vrm0"), "humanoid")
        for item in _get(humanoid_group, "human_bones", ()):
            name = _get(item, "bone", "")
            uuid = _get(_get(item, "node"), "bone_uuid", "")
            if isinstance(name, str):
                pairs.append((vrm0_name(name), uuid))
    else:
        bones = _get(_get(_get(ext, "vrm1"), "humanoid"), "human_bones")
        items = getattr(bones, "items", None)
        for key, item in items() if items is not None else ():
            if hasattr(item, "get"):  # plain settings are stored next to the bones
                pairs.append((snake_to_camel(key), _get(_get(item, "node"), "bone_uuid", "")))
    return pairs


def vrm_addon_humanoid(armature_data) -> dict[str, str]:
    """``{humanoid bone: armature bone}`` the VRM add-on stored on ``armature_data``, or ``{}``.

    Keys are the names in ``contract/humanoid.py``, in ``BONES`` order. Unmapped entries,
    names outside the humanoid set and UUIDs that match no bone of this armature are dropped;
    when two entries share a bone, the first keeps it.
    """
    ext = _get(_stored(armature_data), PROPERTY)
    if not ext:
        return {}
    pairs = _pairs(ext)
    if not pairs:
        return {}
    uuid_to_bone = _uuid_to_bone(armature_data.bones)
    found: dict[str, str] = {}
    used: set[str] = set()
    for name, uuid in pairs:
        bone = uuid_to_bone.get(uuid) if uuid else None
        if name in _BONES and name not in found and bone is not None and bone not in used:
            found[name] = bone
            used.add(bone)
    return {bone: found[bone] for bone in humanoid.BONES if bone in found}
