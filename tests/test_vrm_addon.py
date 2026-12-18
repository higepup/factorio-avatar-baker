# SPDX-License-Identifier: GPL-3.0-or-later
"""The VRM add-on map reader (rig/vrm_addon.py) and its place in detection, without Blender.

Fakes mimic the stored ID properties: Blender 4.5 reads them as ``owner[...]`` / ``.get``,
5.x through ``owner.bl_system_properties_get()``. Real files: tests/blender/vrm_map_check.py.
"""

from factorio_avatar_baker.contract import humanoid
from factorio_avatar_baker.rig import detect
from factorio_avatar_baker.rig import vrm_addon as va


class Stored(dict):
    """An ID or bone whose stored properties read like a dict (Blender 4.5)."""

    def __init__(self, name="", props=None, bones=()):
        super().__init__(props or {})
        self.name = name
        self.bones = list(bones)


class System:
    """An ID or bone whose stored properties are behind ``bl_system_properties_get`` (5.x)."""

    def __init__(self, name="", props=None, bones=()):
        self.name = name
        self.bones = list(bones)
        self._props = props

    def bl_system_properties_get(self):
        return self._props


def uuid(name):
    return f"uuid-{name}"


def make_bones(names, kind=Stored):
    return [kind(name, {va.PROPERTY: {"uuid": uuid(name)}}) for name in names]


def vrm1_ext(mapping, spec_version=None):
    bones = {"initial_automatic_bone_assignment": 0}  # plain setting stored alongside
    for vrm_name, bone in mapping.items():
        key = "".join("_" + c.lower() if c.isupper() else c for c in vrm_name)
        bones[key] = {"node": {"bone_uuid": uuid(bone) if bone else ""}}
    ext = {"vrm1": {"humanoid": {"human_bones": bones}}}
    if spec_version is not None:
        ext["spec_version"] = spec_version
    return ext


def vrm0_ext(mapping):
    items = [{"bone": name, "node": {"bone_uuid": uuid(bone)}} for name, bone in mapping.items()]
    return {"spec_version": 0, "vrm0": {"humanoid": {"human_bones": items}}}


# Armature bone names nothing in the name tables knows.
FULL = {bone: f"b{index:02d}" for index, bone in enumerate(humanoid.BONES)}
FULL_NAMES = tuple(FULL.values())


def armature(ext, names=FULL_NAMES, kind=Stored):
    props = {va.PROPERTY: ext} if ext is not None else {}
    return kind("Armature", props, make_bones(names, kind))


def test_name_conversion():
    assert va.snake_to_camel("left_thumb_metacarpal") == "leftThumbMetacarpal"
    assert va.snake_to_camel("upper_chest") == "upperChest"
    assert va.snake_to_camel("hips") == "hips"
    assert va.vrm0_name("leftThumbProximal") == "leftThumbMetacarpal"
    assert va.vrm0_name("rightThumbIntermediate") == "rightThumbProximal"
    assert va.vrm0_name("leftThumbDistal") == "leftThumbDistal"
    assert va.vrm0_name("leftIndexProximal") == "leftIndexProximal"


def test_vrm1_default_spec_version():
    # spec_version isn't stored until set: missing means "1.0".
    assert va.vrm_addon_humanoid(armature(vrm1_ext(FULL))) == FULL
    assert va.vrm_addon_humanoid(armature(vrm1_ext(FULL, spec_version=1))) == FULL


def test_vrm1_blender_5_storage():
    data = armature(vrm1_ext(FULL), kind=System)
    assert va.vrm_addon_humanoid(data) == FULL


def test_vrm0_thumbs_shift():
    vrm0 = {}
    for bone, name in FULL.items():
        if "Thumb" in bone:
            bone = bone.replace("ThumbProximal", "ThumbIntermediate")
            bone = bone.replace("ThumbMetacarpal", "ThumbProximal")
        vrm0[bone] = name
    assert va.vrm_addon_humanoid(armature(vrm0_ext(vrm0))) == FULL


def test_spec_version_picks_the_group():
    # Both groups filled, spec_version says which one is current.
    ext = vrm1_ext({"hips": "b00"})
    ext.update(vrm0_ext({"hips": "b01"}))
    assert va.vrm_addon_humanoid(armature(ext)) == {"hips": "b01"}
    ext["spec_version"] = 1
    assert va.vrm_addon_humanoid(armature(ext)) == {"hips": "b00"}


def test_uuid_resolves_renamed_bones_and_drops_unknown():
    data = armature(vrm1_ext({"hips": "b00", "spine": "b01", "head": "gone", "chest": ""}))
    data.bones[0].name = "Renamed"
    # Bone found by its stored uuid, whatever its name now is.
    data.bones[0][va.PROPERTY] = {"uuid": uuid("b00")}
    assert va.vrm_addon_humanoid(data) == {"hips": "Renamed", "spine": "b01"}


def test_no_data():
    assert va.vrm_addon_humanoid(armature(None)) == {}
    assert va.vrm_addon_humanoid(armature(None, kind=System)) == {}
    assert va.vrm_addon_humanoid(System("Armature", None)) == {}
    # Old add-on files (link_to_bone, no bone_uuid) read as unmapped.
    old = {"vrm1": {"humanoid": {"human_bones": {"hips": {"node": {"link_to_bone": 1}}}}}}
    assert va.vrm_addon_humanoid(armature(old)) == {}


def test_one_bone_per_humanoid_bone():
    data = armature(vrm0_ext({"hips": "b00", "spine": "b00", "jaw": "b02"}))
    assert va.vrm_addon_humanoid(data) == {"hips": "b00", "jaw": "b02"}


def test_armature_map_prefers_vrm_data():
    source, mapping = detect.armature_map(armature(vrm1_ext(FULL)))
    assert (source, mapping) == (detect.VRM_ADDON, FULL)


def test_armature_map_vrm_data_beats_names():
    # Bones named like Mixamo, but the VRM data maps them differently: the data wins.
    names = list(detect.bone_map.MIXAMO.values())
    vrm = dict(zip(humanoid.BONES, reversed(names), strict=False))
    data = armature(vrm1_ext(vrm), names)
    source, mapping = detect.armature_map(data)
    assert source == detect.VRM_ADDON
    assert mapping == va.vrm_addon_humanoid(data)


def test_armature_map_falls_back_to_names():
    names = list(detect.bone_map.MIXAMO.values())
    for ext in (None, vrm1_ext({})):
        source, mapping = detect.armature_map(armature(ext, names))
        assert source == "mixamo"
        assert mapping == dict(detect.bone_map.MIXAMO)


def test_partial_vrm_data_loses_to_better_names():
    # An incomplete VRM map (e.g. the add-on's own guess on a non-VRM rig) that the names
    # beat on required bones.
    names = list(detect.bone_map.MIXAMO.values())
    partial = {"hips": detect.bone_map.MIXAMO["hips"]}
    source, _ = detect.armature_map(armature(vrm1_ext(partial), names))
    assert source == "mixamo"
    # ...but wins over names that map nothing.
    source, mapping = detect.armature_map(armature(vrm1_ext({"hips": "b00"})))
    assert (source, mapping) == (detect.VRM_ADDON, {"hips": "b00"})
