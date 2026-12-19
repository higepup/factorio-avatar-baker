# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for the EEVEE engine of render/passes.py.

Uses the box-bodied test rig of passes_check.py, renders frames with EEVEE: the engine id
for this Blender version, both files at the crop-box size, colour without the ground,
shadow black with alpha east of the anchor and none on open ground, the scene's own
settings (samples, world, sun strength, catcher material, camera visibility) put back. Then
renders one shadow frame with Cycles too and compares the two alphas.

EEVEE needs a GPU context: on Linux without a display that is EGL (``libEGL.so.1``; Mesa's
llvmpipe works without a GPU, slowly). Without libEGL the check prints SKIPPED.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/eevee_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
"""

import ctypes.util
import importlib.util
import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PACKAGE = "factorio_avatar_baker"


def egl_missing():
    return sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and \
        ctypes.util.find_library("EGL") is None


def main():
    if egl_missing():
        print("SKIPPED: no libEGL.so.1, EEVEE can't get a GPU context headless")
        return
    spec = importlib.util.spec_from_file_location("fab_passes_check", HERE / "passes_check.py")
    pc = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = pc
    spec.loader.exec_module(pc)
    package = pc.load(PACKAGE, ROOT / "__init__.py", package=True)
    poses_check = pc.load("fab_poses_check", HERE / "poses_check.py")
    from factorio_avatar_baker.contract.animations import MAIN, SHADOW, animation
    from factorio_avatar_baker.output.png import read_png
    from factorio_avatar_baker.render import passes
    from factorio_avatar_baker.render import scene as render_scene

    package.register()
    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_eevee_"))
    folder.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    rig = poses_check.make_rig()
    pc.add_body(rig)
    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    own = render_scene.build(scene)
    catcher, sun = own[render_scene.SHADOW_CATCHER], own[render_scene.SUN]
    catcher_materials = list(catcher.data.materials)
    world = bpy.data.worlds.new("Check World")
    scene.world = world
    scene.eevee.taa_render_samples = 33
    energy = sun.data.energy

    frames = folder / "frames"
    cases = [("none", "idle_with_gun", 0, 0), ("none", "running", 5, 3),
             ("mech", "take_off", 6, 15)]
    for tier_id, name, direction, frame in cases:
        anim = animation(tier_id, name)
        written = passes.render_frame(scene, frames, tier_id, name, direction, frame,
                                      engine_id=passes.EEVEE)
        assert scene.render.engine == passes.eevee_blender_id(bpy.app.version), \
            scene.render.engine
        assert set(written) == set(anim.layers), written
        for layer, path in written.items():
            box = anim.boxes[layer]
            rgba = read_png(path)
            assert rgba.shape == (box.height, box.width, 4), (path, rgba.shape, box)
            anchor_x = -box.left
            if layer == MAIN:
                assert rgba[:, :, 3].max() == 255, path
                for corner in (rgba[0, 0], rgba[0, -1], rgba[-1, 0], rgba[-1, -1]):
                    assert corner[3] == 0, (path, corner)  # no ground in the colour frame
                left, right = pc.alpha_columns(rgba)
                assert left < anchor_x < right, (path, left, right, anchor_x)
            else:
                assert not rgba[:, :, :3].any(), f"{path}: shadow colour must be black"
                alpha = rgba[:, :, 3]
                assert alpha.max() > 200, (path, alpha.max())
                # Open ground (left of the anchor: the shadow falls east) has no shadow.
                assert alpha[:, : max(1, anchor_x - 40)].max() <= 2, path
                left, right = pc.alpha_columns(rgba)
                assert right > anchor_x + 40, (path, left, right, anchor_x)
        print("rendered", tier_id, name, direction, frame, sorted(written))

    # Settings, visibility and the catcher's material are put back.
    assert scene.eevee.taa_render_samples == 33
    assert scene.world == world
    assert sun.data.energy == energy
    assert list(catcher.data.materials) == catcher_materials
    assert not catcher.hide_render
    assert all(obj.visible_camera for obj in scene.objects if obj.type == "MESH")
    assert not list(frames.rglob("*.tmp"))

    # Same frame with Cycles: same rule (black, alpha = strength), similar shadow.
    tier_id, name, direction, frame = cases[0]
    anim = animation(tier_id, name)
    eevee_alpha = read_png(written_path(frames, tier_id, name, direction, frame))[:, :, 3]
    cycles_dir = folder / "cycles"
    passes.render_frame(scene, cycles_dir, tier_id, name, direction, frame)
    cycles_alpha = read_png(written_path(cycles_dir, tier_id, name, direction, frame))[:, :, 3]
    assert eevee_alpha.shape == cycles_alpha.shape
    diff = np.abs(eevee_alpha.astype(int) - cycles_alpha.astype(int))
    shadowed_e = eevee_alpha > 128
    shadowed_c = cycles_alpha > 128
    overlap = (shadowed_e & shadowed_c).sum() / max(1, (shadowed_e | shadowed_c).sum())
    print(f"EEVEE vs Cycles shadow: mean |Δalpha| {diff.mean():.2f}, max {diff.max()}, "
          f"shadow overlap (IoU) {overlap:.3f}")
    assert overlap > 0.8, overlap
    assert anim.boxes[SHADOW]

    package.unregister()
    print("ALL CHECKS PASSED", bpy.app.version_string)


def written_path(frame_dir, tier_id, name, direction, frame):
    from factorio_avatar_baker.contract.animations import SHADOW, frame_path

    return Path(frame_dir) / frame_path(tier_id, name, direction, frame, SHADOW)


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
