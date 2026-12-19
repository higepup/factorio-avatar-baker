# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for the background workers (render/workers.py) with real child Blenders.

Saves the test rig of passes_check.py, renders a subset (mech hover, two directions) with two
child processes (workers_child.py), refuses a second start, kills the children halfway, then
resumes: finished frames are not rendered again, every frame ends at its crop-box size.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/workers_check.py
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
CHILD = str(HERE / "workers_child.py")


def load(name, path, package=False):
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=[str(path.parent)] if package else None
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def child_command(blend):
    """``command(index, job)`` for ``workers.start_render``. As in the extension, with a
    render copy only the copy maker opens ``blend``; a worker opens the copy itself."""
    binary = bpy.app.binary_path

    def opens(index, job):
        copy = json.loads(Path(job).read_text(encoding="utf-8")).get("render_copy")
        return [blend] if not copy or str(index) == "copy" else []

    if binary and "python" not in Path(binary).name.lower():
        def command(index, job):
            return [binary, "-b", *opens(index, job), "--factory-startup",
                    "--python-exit-code", "1", "--python", CHILD, "--", PACKAGE, job,
                    str(index)]
    else:  # the bpy module: the child is this Python
        def command(index, job):
            return [sys.executable, CHILD, *opens(index, job), "--", PACKAGE, job,
                    str(index)]
    return command


def main():
    package = load(PACKAGE, ROOT / "__init__.py", package=True)
    poses_check = load("fab_poses_check", HERE / "poses_check.py")
    passes_check = load("fab_passes_check", HERE / "passes_check.py")
    from factorio_avatar_baker.contract.animations import animation
    from factorio_avatar_baker.output.png import read_png_size
    from factorio_avatar_baker.render import fingerprint, workers
    from factorio_avatar_baker.render import scene as render_scene

    package.register()
    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_workers_"))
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
    command = child_command(blend)

    frames = folder / "frames"
    units = workers.select_units(tiers=["mech"], animations=["idle_with_gun_in_air"],
                                 directions=[0, 1])
    total = sum(u.frames() for u in units)
    job = workers.start_render(frames, units, 2, source, scene=scene.name, command=command)
    assert len(job.processes) == 2
    try:
        workers.start_render(frames, units, 2, source, command=command)
        raise AssertionError("second start was not refused")
    except workers.RenderBusy:
        pass

    deadline = time.monotonic() + 300
    while job.poll()["frames_done"] < 3:
        assert job.progress["state"] == workers.RUNNING, job.progress
        assert time.monotonic() < deadline, "no frames rendered"
        time.sleep(0.2)
    for process in job.processes:
        process.kill()
        process.wait()
    killed = job.poll()
    assert killed["state"] == workers.FAILED, killed
    assert 3 <= killed["frames_done"] < total, killed
    finished = sum(1 for u in units for f in range(u.frames()) if u.frame_done(frames, f))
    before = {p: p.stat().st_mtime_ns for p in frames.glob("mech/**/*.png")}
    assert len(before) >= 2 * finished
    print(f"killed after {finished} of {total} frames")

    job = workers.start_render(frames, units, 2, source, scene=scene.name, command=command)
    assert job.job["frames_done_at_start"] == finished
    progress = job.wait(timeout=600, interval=0.2)
    assert progress["state"] == workers.DONE, progress
    assert progress["frames_done"] == total
    assert sum(w["rendered"] for w in progress["workers"]) == total - finished, progress
    after = {p: p.stat().st_mtime_ns for p in frames.glob("mech/**/*.png")}
    assert len(after) == 2 * total, len(after)
    assert all(after[p] == m for p, m in before.items()), "a finished frame was re-rendered"
    assert not list(frames.glob("mech/**/*.tmp"))
    anim = animation("mech", "idle_with_gun_in_air")
    for path in after:
        box = anim.boxes[path.parent.name]
        assert read_png_size(path) == (box.width, box.height), path
    assert not workers.render_running(frames)

    # The children render at the job's resolution and quality: 2× Best, one direction.
    frames2 = folder / "frames_2x"
    job = workers.start_render(frames2, units[:1], 1, source, scene=scene.name,
                               command=command, quality="BEST", resolution=2)
    progress = job.wait(timeout=600, interval=0.2)
    assert progress["state"] == workers.DONE, progress
    rendered2 = list(frames2.glob("mech/**/*.png"))
    assert len(rendered2) == 2 * units[0].frames(), len(rendered2)
    for path in rendered2:
        box = anim.boxes[path.parent.name]
        assert read_png_size(path) == (2 * box.width, 2 * box.height), path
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
