# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for the panel's bone mapping UI (ui/panel.py Avatar / Bones, ui/operators.py
set_bone and Render's poll, ui/mapping.py).

Builds the synthetic skeleton of tests/fixtures/skeleton.py twice, once with VRoid (VRM)
bone names and once with MMD names and digitigrade legs, maps each with Map Bones and then
fixes it through the panel's own operators: a bone cleared, a bone moved from another entry,
a bone renamed after mapping (stale). Render's poll stays false while a required bone is
missing. The panels are drawn into a recording layout: green/red rows, the add-on hints
while nothing is imported, the digitigrade warning.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/mapping_ui_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
"""

import importlib.util
import os
import sys
import traceback
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "factorio_avatar_baker"
OPS = "factorio_avatar_baker"
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))

import skeleton  # noqa: E402


def load_package():
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


# --- bone names ------------------------------------------------------------------------------

_FINGER_NUMBERS = {"Proximal": 1, "Intermediate": 2, "Distal": 3}
_THUMB_NUMBERS = {"Metacarpal": 1, "Proximal": 2, "Distal": 3}  # VRoid Thumb1 = metacarpal


def _split(bone):
    """``(side letter or None, part)``: ``leftUpperArm`` → ``("L", "UpperArm")``."""
    for prefix, letter in (("left", "L"), ("right", "R")):
        if bone.startswith(prefix):
            return letter, bone[len(prefix):]
    return None, bone


def _finger(part):
    """``"ThumbProximal"`` → ``("Thumb", 2)``; ``"IndexProximal"`` → ``("Index", 1)``
    (VRoid numbers)."""
    for finger in ("Thumb", "Index", "Middle", "Ring", "Little"):
        if part.startswith(finger):
            joint = part[len(finger):]
            return finger, (_THUMB_NUMBERS if finger == "Thumb" else _FINGER_NUMBERS)[joint]
    return None, None


def vroid_name(bone):
    side, part = _split(bone)
    if side is None:
        return "J_Bip_C_" + part[0].upper() + part[1:]
    if part == "Eye":
        return f"J_Adj_{side}_FaceEye"
    if part == "Toes":
        return f"J_Bip_{side}_ToeBase"
    finger, number = _finger(part)
    if finger:
        return f"J_Bip_{side}_{finger}{number}"
    return f"J_Bip_{side}_{part}"


_MMD_CENTRE = {"hips": "下半身", "spine": "上半身", "chest": "上半身2", "upperChest": "上半身3",
               "neck": "首", "head": "頭"}
_MMD_PARTS = {"Eye": "目", "Shoulder": "肩", "UpperArm": "腕", "LowerArm": "ひじ", "Hand": "手首",
              "UpperLeg": "足D", "LowerLeg": "ひざD", "Foot": "足首D", "Toes": "足先EX"}
_MMD_FINGERS = {"Thumb": "親指", "Index": "人指", "Middle": "中指", "Ring": "薬指",
                "Little": "小指"}
_WIDE = "０１２３"


def mmd_name(bone):
    side, part = _split(bone)
    if side is None:
        return _MMD_CENTRE[bone]
    prefix = "左" if side == "L" else "右"
    finger, number = _finger(part)
    if finger:
        if finger == "Thumb":
            number -= 1  # 親指０ = metacarpal
        return f"{prefix}{_MMD_FINGERS[finger]}{_WIDE[number]}"
    return prefix + _MMD_PARTS[part]


def make_rig(name, bones, expected, rename):
    """An armature from skeleton tuples, the expected humanoid bones renamed; returns
    ``(object, {humanoid bone: armature bone})``."""
    names = {old: rename(bone) for bone, old in expected.items()}
    data = bpy.data.armatures.new(name)
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    for bone_name, _parent, head, tail, deform in bones:
        bone = data.edit_bones.new(names.get(bone_name, bone_name))
        bone.head, bone.tail, bone.use_deform = head, tail, deform
    for bone_name, parent, *_ in bones:
        if parent:
            data.edit_bones[names.get(bone_name, bone_name)].parent = (
                data.edit_bones[names.get(parent, parent)]
            )
    bpy.ops.object.mode_set(mode="OBJECT")
    mesh = bpy.data.objects.new(name + "Body", bpy.data.meshes.new(name + "Body"))
    bpy.context.scene.collection.objects.link(mesh)
    mesh.modifiers.new("Armature", "ARMATURE").object = obj
    return obj, {bone: names[old] for bone, old in expected.items()}


# --- recording layout ------------------------------------------------------------------------


class Recorder:
    """Stands in for ``UILayout``: records labels (text, icon, alert) and operators."""

    def __init__(self, log, alert=False):
        self.log = log
        self.alert = alert
        self.enabled = True

    def _child(self, *_args, **_kwargs):
        return Recorder(self.log, self.alert)

    row = column = box = split = _child

    def label(self, text="", icon="NONE", **_kwargs):
        self.log.append(("label", text, icon, self.alert))

    def separator(self, **_kwargs):
        pass

    def progress(self, **_kwargs):
        pass

    def prop(self, data, name, **_kwargs):
        self.log.append(("prop", data, name))

    def operator(self, idname, text="", icon="NONE", **_kwargs):
        props = type("Props", (), {})()
        self.log.append(("operator", idname, text, icon, self.alert, props))
        return props


def draw(panel_class):
    log = []
    holder = type("Holder", (), {"layout": Recorder(log)})()
    panel_class.draw(holder, bpy.context)
    return log


def run(idname, **kwargs):
    category, name = idname.split(".")
    return getattr(getattr(bpy.ops, category), name)(**kwargs)


def render_enabled():
    return bpy.ops.factorio_avatar_baker.render.poll()


def main():
    package = load_package()
    package.register()
    from factorio_avatar_baker.contract import humanoid
    from factorio_avatar_baker.rig.bone_map import SCENE_ARMATURE, missing_required, read_map
    from factorio_avatar_baker.ui import panel

    icons = set(bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items.keys())
    errors = []

    def check(ok, message):
        if not ok:
            errors.append(message)

    def check_icons(log, stage):
        for entry in log:
            icon = entry[2] if entry[0] == "label" else entry[3] if entry[0] == "operator" else None
            check(icon is None or icon in icons, f"{stage}: no icon {icon}")

    def bone_row(bone):
        """``(label icon, label alert, button text)`` of a humanoid bone's row."""
        cls = panel.FACTORIO_AVATAR_BAKER_PT_bones
        if bone not in humanoid.REQUIRED:
            cls = panel.FACTORIO_AVATAR_BAKER_PT_optional_bones
        log = draw(cls)
        check_icons(log, f"row {bone}")
        for index, entry in enumerate(log):
            if entry[0] == "operator" and getattr(entry[5], "humanoid_bone", None) == bone:
                label = log[index - 1]
                return label[2], label[3], entry[2]
        errors.append(f"no row for {bone}")
        return None, None, None

    def fix(bone, armature_bone):
        return run(f"{OPS}.set_bone", humanoid_bone=bone, armature_bone=armature_bone)

    # --- nothing imported: add-on hints, Render off, set_bone off -----------------------------
    bpy.ops.wm.read_homefile(use_empty=True)
    log = draw(panel.FACTORIO_AVATAR_BAKER_PT_avatar)
    check_icons(log, "empty")
    labels = [e[1] for e in log if e[0] == "label"]
    check("VRM files: install VRM Add-on" in labels, f"VRM hint: {labels}")
    check("PMX files: install MMD Tools" in labels, f"PMX hint: {labels}")
    urls = [e[5].url for e in log if e[0] == "operator" and e[1] == "wm.url_open"]
    check(len(urls) == 2 and all(u.startswith("https://extensions.blender.org/") for u in urls),
          f"hint links {urls}")
    check(any(e[0] == "operator" and e[1] == f"{OPS}.find_textures" for e in log),
          "Find Textures button")
    check(not render_enabled(), "Render enabled without an armature")
    check(not bpy.ops.factorio_avatar_baker.set_bone.poll(), "set_bone without an armature")
    bones_log = draw(panel.FACTORIO_AVATAR_BAKER_PT_bones)
    check(not any(e[0] == "operator" for e in bones_log), "bone rows without an armature")

    cases = [
        ("VroidRig", {"seed": 11, "facing": "+Y"}, vroid_name, "vroid", ()),
        ("MmdRig", {"seed": 12, "facing": "-Y", "split_pelvis": True, "digitigrade": True},
         mmd_name, "mmd", ("left", "right")),
    ]
    for name, options, rename, scheme, digitigrade in cases:
        bpy.ops.wm.read_homefile(use_empty=True)
        bones, expected = skeleton.build(**options)
        rig, expected = make_rig(name, bones, expected, rename)
        scene = bpy.context.scene

        # Something is imported: no add-on hints any more.
        log = draw(panel.FACTORIO_AVATAR_BAKER_PT_avatar)
        check(not any(e[0] == "operator" and e[1] == "wm.url_open" for e in log),
              f"{name}: hints with an armature in the scene")

        check(run(f"{OPS}.map_bones") == {"FINISHED"}, f"{name}: map bones")
        check(getattr(scene, SCENE_ARMATURE) == rig, f"{name}: picked the rig")
        stored = read_map(rig)
        check(stored == expected, f"{name}: map {stored} != {expected}")
        check(render_enabled(), f"{name}: Render off with every bone mapped")

        # Green rows; optional ones too.
        for bone in ("hips", "leftUpperArm", "rightFoot", "chest", "leftThumbMetacarpal"):
            icon, alert, text = bone_row(bone)
            check(icon == panel.ICONS["found"] and not alert, f"{name} {bone}: {icon} {alert}")
            check(text == expected[bone], f"{name} {bone}: shows {text!r}")
        log = draw(panel.FACTORIO_AVATAR_BAKER_PT_avatar)
        labels = [e[1] for e in log if e[0] == "label"]
        check("All required bones mapped" in labels, f"{name}: {labels}")
        warned = [t for t in labels if t.startswith("Digitigrade legs")]
        if digitigrade:
            check(warned == [f"Digitigrade legs ({', '.join(digitigrade)})"],
                  f"{name}: digitigrade warning {warned}")
        else:
            check(not warned, f"{name}: unexpected digitigrade warning {warned}")

        # 1. Clear a required bone: red row, Render off; pick it again: green, Render on.
        check(fix("leftLowerLeg", "__unmapped__") == {"FINISHED"}, f"{name}: clear")
        check(missing_required(rig) == ("leftLowerLeg",), f"{name}: {missing_required(rig)}")
        check(not render_enabled(), f"{name}: Render on with leftLowerLeg missing")
        icon, alert, text = bone_row("leftLowerLeg")
        check(icon == panel.ICONS["missing"] and alert and text == "(none)",
              f"{name} cleared row: {icon} {alert} {text!r}")
        log = draw(panel.FACTORIO_AVATAR_BAKER_PT_avatar)
        check(any(e[0] == "label" and e[1].startswith("1 required bone(s) missing") and e[3]
                  for e in log), f"{name}: missing summary")
        check(fix("leftLowerLeg", expected["leftLowerLeg"]) == {"FINISHED"}, f"{name}: refix")
        check(render_enabled(), f"{name}: Render off after the fix")

        # 2. A wrong pick moves the bone: rightHand loses it, Render off until fixed.
        fix("leftHand", expected["rightHand"])
        stored = read_map(rig)
        check(stored.get("leftHand") == expected["rightHand"] and "rightHand" not in stored,
              f"{name}: moved {stored.get('leftHand')} / {stored.get('rightHand')}")
        check(set(missing_required(rig)) == {"rightHand"}, f"{name}: {missing_required(rig)}")
        check(not render_enabled(), f"{name}: Render on with rightHand missing")
        fix("rightHand", expected["rightHand"])  # moves it back: leftHand missing now
        check(set(missing_required(rig)) == {"leftHand"}, f"{name}: {missing_required(rig)}")
        fix("leftHand", expected["leftHand"])
        check(read_map(rig) == expected, f"{name}: map after the move round trip")
        check(render_enabled(), f"{name}: Render off after the move fix")

        # 3. A bone renamed after mapping: stale, red, shows the old name; fixed by picking
        #    the new name.
        old = expected["head"]
        rig.data.bones[old].name = "RenamedHead"
        check(not render_enabled(), f"{name}: Render on with a stale head")
        icon, alert, text = bone_row("head")
        check(icon == panel.ICONS["missing"] and alert and old in text,
              f"{name} stale row: {icon} {alert} {text!r}")
        fix("head", "RenamedHead")
        check(render_enabled(), f"{name}: Render off after fixing the stale head")
        icon, alert, text = bone_row("head")
        check(icon == panel.ICONS["found"] and text == "RenamedHead", f"{name}: {text!r}")

        # Optional bones: clear one, nothing changes for Render.
        fix("leftEye", "__unmapped__")
        icon, alert, text = bone_row("leftEye")
        check(icon == panel.ICONS["unmapped"] and not alert, f"{name} eye: {icon} {alert}")
        check(render_enabled(), f"{name}: an optional bone switched Render off")

        # The fixes are stored in the file.
        path = Path(os.environ.get("FAB_TEST_DIR") or bpy.app.tempdir) / f"{name}.blend"
        path.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(path))
        bpy.ops.wm.open_mainfile(filepath=str(path))
        rig = bpy.data.objects[name]
        stored = read_map(rig)
        check(stored.get("head") == "RenamedHead" and "leftEye" not in stored,
              f"{name}: fixes after reopening {stored}")
        check(render_enabled(), f"{name}: Render off after reopening")
        print(f"{name}: {scheme} names, {len(stored)} bones, digitigrade {digitigrade}")

    package.unregister()
    if errors:
        for message in errors:
            print("FAIL:", message)
        raise SystemExit(1)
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
