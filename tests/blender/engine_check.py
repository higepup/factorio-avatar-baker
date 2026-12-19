# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check of the engine option: real worker children render with either engine.

Saves the test rig of passes_check.py, then renders mech idle_with_gun_in_air (every
direction, 40 frames, colour and shadow) with two child Blenders (workers_child.py), once
with Cycles and once with EEVEE, each into its own frame folder. Both give every frame at its
crop-box size, ``job.json`` names the engine, and the packed sheets of both engines have the
same files at the same sizes. Then the EEVEE folder rendered with Cycles discards every
frame (the engine is in the stamp key).

EEVEE needs a GPU context: on Linux without a display that is EGL (``libEGL.so.1``; Mesa's
llvmpipe works without a GPU, slowly). Without libEGL the check prints SKIPPED.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/engine_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
Files go to $FAB_TEST_DIR, or a new temp folder.
"""

import importlib.util
import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PACKAGE = "factorio_avatar_baker"
TIER = "mech"
ANIMATION = "idle_with_gun_in_air"


def load(name, path, package=False):
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=[str(path.parent)] if package else None
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    eevee_check = load("fab_eevee_check", HERE / "eevee_check.py")
    if eevee_check.egl_missing():
        print("SKIPPED: no libEGL.so.1, EEVEE can't get a GPU context headless")
        return
    package = load(PACKAGE, ROOT / "__init__.py", package=True)
    poses_check = load("fab_poses_check", HERE / "poses_check.py")
    passes_check = load("fab_passes_check", HERE / "passes_check.py")
    workers_check = load("fab_workers_check", HERE / "workers_check.py")
    from factorio_avatar_baker.contract.animations import animation
    from factorio_avatar_baker.output import sheets
    from factorio_avatar_baker.output.png import read_png_size
    from factorio_avatar_baker.render import fingerprint, passes, workers
    from factorio_avatar_baker.render import scene as render_scene

    package.register()
    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_engine_"))
    folder.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    rig = poses_check.make_rig()
    passes_check.add_body(rig)
    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    render_scene.build(scene)
    blend = str(folder / "work.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    source = fingerprint.unit_sources(scene)
    command = workers_check.child_command(blend)

    anim = animation(TIER, ANIMATION)
    units = workers.select_units(tiers=[TIER], animations=[ANIMATION])
    total = sum(u.frames() for u in units)
    sizes = {}
    for engine_id in passes.ENGINES:
        frames = folder / f"frames-{engine_id.lower()}"
        started = time.monotonic()
        job = workers.start_render(frames, units, 2, source, scene=scene.name,
                                   engine_id=engine_id, command=command)
        written = json.loads((frames / workers.JOB_FILE).read_text(encoding="utf-8"))
        assert written["engine"] == engine_id, written
        progress = job.wait(timeout=900, interval=0.2)
        assert progress["state"] == workers.DONE, progress
        assert progress["frames_done"] == total, progress
        pngs = sorted(frames.glob(f"{TIER}/**/*.png"))
        assert len(pngs) == total * len(anim.layers), len(pngs)
        for path in pngs:
            box = anim.boxes[path.parent.name]
            assert read_png_size(path) == (box.width, box.height), path
        sheet_dir = folder / f"sheets-{engine_id.lower()}"
        packed = []
        for layer in anim.layers:
            packed += sheets.pack_layer(frames, sheet_dir, TIER, ANIMATION, layer)
        sizes[engine_id] = {p.relative_to(sheet_dir).as_posix(): read_png_size(p)
                            for p in packed}
        print(f"{engine_id}: {total} frames in {time.monotonic() - started:.1f} s, "
              f"sheets {sizes[engine_id]}")
    cycles, eevee = (sizes[e] for e in passes.ENGINES)
    assert cycles and cycles == eevee, sizes

    # The EEVEE frames rendered with Cycles: every stamp differs, every frame is discarded.
    frames = folder / f"frames-{passes.EEVEE.lower()}"
    stale = workers.apply_stamps(frames, units, passes.CYCLES, source)
    assert sorted(stale) == sorted(units), stale
    assert all(u.missing(frames) == list(range(u.frames())) for u in units)

    package.unregister()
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
