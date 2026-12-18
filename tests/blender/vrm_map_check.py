# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for mapping from the VRM add-on's humanoid data (rig/vrm_addon.py,
rig/detect.py ``armature_map``).

Needs the VRM Add-on for Blender (https://github.com/saturday06/VRM-Addon-for-Blender, MIT or
GPL-3.0-or-later) from source: set ``VRM_ADDON_DIR`` to a clone of that repository (or to its
``src/io_scene_vrm`` folder). Without it the script prints ``SKIPPED`` and
tests/test_blender.py skips it. When the clone has the add-on's test files
(``tests/resources/vrm/<version>/out/basic_armature*.vrm``), they are imported too; nothing of
the add-on is copied into this repo.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/vrm_map_check.py
(or with a Python that has the ``bpy`` module). Files go to $FAB_TEST_DIR, or a new temp folder.
"""

import importlib.util
import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "factorio_avatar_baker"
ADDON = "io_scene_vrm"


def load_package():
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


def addon_source():
    """``(add-on folder, repository folder or None)`` from $VRM_ADDON_DIR, or ``None``."""
    value = os.environ.get("VRM_ADDON_DIR")
    if not value:
        return None
    path = Path(value).resolve()
    if (path / "src" / ADDON / "__init__.py").is_file():
        return path / "src" / ADDON, path
    if (path / "__init__.py").is_file() and path.name == ADDON:
        repo = path.parents[1] if path.parent.name == "src" else None
        return path, repo
    return None


def sample_files(repo):
    """The add-on's own test files ``(VRM 0.x, VRM 1.0)`` for this Blender, or ``None``."""
    if repo is None:
        return None
    base = repo / "tests" / "resources" / "vrm"
    want = f"{bpy.app.version[0]}.{bpy.app.version[1]}"
    folders = [base / want / "out"] + sorted(base.glob("*/out"), reverse=True)
    for folder in folders:
        vrm0, vrm1 = folder / "basic_armature.vrm", folder / "basic_armature_vrm1.vrm"
        if vrm0.is_file() and vrm1.is_file():
            return vrm0, vrm1
    return None


def enable_addon(folder):
    """Link the add-on into the user add-ons folder (under $HOME) and enable it."""
    addons = Path(bpy.utils.user_resource("SCRIPTS", path="addons", create=True))
    link = addons / ADDON
    if not link.exists():
        link.symlink_to(folder, target_is_directory=True)
    bpy.utils.refresh_script_paths()
    # addon_enable, not register(): the add-on needs its preferences.
    bpy.ops.preferences.addon_enable(module=ADDON)


def disable_addon():
    bpy.ops.preferences.addon_disable(module=ADDON)


def make_armature(name, bone_names):
    data = bpy.data.armatures.new(name)
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    for index, bone_name in enumerate(bone_names):
        bone = data.edit_bones.new(bone_name)
        bone.head = (0.0, 0.0, index * 0.1)
        bone.tail = (0.0, 0.0, index * 0.1 + 0.05)
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


def snake(name):
    return "".join("_" + c.lower() if c.isupper() else c for c in name)


def vrm0_name(name):
    """VRM 1.0 name -> VRM 0.x name (thumbs only)."""
    return name.replace("ThumbProximal", "ThumbIntermediate").replace(
        "ThumbMetacarpal", "ThumbProximal"
    )


def rna_map(armature):
    """The map as the add-on itself reports it (its RNA, VRM 1.0 names); add-on enabled."""
    ext = armature.data.vrm_addon_extension
    if ext.spec_version == "0.0":
        found = {}
        for item in ext.vrm0.humanoid.human_bones:
            if item.node.bone_name:
                name = item.bone
                for old, new in (("ThumbProximal", "ThumbMetacarpal"),
                                 ("ThumbIntermediate", "ThumbProximal")):
                    if name.endswith(old):
                        name = name[: -len(old)] + new
                found[name] = item.node.bone_name
        return found
    bones = ext.vrm1.humanoid.human_bones.human_bone_name_to_human_bone()
    return {key.value: bone.node.bone_name for key, bone in bones.items() if bone.node.bone_name}


def check(condition, message, failures):
    if not condition:
        failures.append(message)


def main():
    source = addon_source()
    if source is None:
        print("SKIPPED: set VRM_ADDON_DIR to a clone of the VRM add-on to run this check")
        return 0
    addon_folder, repo = source
    os.environ["BLENDER_VRM_AUTOMATIC_LICENSE_CONFIRMATION"] = "true"

    package = load_package()
    from factorio_avatar_baker.contract import humanoid
    from factorio_avatar_baker.rig import bone_map as bm
    from factorio_avatar_baker.rig import detect
    from factorio_avatar_baker.rig.vrm_addon import vrm_addon_humanoid

    package.register()
    # read_factory_settings would disable the add-on again; read_homefile keeps it.
    bpy.ops.wm.read_homefile(use_empty=True)
    enable_addon(addon_folder)
    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_vrm_"))
    folder.mkdir(parents=True, exist_ok=True)
    failures = []
    expected = {}  # armature object name -> map, checked again without the add-on

    def map_and_check(armature, label, want):
        source, mapping = detect.apply_detected_map(armature)
        check(source == detect.VRM_ADDON, f"{label}: source {source}", failures)
        check(mapping == want, f"{label}: map {mapping} != {want}", failures)
        check(bm.read_map(armature) == want, f"{label}: stored map differs", failures)
        check(not bm.missing_required(armature), f"{label}: missing required", failures)
        expected[armature.name] = want

    # 1. The add-on's own sample files (VRM 0.x and 1.0), imported with the add-on.
    samples = sample_files(repo)
    if samples is None:
        print("note: no sample .vrm files in VRM_ADDON_DIR; only API-built maps are checked")
    else:
        for label, path in zip(("vrm0 file", "vrm1 file"), samples, strict=True):
            before = set(bpy.data.objects)
            result = bpy.ops.import_scene.vrm(filepath=str(path))
            check(result == {"FINISHED"}, f"{label}: import {result}", failures)
            armatures = [o for o in set(bpy.data.objects) - before if o.type == "ARMATURE"]
            check(len(armatures) == 1, f"{label}: {len(armatures)} armatures", failures)
            if len(armatures) != 1:
                continue
            armature = armatures[0]
            armature.name = label.replace(" ", "_")
            spec = "0.0" if label.startswith("vrm0") else "1.0"
            ext = armature.data.vrm_addon_extension
            check(ext.spec_version == spec, f"{label}: spec {ext.spec_version}", failures)
            # Rename every bone: name tables can't map them any more, the UUIDs still do.
            for index, bone in enumerate(armature.data.bones):
                bone.name = f"x{index:03d}"
            want = rna_map(armature)
            check(len(want) >= len(humanoid.REQUIRED), f"{label}: add-on map {want}", failures)
            check(set(want) <= set(humanoid.BONES), f"{label}: names {set(want)}", failures)
            if spec == "0.0":  # stored as ThumbProximal/Intermediate/Distal
                stored = {i.bone for i in ext.vrm0.humanoid.human_bones if i.node.bone_name}
                check("leftThumbIntermediate" in stored, f"{label}: thumbs {stored}", failures)
            check("leftThumbMetacarpal" in want, f"{label}: no thumb metacarpal", failures)
            map_and_check(armature, label, want)
            print(f"{label}: {len(want)} bones from the add-on's data")

    # 2. Maps built through the add-on's API on bones no name table knows.
    names = {bone: f"b{index:02d}" for index, bone in enumerate(humanoid.BONES)}
    vrm1 = make_armature("api_vrm1", list(names.values()))
    human_bones = vrm1.data.vrm_addon_extension.vrm1.humanoid.human_bones
    for bone, name in names.items():
        getattr(human_bones, snake(bone)).node.bone_name = name
    vrm1.data.bones["b00"].name = "renamed"  # hips: resolved through its UUID
    want1 = dict(names, hips="renamed")
    check(rna_map(vrm1) == want1, f"api vrm1: add-on reads {rna_map(vrm1)}", failures)
    map_and_check(vrm1, "api vrm1", want1)

    vrm0 = make_armature("api_vrm0", list(names.values()))
    ext0 = vrm0.data.vrm_addon_extension
    ext0.spec_version = "0.0"
    items = ext0.vrm0.humanoid.human_bones
    for bone, name in names.items():
        item = next((i for i in items if i.bone == vrm0_name(bone)), None) or items.add()
        item.bone = vrm0_name(bone)
        item.node.bone_name = name
    check(rna_map(vrm0) == names, f"api vrm0: add-on reads {rna_map(vrm0)}", failures)
    map_and_check(vrm0, "api vrm0", names)

    # 3. No VRM data: the name tables.
    plain = make_armature("plain", list(bm.MIXAMO.values()))
    source, mapping = detect.apply_detected_map(plain)
    check(source == "mixamo", f"plain with add-on: source {source}", failures)
    check(mapping == dict(bm.MIXAMO), "plain with add-on: map", failures)

    path = folder / "vrm_maps.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))

    # 4. Reopen without the add-on: the stored data still maps, plain still falls back.
    disable_addon()
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
    check(not hasattr(bpy.types.Armature, "vrm_addon_extension"), "add-on still on", failures)
    for name, want in expected.items():
        armature = bpy.data.objects[name]
        bm.write_map(armature, {})
        found = vrm_addon_humanoid(armature.data)
        check(found == want, f"{name} without add-on: {found} != {want}", failures)
        source, mapping = detect.apply_detected_map(armature)
        check(source == detect.VRM_ADDON, f"{name} without add-on: source {source}", failures)
        check(mapping == want, f"{name} without add-on: applied map", failures)
    source, mapping = detect.apply_detected_map(bpy.data.objects["plain"])
    check(source == "mixamo", f"plain without add-on: source {source}", failures)

    # 5. Through the operator.
    scene = bpy.context.scene
    setattr(scene, bm.SCENE_ARMATURE, bpy.data.objects["api_vrm1"])
    result = bpy.ops.factorio_avatar_baker.map_bones()
    check(result == {"FINISHED"}, f"operator: {result}", failures)
    check(bm.read_map(bpy.data.objects["api_vrm1"]) == want1, "operator: map", failures)

    package.unregister()
    if failures:
        print("FAILED:")
        for failure in failures:
            print("  -", failure)
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception:
        traceback.print_exc()
        code = 1
    sys.stdout.flush()
    sys.stderr.flush()
    # os._exit: the PyPI bpy module and the add-on's thread can hang at interpreter exit.
    os._exit(code)
