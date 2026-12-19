# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for the "Factorio" sidebar tab (ui/panel.py, ui/operators.py, ui/props.py).

Registers the extension, draws every panel into a recording layout (no screen needed) and
checks each button names a registered operator and each field an existing property. Then
runs the buttons that work without a file dialog on the Mixamo-named test rig of
poses_check.py: Map Bones, Make Built-in Poses, outfit Save/Load per tier and Preview Pose,
including the timeline range for built-in and picked clips.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/panel_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
"""

import importlib.util
import math
import sys
import tempfile
import traceback
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PACKAGE = "factorio_avatar_baker"


def load(name, path, package=False):
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=[str(path.parent)] if package else None
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class Recorder:
    """Stands in for ``UILayout``: records operators and properties, ignores the rest."""

    def __init__(self, log):
        self.log = log
        self.enabled = True

    def _child(self, *_args, **_kwargs):
        return Recorder(self.log)

    row = column = box = split = _child

    def label(self, **kwargs):
        self.log.append(("label", kwargs.get("text", "")))

    def separator(self, **_kwargs):
        pass

    def progress(self, **_kwargs):
        pass

    def prop(self, data, name, **_kwargs):
        self.log.append(("prop", data, name))

    def operator(self, idname, **_kwargs):
        self.log.append(("operator", idname))

        class Props:  # accepts the button's operator properties
            pass

        return Props()


def draw_all(panel_module, context):
    log = []
    for cls in panel_module._CLASSES:
        holder = type("Holder", (), {"layout": Recorder(log)})()
        cls.draw(holder, context)
    return log


def operator_exists(idname):
    category, name = idname.split(".")
    try:
        getattr(getattr(bpy.ops, category), name).get_rna_type()
    except (AttributeError, KeyError):
        return False
    return True


def run(idname, **kwargs):
    category, name = idname.split(".")
    return getattr(getattr(bpy.ops, category), name)(**kwargs)


def add_cube(name):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def main():
    package = load(PACKAGE, ROOT / "__init__.py", package=True)
    poses_check = load("poses_check", HERE / "poses_check.py")
    package.register()
    from factorio_avatar_baker.motion.actions import Rig
    from factorio_avatar_baker.motion.props import GUN_HOLD, SCENE_ACTIONS
    from factorio_avatar_baker.output.mod import write_mod
    from factorio_avatar_baker.render import scene as render_scene
    from factorio_avatar_baker.rig.bone_map import SCENE_ARMATURE
    from factorio_avatar_baker.ui import panel
    from factorio_avatar_baker.ui import render as render_ui
    from factorio_avatar_baker.ui.props import SCENE_OUTPUT, SCENE_PREVIEW

    scene = bpy.context.scene
    errors = []

    def check(ok, message):
        if not ok:
            errors.append(message)

    # --- panels: registered in the Factorio tab, every button and field exists ----------
    for cls in panel._CLASSES:
        check(hasattr(bpy.types, cls.__name__), f"{cls.__name__} not registered")
        check(cls.bl_category == "Factorio", f"{cls.__name__} not in the Factorio tab")
        check(cls.bl_space_type == "VIEW_3D" and cls.bl_region_type == "UI", cls.__name__)

    def check_draw(stage):
        log = draw_all(panel, bpy.context)
        ops = {entry[1] for entry in log if entry[0] == "operator"}
        for idname in sorted(ops):
            check(operator_exists(idname), f"{stage}: no operator {idname}")
        for _kind, data, name in (e for e in log if e[0] == "prop"):
            check(hasattr(data, name), f"{stage}: no property {name} on {data}")
        return ops

    ops = check_draw("empty scene")
    expected = {
        "factorio_avatar_baker.make_factorio_copy",
        "factorio_avatar_baker.find_textures",
        "factorio_avatar_baker.map_bones",
        "factorio_avatar_baker.make_builtin_poses",
        "factorio_avatar_baker.import_clips",
        "factorio_avatar_baker.save_outfit",
        "factorio_avatar_baker.load_outfit",
        "factorio_avatar_baker.preview_pose",
        "factorio_avatar_baker.check_fit",
        "factorio_avatar_baker.render",
        "factorio_avatar_baker.write_mod",
        "factorio_avatar_baker.export_zip",
        "wm.url_open",  # VRM / PMX add-on hints: nothing imported yet
    }
    from factorio_avatar_baker.motion import bundled
    if bundled.available():  # the bundled clips' button (and its credit link)
        expected.add("factorio_avatar_baker.use_bundled_clips")
    check(ops == expected, f"panel buttons {sorted(ops)}")
    drawn = {e[2] for e in draw_all(panel, bpy.context) if e[0] == "prop"}
    check(GUN_HOLD in drawn, "no gun hold choice in the Animations panel")
    hold = getattr(getattr(scene, SCENE_ACTIONS), GUN_HOLD)
    check(hold == "pistol", f"gun hold default {hold!r}")

    # --- no bundled clips in the build: the Animations panel says so ---------------------
    if not bundled.available():
        notes = [e[1] for e in draw_all(panel, bpy.context) if e[0] == "label"]
        check("This build has no bundled clips" in notes, "no note about bundled clips")

    # --- look: Original materials by default, Clean toon and outline from the panel -------
    from factorio_avatar_baker.render import toon
    output = getattr(scene, SCENE_OUTPUT)
    check({"look", "outline"} <= drawn, "no look / outline rows in Render")
    check((output.look, output.outline) == ("original", False),
          f"look defaults {output.look!r}, {output.outline!r}")
    toon_cube = add_cube("ToonCube")
    toon_cube.data.materials.append(bpy.data.materials.new("Skin"))
    output.look = "clean_toon"
    check(toon.applied(scene) == {"look": "clean_toon", "outline": False},
          f"clean toon not applied: {toon.applied(scene)}")
    check(toon_cube.material_slots[0].material.name.startswith("FAB Toon"),
          f"slot {toon_cube.material_slots[0].material.name}")
    output.outline = True
    check(toon.applied(scene) == {"look": "clean_toon", "outline": True}, "outline not applied")
    check(scene.get(toon.LOOK_KEY) == "clean_toon" and scene.get(toon.OUTLINE_KEY) is True,
          "look not stored on the scene for the workers")
    output.look = "original"
    check(toon.applied(scene) == {"look": "original", "outline": False}, "original not back")
    check(toon_cube.material_slots[0].material.name == "Skin", "original material not back")
    check(output.outline, "outline choice forgotten while Original")
    output.outline = False
    bpy.data.objects.remove(toon_cube)

    # --- quality and resolution: defaults Fast and 1×; a switch from a written mod warns ---
    check({"quality", "resolution"} <= drawn, "no quality / resolution rows in Render")
    check((output.quality, output.resolution) == ("FAST", "1"),
          f"defaults {output.quality!r}, {output.resolution!r}")

    def labels():
        return [e[1] for e in draw_all(panel, bpy.context) if e[0] == "label"]

    mods = Path(tempfile.mkdtemp(prefix="fab_panel_mods_"))
    output.character_name, output.output_dir = "Nova", str(mods)
    check(not any("version goes up" in t for t in labels()), "warning before any mod")
    write_mod(render_ui.mod_spec("Nova"), mods / "nova-character")
    check(not any("version goes up" in t for t in labels()), "warning at the same resolution")
    output.resolution = "2"
    check(any("version goes up" in t for t in labels()), f"no 2× warning: {labels()}")
    output.resolution = "1"
    output.character_name, output.output_dir = "", "//factorio_mods"

    # --- preview without an armature is refused ------------------------------------------
    try:
        result = run("factorio_avatar_baker.preview_pose")
        check(result == {"CANCELLED"}, f"preview without armature: {result}")
    except RuntimeError:
        pass  # reported as an error: fine

    # --- rig buttons -------------------------------------------------------------------
    rig = poses_check.make_rig()
    body = add_cube("Body2")
    jacket = add_cube("Jacket")
    check(run("factorio_avatar_baker.map_bones") == {"FINISHED"}, "map bones")
    check(getattr(scene, SCENE_ARMATURE) == rig, "map bones picked the rig")
    check(run("factorio_avatar_baker.make_builtin_poses") == {"FINISHED"}, "built-in poses")
    ops = check_draw("mapped rig")
    check("factorio_avatar_baker.set_bone" in ops, "no bone rows after Map Bones")
    # with an armature the add-on hints go; the bundled clips' credit link stays
    check(("wm.url_open" in ops) == bundled.available(),
          "add-on hints with an armature in the scene")

    # --- outfits -------------------------------------------------------------------------
    jacket.hide_set(True)
    check(run("factorio_avatar_baker.save_outfit", tier="none") == {"FINISHED"}, "save none")
    jacket.hide_set(False)
    check(run("factorio_avatar_baker.save_outfit", tier="power") == {"FINISHED"}, "save power")
    run("factorio_avatar_baker.load_outfit", tier="none")
    check(not jacket.visible_get() and body.visible_get(), "load none hides the jacket")
    run("factorio_avatar_baker.load_outfit", tier="power")
    check(jacket.visible_get(), "load power shows the jacket")
    run("factorio_avatar_baker.load_outfit", tier="heavy")  # nothing saved → No armor
    check(not jacket.visible_get(), "load heavy falls back to No armor")
    check_draw("outfits saved")

    # --- preview: built-in loop, stale timeline and preview range -----------------------
    settings = getattr(scene, SCENE_PREVIEW)
    scene.frame_start, scene.frame_end = 1, 250
    scene.use_preview_range = True
    scene.frame_preview_start, scene.frame_preview_end = 100, 103
    settings.tier = "none"
    settings.animation = "running"
    settings.facing = "S"
    settings.frame = 5
    check(run("factorio_avatar_baker.preview_pose") == {"FINISHED"}, "preview running")
    action = rig.animation_data.action
    check(action is not None and action.get("fab_builtin") == "running", f"action {action}")
    check(
        (scene.frame_start, scene.frame_end) == (1, 22),
        f"timeline {scene.frame_start}–"
        f"{scene.frame_end}, want 1–22 (22-frame loop, end = start pose)",
    )
    check(not scene.use_preview_range, "stale preview range left on")
    check(scene.frame_start <= scene.frame_current <= scene.frame_end, "current frame outside")
    own = render_scene.own_objects(scene)
    check(scene.camera is not None and scene.camera == own.get("camera"), "sprite camera")
    check(not jacket.visible_get(), "preview applied the No armor outfit")
    forward = rig.matrix_world.to_3x3() @ Rig(rig).frame.col[1]
    forward.normalize()
    check(forward.y < -0.99, f"facing south (towards the camera): forward {tuple(forward)}")

    # Playback covers the clip: the whole pose keeps changing up to the timeline's last frame
    # (no freeze; key poses at the stride ends may hold for a frame), every timeline frame is
    # inside the action's keys, and the wrap doesn't show the seam pose twice.
    bones = list(rig.pose.bones)

    def pose_at(frame):
        scene.frame_set(frame)
        return [b.matrix.copy() for b in bones]

    def differs(a, b):
        return any(
            abs(m[r][c] - n[r][c]) > 1e-4
            for m, n in zip(a, b, strict=True)
            for r in range(4)
            for c in range(4)
        )

    poses = [pose_at(f) for f in range(scene.frame_start, scene.frame_end + 1)]
    held = [
        scene.frame_start + i
        for i, (a, b) in enumerate(zip(poses, poses[1:], strict=False))
        if not differs(a, b)
    ]
    check(len(held) <= 2, f"pose holds after frames {held}")
    check(differs(poses[-1], poses[-3]), "pose frozen at the end of the timeline")
    start, end = action.frame_range
    check(start <= scene.frame_start and scene.frame_end < end, "timeline outside the clip")
    check(differs(poses[-1], poses[0]), "loop shows the seam pose twice")
    check(not differs(pose_at(int(end)), poses[0]), "built-in loop end isn't its start pose")

    # Facing persists and is absolute: previewing again keeps south; north turns away.
    settings.facing = "N"
    run("factorio_avatar_baker.preview_pose")
    forward = rig.matrix_world.to_3x3() @ Rig(rig).frame.col[1]
    forward.normalize()
    check(forward.y > 0.99, f"facing north: forward {tuple(forward)}")

    # --- preview: once-only on the mech tier --------------------------------------------
    settings.tier = "mech"
    settings.animation = "take_off"
    settings.frame = 99  # past the end: shows the last frame
    check(run("factorio_avatar_baker.preview_pose") == {"FINISHED"}, "preview take_off")
    check((scene.frame_start, scene.frame_end) == (1, 16), "once-only timeline")
    check(scene.frame_current == 16, f"last frame shown, got {scene.frame_current}")

    # Tier switch to one without the picked animation falls back to its first one.
    settings.tier = "mech"
    settings.animation = "idle_with_gun"
    settings.tier = "none"  # none has idle_with_gun too: kept
    check(settings.animation == "idle_with_gun", f"pick kept: {settings.animation!r}")

    # --- preview: a picked clip in its own frame numbers (the prototype's freeze) -------
    clip = action.copy()
    clip.name = "mx_test_clip"
    for key in [k for k in clip.keys() if k.startswith("fab_")]:
        del clip[key]
    clip.use_frame_range = True
    clip.frame_start, clip.frame_end = 0.0, 40.0
    getattr(scene, SCENE_ACTIONS).running = clip
    scene.frame_start, scene.frame_end = 1, 250
    settings.tier = "heavy"
    settings.animation = "running"
    settings.frame = 0
    check(run("factorio_avatar_baker.preview_pose") == {"FINISHED"}, "preview clip")
    check(rig.animation_data.action == clip, "picked clip plays")
    check(
        (scene.frame_start, scene.frame_end) == (0, 39),
        f"clip timeline {scene.frame_start}–{scene.frame_end}, want 0–39",
    )
    check(scene.frame_current == 0, f"clip frame 0 at {scene.frame_current}")
    check(math.isclose(clip.frame_range[1], 40.0), "clip range untouched")

    package.unregister()
    check(not hasattr(bpy.types.Scene, SCENE_PREVIEW), "preview settings left registered")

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
    import os

    os._exit(code)
