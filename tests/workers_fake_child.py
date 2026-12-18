# SPDX-License-Identifier: GPL-3.0-or-later
"""A stand-in worker for tests/test_workers.py: runs ``render.workers.run_worker`` with a
renderer that writes small files instead of Blender renders.

Usage: python workers_fake_child.py <job.json> <index>. ``FAB_FAKE_DELAY`` (seconds per
frame) slows it down; ``FAB_FAKE_FAIL_AT`` (frames) raises after that many renders.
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

    job_path, index = sys.argv[1], int(sys.argv[2])
    delay = float(os.environ.get("FAB_FAKE_DELAY", "0"))
    fail_at = int(os.environ.get("FAB_FAKE_FAIL_AT", "0"))
    frame_dir = Path(workers._read_json(Path(job_path))["frame_dir"])
    count = [0]

    def render(unit, frame, layers):
        if fail_at and count[0] >= fail_at:
            raise RuntimeError("fake failure")
        time.sleep(delay)
        for layer in layers:
            path = frame_dir / frame_path(unit.tier, unit.animation, unit.direction, frame, layer)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_bytes(b"frame")
            os.replace(tmp, path)
        count[0] += 1

    workers.run_worker(job_path, index, render)


if __name__ == "__main__":
    main()
