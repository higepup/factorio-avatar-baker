# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for the crop-box fit check (render/fit.py) and its panel parts.

The Mixamo-named test rig of poses_check.py with the box body of passes_check.py and a
skinned tail (armature modifier, weighted to the unmapped bone "Tail"). A long, low tail
sticks out of idle's colour box at the bottom when the avatar faces north (the tail then
points at the camera); the check must name idle, north and the overflow that Blender's own
camera gives. ``fit.steps`` (the modal Check Fit) gives the same issues, one step per
evaluation, and puts the scene back when closed halfway (Esc). A short tail fits: no issues.
The scene's pose, action, frame and looks are put back; Check Fit fills the panel's lines
and Render stays enabled; the overlay's draw handler registers and unregisters.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/fit_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
"""

import importlib.util
import math
import os
import sys
import time
import traceback
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PACKAGE = "factorio_avatar_baker"

#: Tail root and tips in world metres with the rig at rest (facing south, -Y: behind is +Y).
TAIL_ROOT = (0.0, 0.10, 0.93)
LONG_TIP = (0.0, 0.90, 0.32)  # facing north: towards the camera, below idle's box (32 px)
SHORT_TIP = (0.0, 0.40, 0.60)
HALF = 0.02


def load(name, path, package=False):
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=[str(path.parent)] if package else None
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def tail_vertices(tip):
    """A thin box from the tail root to ``tip``: 4 corners at each end."""
    verts = []
    for end in (TAIL_ROOT, tip):
        x, y, z = end
        verts += [(x + dx, y, z + dz) for dx in (-HALF, HALF) for dz in (-HALF, HALF)]
    return verts


def add_tail(rig, tip):
    mesh = bpy.data.meshes.new("Tail")
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    mesh.from_pydata(tail_vertices(tip), [], faces)
    obj = bpy.data.objects.new("TailMesh", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = rig
    obj.matrix_parent_inverse = rig.matrix_world.inverted()
    group = obj.vertex_groups.new(name="Tail")
    group.add(list(range(len(mesh.vertices))), 1.0, "REPLACE")
    obj.modifiers.new("Armature", "ARMATURE").object = rig
    return obj


def set_tip(obj, tip):
    for vertex, co in zip(obj.data.vertices, tail_vertices(tip), strict=True):
        vertex.co = co
    obj.data.update()


def camera_overflow(scene, obj, box):
    """How far ``obj``'s evaluated vertices reach below ``box``, measured through Blender's
    own camera (``world_to_camera_view``), not ``contract.camera.project``."""
    from bpy_extras.object_utils import world_to_camera_view
    from factorio_avatar_baker.render import scene as render_scene

    full = render_scene.full_box()
    camera = render_scene.own_objects(scene)[render_scene.CAMERA]
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    lowest = -math.inf
    for vertex in mesh.vertices:
        ndc = world_to_camera_view(scene, camera, evaluated.matrix_world @ vertex.co)
        lowest = max(lowest, full.top + (1.0 - ndc.y) * full.height)
    evaluated.to_mesh_clear()
    return lowest - box.bottom


def same(a, b, tol=1e-6):
    return all(abs(a[r][c] - b[r][c]) <= tol for r in range(4) for c in range(4))


def main():
    package = load(PACKAGE, ROOT / "__init__.py", package=True)
    poses_check = load("fab_poses_check", HERE / "poses_check.py")
    passes_check = load("fab_passes_check", HERE / "passes_check.py")
    from factorio_avatar_baker.contract.animations import MAIN, animation
    from factorio_avatar_baker.render import fingerprint, fit, passes, workers
    from factorio_avatar_baker.render import scene as render_scene
    from factorio_avatar_baker.ui import overlay
    from factorio_avatar_baker.ui import render as render_ui

    package.register()
    assert overlay.registered(), "the overlay draw handler is added on register"
    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    rig = poses_check.make_rig()
    passes_check.add_body(rig)
    tail = add_tail(rig, LONG_TIP)
    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    from factorio_avatar_baker.rig.bone_map import read_map

    assert not {"Tail", "TailTip"} & set(read_map(rig).values()), "the tail stays unmapped"
    render_scene.build(scene, rig)
    passes.setup(scene)  # camera framed on full_box(), for camera_overflow

    # What the check must put back: an action playing, a frame, the heading.
    with passes.posed(scene, "none", "mining_with_tool", 3, 2):
        pass
    scene.frame_set(7)
    rig.animation_data.action = None  # a pose by hand, no action playing
    rig.pose.bones["mixamorig:LeftForeArm"].rotation_quaternion = (0.9, 0.3, 0.2, 0.1)
    base = rig.matrix_world.copy()
    action_before = rig.animation_data.action
    pose_before = {bone.name: bone.matrix_basis.copy() for bone in rig.pose.bones}
    visible_before = {obj.name: obj.visible_get() for obj in scene.objects}
    actions_before = set(bpy.data.actions.keys())
    units = workers.select_units()
    source = fingerprint.unit_sources(scene)
    tokens_before = [source(unit) for unit in units]

    started = time.perf_counter()
    issues = fit.check(scene)
    seconds = time.perf_counter() - started
    lines = fit.summary(issues)
    print(f"long tail: {len(issues)} issue(s) in {seconds:.2f} s")
    for line in lines:
        print("  ", line)
    for issue in issues:
        print("  ", issue)

    def assert_put_back():
        """Frame, heading, action, pose, visibility, actions and source token as before."""
        assert scene.frame_current == 7, scene.frame_current
        assert same(rig.matrix_world, base)
        assert rig.animation_data.action == action_before
        for bone in rig.pose.bones:
            assert same(bone.matrix_basis, pose_before[bone.name]), \
                f"{bone.name} pose not put back"
        assert {obj.name: obj.visible_get() for obj in scene.objects} == visible_before
        assert set(bpy.data.actions.keys()) == actions_before, "built-in actions it made stay"
        now = fingerprint.unit_sources(scene)
        assert [now(unit) for unit in units] == tokens_before, "the check changed the token"

    assert_put_back()

    # The modal button runs fit.steps in slices: one step per evaluation, the same result.
    run = fit.steps(scene)
    progress = []
    try:
        while True:
            progress.append(next(run))
    except StopIteration as done:
        sliced = done.value
    total = progress[0][1]
    assert progress == [(i, total) for i in range(1, total + 1)], progress
    assert sliced == issues, "fit.steps differs from fit.check"
    assert_put_back()
    # Esc closes the generator halfway: the scene is put back all the same.
    run = fit.steps(scene)
    for _ in range(3):
        next(run)
    assert rig.animation_data.action != action_before, "posed between two steps"
    run.close()
    assert_put_back()
    print(f"steps: {total} evaluations, the same {len(sliced)} issue(s)")

    assert issues, "a long tail must stick out"
    assert {(i.animation, i.layer) for i in issues} == {("idle", MAIN)}, issues
    assert {i.direction for i in issues} == {0}, "only facing north points the tail down"
    assert {i.tier for i in issues} == {"none", "heavy", "power"}, issues
    assert all(i.part == "Tail" and i.side == "bottom" for i in issues), issues
    worst = max(issues, key=lambda i: i.pixels)
    assert 3.0 < worst.pixels < 12.0, worst

    # The same overflow through Blender's camera, at the reported frame and direction.
    box = animation("none", "idle").boxes[MAIN]
    with passes.posed(scene, "none", "idle", worst.direction, worst.frame):
        measured = camera_overflow(scene, tail, box)
        now, crossed = fit.current_overflow(scene, box)
    assert abs(measured - worst.pixels) < 0.05, (measured, worst.pixels)
    assert abs(now.bottom - worst.pixels) < 1e-3 and set(crossed) == {"bottom"}, (now, crossed)
    assert lines == [f"Tail sticks out of idle by up to {math.ceil(worst.pixels)} px (north)"], \
        lines

    # Check Fit fills the panel's lines; the warning leaves Render enabled.
    render_ui.fit_lines = None
    assert bpy.ops.factorio_avatar_baker.check_fit() == {"FINISHED"}
    assert render_ui.fit_lines == lines, render_ui.fit_lines
    assert bpy.ops.factorio_avatar_baker.render.poll(), "a fit warning must not grey Render"

    # A short tail fits: nothing reported.
    set_tip(tail, SHORT_TIP)
    issues = fit.check(scene)
    assert issues == [], issues
    assert bpy.ops.factorio_avatar_baker.check_fit() == {"FINISHED"}
    assert render_ui.fit_lines == [], render_ui.fit_lines

    # The overlay: toggling and drawing without a 3D view never raises.
    setattr(bpy.context.window_manager, overlay.WM_OVERLAY, True)
    overlay.draw()
    setattr(bpy.context.window_manager, overlay.WM_OVERLAY, False)

    package.unregister()
    assert not overlay.registered(), "the overlay draw handler is removed on unregister"
    assert not hasattr(bpy.types.WindowManager, overlay.WM_OVERLAY)
    package.register()  # register again: one handler, no error
    assert overlay.registered()
    package.unregister()
    assert not overlay.registered()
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
