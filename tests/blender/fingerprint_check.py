# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check of the stamp's content fingerprint (render/fingerprint.py, decision 0027).

The test rig of passes_check.py gets a shape key, a material with an image texture read
from a file, built-in poses and a render scene, saved as a working copy. Then:

- unchanged: the same token per unit when computed again, after Ctrl+S, after reopening
  the file, after Preview Pose (which turns the armature, sets an action, the timeline and
  a look) and after changing the mod name and title;
- changed: a shape key's points, a shape-key value (no look saved), a saved outfit (only
  its tier), a picked action and one of its keys (only that animation), the file's tail
  pose (only the animations whose action doesn't key the tail), the gun hold (only the
  gun animations, before and after their actions are made), the texture file, the
  material colour, the bone map, clean toon and its outline each give new tokens to
  exactly the units they show; setting Original again, the outline under Original and
  switching back to Original keep them;
- a value Preview Pose's action left on a channel it keys is not the file's pose.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/fingerprint_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
"""

import importlib.util
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

import bpy
from mathutils import Quaternion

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


def main():
    package = load(PACKAGE, ROOT / "__init__.py", package=True)
    poses_check = load("fab_poses_check", HERE / "poses_check.py")
    passes_check = load("fab_passes_check", HERE / "passes_check.py")
    from factorio_avatar_baker.motion import poses
    from factorio_avatar_baker.motion.actions import FILE_POSE, action_fcurves, write_curves
    from factorio_avatar_baker.motion.props import GUN_HOLD, SCENE_ACTIONS
    from factorio_avatar_baker.render import fingerprint, look, workers
    from factorio_avatar_baker.render import scene as render_scene
    from factorio_avatar_baker.rig.bone_map import PROPERTY
    from factorio_avatar_baker.ui.props import SCENE_OUTPUT, SCENE_PREVIEW

    package.register()
    assert {SCENE_OUTPUT, SCENE_PREVIEW, SCENE_ACTIONS} == fingerprint.SCENE_SETTINGS
    assert fingerprint._FILE_POSE == FILE_POSE
    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_print_"))
    folder.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    rig = poses_check.make_rig()
    passes_check.add_body(rig)
    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    assert bpy.ops.factorio_avatar_baker.make_builtin_poses() == {"FINISHED"}
    body = max((o for o in scene.objects if o.type == "MESH"), key=lambda o: o.name)
    body_name = body.name
    body.shape_key_add(name="Basis")
    smile = body.shape_key_add(name="Smile")
    smile.data[0].co.z += 0.01
    texture_path = folder / "skin.png"
    image = bpy.data.images.new("Skin", 4, 4)
    image.filepath_raw = str(texture_path)
    image.file_format = "PNG"
    image.save()
    material = bpy.data.materials.new("Skin")
    material.use_nodes = True
    node = material.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = image
    bsdf = material.node_tree.nodes["Principled BSDF"]
    material.node_tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
    body.data.materials.append(material)
    render_scene.build(scene, rig)
    settings = getattr(scene, SCENE_OUTPUT)
    settings.character_name = "Test Bot"
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "avatar.blend"))
    assert bpy.ops.factorio_avatar_baker.make_factorio_copy() == {"FINISHED"}
    blend = bpy.data.filepath

    units = workers.select_units()

    def tokens():
        started = time.monotonic()
        source = fingerprint.unit_sources(bpy.context.scene)
        result = {unit: source(unit) for unit in units}
        return result, time.monotonic() - started

    def changed(before, after):
        return {u for u in units if before[u] != after[u]}

    first, seconds = tokens()
    print(f"{len(units)} units, {len(set(first.values()))} tokens, {seconds:.2f} s")
    assert len({first[u] for u in units if u.tier == "mech"}) > 1, "one token for all"
    assert tokens()[0] == first, "not deterministic"

    # --- nothing visible changes ---------------------------------------------------------------
    bpy.ops.wm.save_mainfile()
    assert tokens()[0] == first, "Ctrl+S changed the tokens"
    bpy.ops.wm.open_mainfile(filepath=blend)
    assert tokens()[0] == first, "reopening changed the tokens"

    scene = bpy.context.scene
    preview = getattr(scene, SCENE_PREVIEW)
    preview.tier = "heavy"
    preview.animation = "running"
    preview.facing = "E"
    preview.frame = 7
    assert bpy.ops.factorio_avatar_baker.preview_pose() == {"FINISHED"}
    preview.tier = "mech"
    preview.animation = "idle_with_gun_in_air"
    assert bpy.ops.factorio_avatar_baker.preview_pose() == {"FINISHED"}
    settings = getattr(scene, SCENE_OUTPUT)
    settings.mod_name = "another-name"
    settings.title = "Another title"
    settings.workers = 5
    settings.look = "original"  # writes the look keys, changes no pixel
    settings.outline = True  # remembered for clean toon, no outline under Original
    bpy.ops.wm.save_mainfile()
    assert changed(first, tokens()[0]) == set(), "Preview Pose or names changed tokens"
    bpy.ops.wm.open_mainfile(filepath=blend)
    assert changed(first, tokens()[0]) == set(), "reopened after Preview Pose"

    # --- shape keys ----------------------------------------------------------------------------
    scene = bpy.context.scene
    body = bpy.data.objects[body_name]
    key = body.data.shape_keys.key_blocks["Smile"]
    key.data[1].co.x += 0.02
    now = tokens()[0]
    assert changed(first, now) == set(units), "shape key points"
    key.value = 0.5  # no look saved: every tier renders the current values
    after = tokens()[0]
    assert changed(now, after) == set(units), "shape key value without a look"

    # --- outfits: only the saved tier ----------------------------------------------------------
    assert bpy.ops.factorio_avatar_baker.save_outfit(tier="heavy") == {"FINISHED"}
    look_saved = tokens()[0]
    assert changed(after, look_saved) == set(), "the same look saved changed tokens"
    look.set_visible(body, False)
    assert bpy.ops.factorio_avatar_baker.save_outfit(tier="heavy") == {"FINISHED"}
    look.set_visible(body, True)  # the tiers without a look render it as it is
    hidden = tokens()[0]
    assert changed(look_saved, hidden) == {u for u in units if u.tier == "heavy"}, "outfit"
    key.value = 0.9  # heavy has a look: its value is the saved one
    values = tokens()[0]
    assert changed(hidden, values) == {u for u in units if u.tier != "heavy"}, "look value"

    # --- actions: only the animation -----------------------------------------------------------
    rig = render_scene.armature_of(scene)
    builtin = next(a for a in bpy.data.actions if a.get("fab_builtin") == "running")
    picked = builtin.copy()
    picked.name = "Picked run"
    for k in ("fab_builtin", "fab_armature"):
        if k in picked:
            del picked[k]
    running = poses.SHARED.get("running", "running")
    setattr(getattr(scene, SCENE_ACTIONS), running, picked)
    run_units = {u for u in units if poses.SHARED.get(u.animation, u.animation) == running}
    assert run_units
    pick = tokens()[0]
    assert changed(values, pick) == run_units, "picking an action"
    fcurve = action_fcurves(picked)[0]
    fcurve.keyframe_points[0].co.y += 0.3
    keyed = tokens()[0]
    assert changed(pick, keyed) == run_units, "a key of the picked action"

    # --- the file's pose: the animations whose action leaves the channel unkeyed ---------------
    wag = bpy.data.actions.new("Tail wag")
    slot = wag.slots.new(id_type="OBJECT", name=rig.name)
    tail = rig.pose.bones["Tail"]
    assert tail.rotation_mode == "QUATERNION"
    write_curves(wag, slot, {('pose.bones["Tail"].rotation_quaternion', i):
                             ("Tail", [(1.0, v), (10.0, v)]) for i, v in enumerate((1, 0, 0, 0))})
    idle = poses.SHARED.get("idle", "idle")
    setattr(getattr(scene, SCENE_ACTIONS), idle, wag)
    idle_units = {u for u in units if poses.SHARED.get(u.animation, u.animation) == idle}
    assert idle_units and not idle_units & run_units
    wagged = tokens()[0]
    assert changed(keyed, wagged) == idle_units, "picking the tail action"
    tail.rotation_quaternion = Quaternion((1.0, 0.0, 0.0), 0.4)
    tail_posed = tokens()[0]
    assert changed(wagged, tail_posed) == set(units) - idle_units, "the file's tail pose"
    # Preview Pose's action is still assigned: what it leaves on the channels it keys, also
    # when played to another frame, isn't the file's pose (the remembered one is).
    assert rig.animation_data.action.get("fab_builtin") and rig.get(FILE_POSE) is not None
    scene.frame_set(scene.frame_current + 1)
    assert changed(tail_posed, tokens()[0]) == set(), "a keyed channel's leftover value"
    # A hand edit of such a channel is the file's pose (#90): the animations whose action
    # leaves it unkeyed (the tail action) re-render. Put back, nothing changed.
    spine = rig.pose.bones["mixamorig:Spine"]
    played = tuple(spine.rotation_quaternion)
    spine.rotation_quaternion = Quaternion((0.0, 1.0, 0.0), 0.3)
    assert changed(tail_posed, tokens()[0]) == idle_units, "a hand edit of a keyed channel"
    spine.rotation_quaternion = played
    assert changed(tail_posed, tokens()[0]) == set(), "the hand edit undone"
    keyed = tail_posed

    # --- gun hold: only the gun animations ------------------------------------------------------
    actions_settings = getattr(scene, SCENE_ACTIONS)
    gun_units = {u for u in units
                 if poses.SHARED.get(u.animation, u.animation) in poses.GUN_ANIMATIONS}
    assert gun_units and gun_units != set(units)
    setattr(actions_settings, GUN_HOLD, poses.RIFLE)
    rifle_unmade = tokens()[0]
    assert changed(keyed, rifle_unmade) == gun_units, "rifle hold, actions not made yet"
    assert bpy.ops.factorio_avatar_baker.make_builtin_poses() == {"FINISHED"}
    rifle_made = tokens()[0]
    assert changed(rifle_unmade, rifle_made) == gun_units, "making the rifle actions"
    setattr(actions_settings, GUN_HOLD, poses.PISTOL)
    assert tokens()[0] == keyed, "back to the pistol hold"
    setattr(actions_settings, GUN_HOLD, poses.RIFLE)
    assert tokens()[0] == rifle_made, "rifle hold again"
    setattr(actions_settings, GUN_HOLD, poses.PISTOL)

    # --- texture file, material, bone map -----------------------------------------------------
    time.sleep(0.05)
    image = bpy.data.images["Skin"]
    image.pixels[0] = 0.25
    image.save()
    textured = tokens()[0]
    assert changed(keyed, textured) == set(units), "texture file"

    # --- the texture path's spelling (Windows saves "//a/b.png" as "//a\b.png") ---------------
    image.filepath = "//skin.png"
    spelled = tokens()[0]
    image.filepath = "//./skin.png"
    assert tokens()[0] == spelled, "'//./' changed the tokens"
    real_abspath = bpy.path.abspath
    # Linux reads a backslash as part of the name; resolve it the way Windows does, so only
    # the hashed path string differs, not the file found.
    bpy.path.abspath = lambda path, **kw: real_abspath(path.replace("\\", "/"), **kw)
    try:
        image.filepath = "//.\\skin.png"
        assert tokens()[0] == spelled, "a backslash changed the tokens"
    finally:
        bpy.path.abspath = real_abspath
    image.filepath = "//other.png"
    assert changed(spelled, tokens()[0]) == set(units), "another texture file"
    image.filepath = "//skin.png"
    image.reload()
    textured = tokens()[0]
    material = bpy.data.materials["Skin"]
    material.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.123
    rough = tokens()[0]
    assert changed(textured, rough) == set(units), "material"
    bone_map = getattr(rig.data, PROPERTY)
    names = [p.identifier for p in bone_map.bl_rna.properties if p.identifier != "rna_type"]
    filled = next(n for n in names if getattr(bone_map, n))
    setattr(bone_map, filled, "")
    assert changed(rough, tokens()[0]) == set(units), "bone map"

    # --- material look -------------------------------------------------------------------------
    unmapped = tokens()[0]
    body = bpy.data.objects[body_name]
    originals = [slot.material for slot in body.material_slots]
    assert originals and all(originals), originals
    settings = getattr(bpy.context.scene, SCENE_OUTPUT)
    settings.outline = False
    settings.look = "clean_toon"
    toon_tokens = tokens()[0]
    assert changed(unmapped, toon_tokens) == set(units), "clean toon"
    settings.outline = True
    assert changed(toon_tokens, tokens()[0]) == set(units), "outline"
    settings.look = "original"
    assert [slot.material for slot in body.material_slots] == originals
    assert tokens()[0] == unmapped, "back to Original materials changed tokens"
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)
    sys.stdout.flush()
    os._exit(0)
