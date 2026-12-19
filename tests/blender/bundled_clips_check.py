# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check: the bundled clips (motion/bundle.py, motion/bundled.py,
scripts/build_bundled_clips.py, the use_bundled_clips operator and its panel row).

No Quaternius files: the seven clips are made on the synthetic Quaternius-named rig of
``retarget_sources_check.py`` (the run, the idle, and a pistol aim with the right arm
straight forward) and exported to FBX, one file per clip, plus a root-motion twin
``Jog_Fwd_Loop_RM`` that must not be taken. The build script turns the folder into a
bundle; the bundle then goes onto a VRoid-named (VRM) and an MMD-named avatar.

Checks: the bundle's size and content; Use Bundled Clips greyed and the panel's note
without a bundle; one action per recipe, picked except where the user's own clip stays and
for mining; nothing of the bundle left in the file; running with a gun = running legs with
the aim's right arm forward; the jumps with the arm forward too; the hover a 12-frame
ping-pong that ends on its first pose; a second use rewrites the same actions; Preview Pose
plays a bundled pick.

Run: blender -b --factory-startup --python-exit-code 1 --python
tests/blender/bundled_clips_check.py (or with a Python that has the ``bpy`` module).
tests/test_blender.py runs it under pytest.
"""

import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy
from mathutils import Matrix, Quaternion

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
import mapping_ui_check as mapping_check  # noqa: E402
import retarget_check as base  # noqa: E402
import retarget_sources_check as sources  # noqa: E402
import skeleton  # noqa: E402

RIG = sources.UAL_SOURCE


def key_aim(obj, frames=(1, 2)):
    """The pistol aim: everything at rest but the right arm, straight forward."""
    axes = RIG.axes
    bones = obj.data.bones
    rest = {b.name: b.matrix_local.copy() for b in bones}
    out_dir = (rest[RIG["RightForeArm"]].translation
               - rest[RIG["RightArm"]].translation).normalized()
    aim = out_dir.rotation_difference(axes.forward)
    arm = {RIG["RightArm"], RIG["RightForeArm"], RIG["RightHand"]}
    for frame in frames:
        posed = {}
        for bone in bones:
            name = bone.name
            if bone.parent is None:
                chain = rest[name].copy()
            else:
                parent = bone.parent.name
                chain = posed[parent] @ rest[parent].inverted() @ rest[name]
            delta = aim if name in arm else Quaternion()
            rotation = delta @ rest[name].to_quaternion()
            matrix = Matrix.Translation(chain.translation) @ rotation.to_matrix().to_4x4()
            posed[name] = matrix
            pose_bone = obj.pose.bones[name]
            pose_bone.matrix_basis = chain.inverted() @ matrix
            pose_bone.keyframe_insert("rotation_quaternion", frame=frame)


def make_pack(folder):
    """One FBX per bundled clip (and a root-motion twin of the jog) in ``folder``."""
    from factorio_avatar_baker.motion import bundle

    bpy.ops.wm.read_homefile(use_empty=True)
    source = base.build("UAL_Armature", base.source_joints(RIG), RIG.axes)
    base.skin(source)
    source.animation_data_create()
    kinds = {bundle.IDLE: "idle", bundle.PISTOL_IDLE: "idle", bundle.PISTOL_AIM: "aim",
             bundle.JOG: "run", bundle.JUMP_START: "idle", bundle.JUMP_LAND: "idle",
             bundle.JUMP_LOOP: "idle", "Jog_Fwd_Loop_RM": "idle"}
    actions = {}
    for name, kind in kinds.items():
        action = bpy.data.actions.new(name)
        source.animation_data.action = action
        source.animation_data.action_slot = None
        if kind == "aim":
            key_aim(source)
        else:
            base.key_source(source, kind == "run", RIG)
        actions[name] = action
    for name, action in actions.items():
        base.export_clip(source, action, folder / f"{name}.fbx")


def avatar(kind):
    """A mapped VRoid- or MMD-named avatar in a fresh file."""
    bpy.ops.wm.read_homefile(use_empty=True)
    if kind == "vrm":
        bones, expected = skeleton.build(seed=3, arms="A")
        rename = mapping_check.vroid_name
    else:
        bones, expected = skeleton.build(seed=4, digitigrade=True, split_pelvis=True)
        rename = mapping_check.mmd_name
    obj, _names = mapping_check.make_rig(kind.upper(), bones, expected, rename)
    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    return obj


def character(rig, vector):
    """An armature-space vector in the rig's character axes (right, forward, up)."""
    return rig.frame.transposed() @ vector


def arm_direction(target, rig, action, frame):
    base.play(target, action, frame)
    upper = target.pose.bones[rig.map["rightUpperArm"]]
    hand = target.pose.bones[rig.map["rightHand"]]
    return character(rig, hand.head - upper.head).normalized()


def main():
    package = base.load_package()
    package.register()
    from factorio_avatar_baker.motion import bundle, bundled
    from factorio_avatar_baker.motion.actions import Rig
    from factorio_avatar_baker.motion.props import SCENE_ACTIONS
    from factorio_avatar_baker.ui import panel
    from factorio_avatar_baker.ui.props import SCENE_PREVIEW

    build_script = load_script("build_bundled_clips", ROOT / "scripts"
                                      / "build_bundled_clips.py")
    work = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_bundled_"))
    pack = work / "pack"
    pack.mkdir(parents=True, exist_ok=True)
    make_pack(pack)

    out, size = build_script.build([pack], work / "ual_clips.blend")
    print(f"bundle: {size / 1024:.0f} KB")
    assert out.is_file() and size < 1024 * 1024, size

    errors = []

    def check(ok, message):
        if not ok:
            errors.append(message)

    def labels():
        return [e[1] for e in mapping_check.draw(panel.FACTORIO_AVATAR_BAKER_PT_animations)
                if e[0] == "label"]

    def buttons():
        return {e[1] for e in mapping_check.draw(panel.FACTORIO_AVATAR_BAKER_PT_animations)
                if e[0] == "operator"}

    # --- no bundle in the build: a note, the button greyed -------------------------------
    bundled.BUNDLE_FILE = work / "missing.blend"
    target = avatar("vrm")
    check("This build has no bundled clips" in labels(), f"no-bundle note: {labels()}")
    check(f"{panel.OPS}.use_bundled_clips" not in buttons(), "button without a bundle")
    check(not bpy.ops.factorio_avatar_baker.use_bundled_clips.poll(), "poll without a bundle")

    bundled.BUNDLE_FILE = out
    check(bundle.CREDIT in labels(), f"no credit line: {labels()}")
    check(f"{panel.OPS}.use_bundled_clips" in buttons(), "no Use Bundled Clips button")

    for kind in ("vrm", "mmd"):
        target = avatar(kind)
        scene = bpy.context.scene
        picks = getattr(scene, SCENE_ACTIONS)
        own = bpy.data.actions.new("my idle")
        picks.idle = own
        before = {k: set(getattr(bpy.data, k)) for k in ("objects", "armatures", "meshes",
                                                          "collections")}
        actions_before = set(bpy.data.actions)
        check(bpy.ops.factorio_avatar_baker.use_bundled_clips.poll(), f"{kind}: poll")
        check(bpy.ops.factorio_avatar_baker.use_bundled_clips() == {"FINISHED"},
              f"{kind}: use bundled clips")
        for k, ids in before.items():
            check(set(getattr(bpy.data, k)) == ids, f"{kind}: {k} left behind")
        check(not bpy.data.libraries, f"{kind}: library left: {list(bpy.data.libraries)}")
        made = set(bpy.data.actions) - actions_before
        check({a.get(bundled.BUNDLED_KEY) for a in made} == set(bundle.RECIPES),
              f"{kind}: actions {sorted(a.name for a in made)}")
        check(picks.idle == own, f"{kind}: own idle replaced")
        check(picks.mining_with_tool is None, f"{kind}: mining picked")
        for name in bundle.RECIPES:
            if name != "idle":
                pick = getattr(picks, name)
                check(pick is not None and pick.get(bundled.BUNDLED_KEY) == name,
                      f"{kind}: {name} pick {pick}")

        rig = Rig(target)
        run_gun = picks.running_with_gun
        run = picks.running
        first, last = run_gun.frame_range
        check(last - first == base.FRAMES, f"{kind}: gun run range {run_gun.frame_range}")
        arms = [arm_direction(target, rig, run_gun, f) for f in range(int(first), int(last))]
        check(all(a.y > 0.95 for a in arms), f"{kind}: gun-run arm not forward "
              f"{min(a.y for a in arms):.3f}")
        # The legs run: the left foot moves forward and back as in the plain run.
        def foot(action, frame, target=target, rig=rig):
            base.play(target, action, frame)
            return character(rig, target.pose.bones[rig.map["leftFoot"]].head).y

        spread = max(foot(run_gun, f) for f in range(1, 25)) - min(
            foot(run_gun, f) for f in range(1, 25))
        check(spread > 0.1, f"{kind}: gun-run legs don't run ({spread:.3f})")
        check(all(abs(foot(run_gun, f) - foot(run, f)) < 1e-4 for f in (1, 7, 13, 19)),
              f"{kind}: gun-run legs differ from the run")
        plain = arm_direction(target, rig, run, 1)
        check(plain.y < 0.9, f"{kind}: plain run arm forward {tuple(plain)}")

        for name in ("take_off", "landing", "idle_with_gun_in_air"):
            action = getattr(picks, name)
            direction = arm_direction(target, rig, action, action.frame_range[0])
            check(direction.y > 0.95, f"{kind}: {name} arm {tuple(direction)}")
        hover = picks.idle_with_gun_in_air
        start, end = hover.frame_range
        check(end - start == 2 * bundle.HOVER_SLICE, f"{kind}: hover range {hover.frame_range}")
        base.play(target, hover, start)
        first_pose = [pb.matrix_basis.copy() for pb in target.pose.bones]
        base.play(target, hover, end)
        last_pose = [pb.matrix_basis.copy() for pb in target.pose.bones]
        worst = max(abs(a[i][j] - b[i][j]) for a, b in zip(first_pose, last_pose, strict=True)
                    for i in range(4) for j in range(4))
        check(worst < 1e-5, f"{kind}: hover doesn't end on its first pose ({worst})")

        # Again: the same actions, rewritten; picks unchanged.
        again = set(bpy.data.actions)
        check(bpy.ops.factorio_avatar_baker.use_bundled_clips() == {"FINISHED"}, "again")
        check(set(bpy.data.actions) == again, f"{kind}: second use made new actions")
        check(picks.running_with_gun == run_gun, f"{kind}: pick lost on the second use")

        # Preview plays a bundled pick.
        settings = getattr(scene, SCENE_PREVIEW)
        settings.tier, settings.animation, settings.frame = "mech", "take_off", 3
        check(bpy.ops.factorio_avatar_baker.preview_pose() == {"FINISHED"}, f"{kind}: preview")
        check(target.animation_data.action == picks.take_off, f"{kind}: preview action")

    package.unregister()
    if errors:
        for message in errors:
            print("FAIL:", message)
        raise SystemExit(1)
    print("ALL CHECKS PASSED", bpy.app.version_string)


def load_script(name, path):
    import importlib.util

    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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

