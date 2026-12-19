# SPDX-License-Identifier: GPL-3.0-or-later
"""A stand-in worker for tests/test_workers.py: runs ``render.workers.run_worker`` with a
renderer that writes small files instead of Blender renders.

Usage: python workers_fake_child.py <job.json> <index>. ``FAB_FAKE_DELAY`` (seconds per
frame) slows it down; ``FAB_FAKE_FAIL_AT`` (frames) raises after that many renders.
``FAB_FAKE_HANG_AT`` (frames): after that many renders, the next frame writes its first
layer only, then the child writes ``workers/worker-<index>.hang`` and hangs until killed
(at most two minutes), so a test kills it at a known point instead of racing a timer.

With ``copy`` as the index it is the copy maker: it writes a small render copy holding
``FAB_FAKE_SETUP`` (default "setup"), after ``FAB_FAKE_COPY_DELAY`` seconds and once the
file ``FAB_FAKE_COPY_GATE`` exists (if set), or fails when ``FAB_FAKE_COPY_FAIL`` is set.
A worker of a job with a render copy writes the copy's content into each frame file, so a
test sees which file the frames came from.

With ``fit`` as the index (the first argument is then ``fit.json``) it is the fit checker:
it waits until the file ``FAB_FAKE_FIT_GATE`` exists (when set; a render ``stop`` ends the
wait as a stop), then reports one line naming the tiers and the render copy's content it
opened (or ``setup``), or fails when ``FAB_FAKE_FIT_FAIL`` is set.
"""

import importlib.util
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "factorio_avatar_baker"


def main():
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    from factorio_avatar_baker.contract.animations import frame_path
    from factorio_avatar_baker.render import workers

    job_path, index = sys.argv[1], sys.argv[2]
    if index == workers.FIT_INDEX:
        from factorio_avatar_baker.render import fit_job

        opened = [b"setup"]

        def check(scene_name, tiers, stopped):
            gate = os.environ.get("FAB_FAKE_FIT_GATE")
            while gate and not Path(gate).exists():
                if stopped():
                    raise fit_job.Stopped
                time.sleep(0.02)
            if os.environ.get("FAB_FAKE_FIT_FAIL"):
                raise RuntimeError("fake fit failure")
            return [f"{','.join(tiers or ['all'])} from {opened[0].decode()}"]

        fit_job.run_checker(job_path, check, lambda path: opened.__setitem__(
            0, Path(path).read_bytes()), sleep=lambda s: time.sleep(0.02))
        return
    if index == workers.COPY_INDEX:
        def make(scene_name, path, beat):
            time.sleep(float(os.environ.get("FAB_FAKE_COPY_DELAY", "0")))
            gate = os.environ.get("FAB_FAKE_COPY_GATE")
            end = time.monotonic() + 120
            while gate and not Path(gate).exists() and time.monotonic() < end:
                beat()
                time.sleep(0.01)
            if os.environ.get("FAB_FAKE_COPY_FAIL"):
                raise RuntimeError("fake copy failure")
            path.write_bytes(b"copy of " + os.environ.get("FAB_FAKE_SETUP", "setup").encode())
            return {"removed": 3, "size": path.stat().st_size}

        workers.make_copy(job_path, make)
        return
    index = int(index)
    delay = float(os.environ.get("FAB_FAKE_DELAY", "0"))
    fail_at = int(os.environ.get("FAB_FAKE_FAIL_AT", "0"))
    hang_at = int(os.environ.get("FAB_FAKE_HANG_AT", "0"))
    frame_dir = Path(workers._read_json(Path(job_path))["frame_dir"])
    count = [0]
    content = [b"frame"]

    def render(unit, frame, layers):
        if fail_at and count[0] >= fail_at:
            raise RuntimeError("fake failure")
        time.sleep(delay)
        for number, layer in enumerate(layers):
            if hang_at and count[0] >= hang_at and number == 1:
                hang()
            path = frame_dir / frame_path(unit.tier, unit.animation, unit.direction, frame, layer)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_bytes(content[0])
            os.replace(tmp, path)
        count[0] += 1

    def hang():
        marker = frame_dir / workers.WORKER_DIR / f"worker-{index}.hang"
        marker.write_text("hanging", encoding="utf-8")
        time.sleep(120)
        raise RuntimeError("fake hang was never killed")

    def open_copy(path):
        content[0] = Path(path).read_bytes()
        return render

    workers.run_worker(job_path, index, render, open_copy)


if __name__ == "__main__":
    main()
