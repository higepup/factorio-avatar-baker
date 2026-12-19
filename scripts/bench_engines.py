# SPDX-License-Identifier: GPL-3.0-or-later
"""Benchmark the render engines of render/passes.py: seconds per layer render, and a
worker render of a fixed set of units with 1..N workers, for Cycles and EEVEE.

Blender:    blender -b [<working copy.blend>] --python scripts/bench_engines.py -- [options]
bpy module: python scripts/bench_engines.py [options]

No --factory-startup: the run keeps the user's preferences (Cycles GPU device).

Without a .blend it builds the box-bodied test rig of tests/blender/passes_check.py (tiny,
so the numbers are mostly per-render overhead). With a working copy, the file's scene must
have its render scene built and the armature mapped. Options:

  --engines CYCLES,EEVEE   engines to time
  --frames 6               timed frames per engine and layer (after one warm-up frame)
  --workers 1,2,3          worker counts for the worker render ("" skips it)
  --units none:running:0-2 tier:animation:directions of the worker render
  --subdivide 0            test rig only: subdivision levels on its boxes (6 ≈ 120k faces,
                           an avatar's polycount without its textures)
  --quality FAST           quality preset of render/passes.py (FAST or BEST)
  --resolution 1           render resolution (1 or 2)
  --out <dir>              where frames go (default: a new temp folder)

Prints a Markdown table and one JSON line starting with ``BENCH``. The Cycles device is the
user's preference (no --factory-startup in the workers, as in a real render); see
docs/prototype-lessons.md for the numbers and how they were measured.
"""

import argparse
import importlib.util
import json
import os
import platform
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ROOT / "tests" / "blender"
PACKAGE = "factorio_avatar_baker"


def load(name, path, package=False):
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=[str(path.parent)] if package else None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def options():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    parser = argparse.ArgumentParser(prog="bench_engines.py")
    parser.add_argument("--engines", default="CYCLES,EEVEE")
    parser.add_argument("--frames", type=int, default=6)
    parser.add_argument("--workers", default="1,2,3")
    parser.add_argument("--units", default="none:running:0-2")
    parser.add_argument("--subdivide", type=int, default=0)
    parser.add_argument("--quality", default="FAST", choices=("FAST", "BEST"))
    parser.add_argument("--resolution", type=int, default=1, choices=(1, 2))
    parser.add_argument("--out", default="")
    return parser.parse_args(argv)


def parse_units(text):
    tier, name, directions = text.split(":")
    first, _, last = directions.partition("-")
    return [tier], [name], list(range(int(first), int(last or first) + 1))


def gpu_name():
    try:
        import gpu

        return gpu.platform.renderer_get()
    except Exception as error:  # noqa: BLE001 - no GPU context: say why
        return f"unavailable ({error})"


def time_layers(scene, engine_id, frames, out, quality="FAST", resolution=1):
    """Seconds per render of each layer: running, direction 1, frames 0..n (1 warm-up)."""
    from factorio_avatar_baker.contract.animations import animation, frame_path
    from factorio_avatar_baker.render import passes

    anim = animation("none", "running")
    passes.setup(scene, engine_id, resolution)
    times = {layer: [] for layer in anim.layers}
    pose_times = []
    for frame in range(frames + 1):
        start = time.perf_counter()
        with passes.posed(scene, "none", "running", 1, frame % anim.frames):
            posed = time.perf_counter()
            for layer in anim.layers:
                path = Path(out) / engine_id / frame_path("none", "running", 1, frame, layer)
                begin = time.perf_counter()
                passes.render_layer(scene, layer, anim.boxes[layer], path, engine_id,
                                    quality, resolution)
                if frame:  # frame 0 is the warm-up (shader compile, BVH, kernels)
                    times[layer].append(time.perf_counter() - begin)
        if frame:
            pose_times.append(posed - start)
    mean = {layer: sum(t) / len(t) for layer, t in times.items()}
    mean["pose"] = sum(pose_times) / len(pose_times)
    return mean


def worker_command(blend):
    child = str(CHECKS / "workers_child.py")
    binary = bpy.app.binary_path
    if binary and "python" not in Path(binary).name.lower():
        return lambda index, job: [binary, "-b", blend, "--python-exit-code", "1",
                                   "--python", child, "--", PACKAGE, job, str(index)]
    return lambda index, job: [sys.executable, child, blend, "--", PACKAGE, job, str(index)]


def time_workers(scene, engine_id, counts, units, blend, out, quality="FAST", resolution=1):
    from factorio_avatar_baker.render import workers

    frames = sum(u.frames() for u in units)
    results = {}
    for count in counts:
        frame_dir = Path(out) / f"workers-{engine_id}-{count}"
        shutil.rmtree(frame_dir, ignore_errors=True)
        start = time.perf_counter()
        job = workers.start_render(frame_dir, units, count, "bench", scene=scene.name,
                                   engine_id=engine_id, command=worker_command(blend),
                                   quality=quality, resolution=resolution)
        progress = job.wait(timeout=6 * 3600, interval=0.5)
        wall = time.perf_counter() - start
        if progress["state"] != workers.DONE:
            raise RuntimeError(f"{engine_id} × {count}: {progress}")
        results[count] = {"seconds": wall, "frames": frames, "per_frame": wall / frames}
    return results


def main():
    args = options()
    package = load(PACKAGE, ROOT / "__init__.py", package=True)
    package.register()
    from factorio_avatar_baker.contract.animations import animation
    from factorio_avatar_baker.render import scene as render_scene
    from factorio_avatar_baker.render import workers

    out = Path(args.out or tempfile.mkdtemp(prefix="fab_bench_")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    if not bpy.data.filepath:
        poses_check = load("fab_poses_check", CHECKS / "poses_check.py")
        passes_check = load("fab_passes_check", CHECKS / "passes_check.py")
        bpy.ops.wm.read_homefile(use_empty=True)
        scene = bpy.context.scene
        rig = poses_check.make_rig()
        passes_check.add_body(rig)
        assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
        if args.subdivide:
            for obj in rig.children:
                mod = obj.modifiers.new("Subdivision", "SUBSURF")
                mod.levels = mod.render_levels = args.subdivide
        render_scene.build(scene)
        blend = str(out / "bench.blend")
        bpy.ops.wm.save_as_mainfile(filepath=blend)
        faces = sum(len(o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.polygons)
                    for o in rig.children)
        subject = f"box test rig, {faces} faces"
    else:
        blend = str(out / "bench.blend")
        bpy.ops.wm.save_as_mainfile(filepath=blend, copy=True)
        subject = Path(bpy.data.filepath).name

    engines = [e for e in args.engines.split(",") if e]
    counts = [int(c) for c in args.workers.split(",") if c]
    tiers, names, directions = parse_units(args.units)
    units = workers.select_units(tiers=tiers, animations=names, directions=directions)
    every = workers.select_units()
    full_frames = sum(u.frames() for u in every)
    full_renders = sum(u.frames() * len(animation(u.tier, u.animation).layers) for u in every)

    report = {"blender": bpy.app.version_string, "platform": platform.platform(),
              "cpu_count": os.cpu_count(), "subject": subject,
              "units": args.units, "quality": args.quality, "resolution": args.resolution,
              "full_frames": full_frames, "full_renders": full_renders,
              "engines": {}}
    for engine_id in engines:
        layers = time_layers(scene, engine_id, args.frames, out, args.quality,
                             args.resolution)
        if engine_id != "CYCLES":
            report["gpu"] = gpu_name()  # EEVEE made a GPU context
        report["engines"][engine_id] = {
            "layers": layers,
            "workers": time_workers(scene, engine_id, counts, units, blend, out,
                                    args.quality, args.resolution),
        }

    print(f"\nBlender {report['blender']}, {report['platform']}, {report['cpu_count']} CPUs, "
          f"GPU context: {report.get('gpu', 'none (Cycles only)')}; {subject}; "
          f"{args.quality}, {args.resolution}×")
    print("\n| Engine | colour s | shadow s | pose s |")
    print("|---|---|---|---|")
    for engine_id, data in report["engines"].items():
        lay = data["layers"]
        print(f"| {engine_id} | {lay['main']:.2f} | {lay['shadow']:.2f} | {lay['pose']:.2f} |")
    if counts:
        frames = sum(u.frames() for u in units)
        print(f"\nWorker render of {args.units} ({frames} frames, colour + shadow); "
              f"full render = {full_frames} frames / {full_renders} renders")
        print("\n| Engine | workers | wall s | s per frame | full render (extrapolated) |")
        print("|---|---|---|---|---|")
        for engine_id, data in report["engines"].items():
            for count, w in data["workers"].items():
                full = w["per_frame"] * full_frames / 60
                print(f"| {engine_id} | {count} | {w['seconds']:.1f} | {w['per_frame']:.2f} "
                      f"| {full:.0f} min |")
    print("BENCH " + json.dumps(report))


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
