# SPDX-License-Identifier: GPL-3.0-or-later
"""Background render workers: N child Blender processes render their share of the units.

A **unit** is one (tier, animation, direction); its frames are rendered by
``render/passes.py`` (posed from the animation's action at its sample times). Everything a
render needs lives in its frame folder (the ``frame_dir`` of ``contract.frame_path``):

``render.lock``
    One render at a time per folder. Created exclusively; a lock whose render is dead is
    taken over. Live = a child this session started whose ``Popen.poll()`` is ``None``;
    for a render started by an earlier Blender session (closing Blender doesn't stop the
    children), a worker state file updated within :data:`STALE_AFTER` seconds.
``<tier>/<animation>/stamp.json``
    Per direction, the key the frames on disk were rendered with. A unit whose key differs
    from the new render's key has its frames deleted before the render starts.
``job.json``, ``workers/worker-<i>.json``, ``workers/worker-<i>.log``
    The work split; each child's state (heartbeat, frames rendered/skipped); its output.
``progress.json``
    Written by :meth:`RenderJob.poll`: state, frames done of total, seconds left.
``stop``
    Asks the children to stop after their current frame (:func:`request_stop`).

Resume: a frame whose layer files all exist is skipped; ``passes.render_layer`` writes via
a ``.tmp`` file, so a killed child never leaves a half-written frame under a real name.

The child is started with ``--python-expr`` rather than ``--python <file>`` so that the
package is imported as a package and relative imports work. The package name
(``__package__`` of the extension, e.g. ``bl_ext.user_default.factorio_avatar_baker``) is
passed after ``--``, so nothing here hard-codes ``bl_ext.*``. No ctypes, no pid probing.
"""

import hashlib
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from ..contract.animations import TIERS, animation, frame_path, tier

# First output line of a worker that started; the parent looks for it.
READY_PREFIX = "FAB_WORKER_READY "

PYTHON_EXPR = (
    "import importlib, sys; "
    "importlib.import_module(sys.argv[sys.argv.index('--') + 1] + '.render.workers').main()"
)

LOCK_FILE = "render.lock"
JOB_FILE = "job.json"
PROGRESS_FILE = "progress.json"
STOP_FILE = "stop"
STAMP_FILE = "stamp.json"
WORKER_DIR = "workers"

#: A worker state file not touched for this long belongs to a dead worker (seconds). Only
#: used for renders this Blender session didn't start; covers loading a large .blend.
STALE_AFTER = 300.0

#: Bump when a change here or in ``render/passes.py`` changes the pixels of a frame.
STAMP_VERSION = 1

# Worker states. RUNNING covers "starting" (loading the .blend) too.
RUNNING = "running"
DONE = "done"
STOPPED = "stopped"
FAILED = "failed"
FINAL = (DONE, STOPPED, FAILED)


class RenderBusy(RuntimeError):
    """A render is already running (in this session or in this frame folder)."""


# --- units ---------------------------------------------------------------------------------


@dataclass(frozen=True, order=True)
class Unit:
    """One (tier, animation, direction): the frames one worker renders in a row."""

    tier: str
    animation: str
    direction: int

    def frames(self) -> int:
        return animation(self.tier, self.animation).frames

    def frame_files(self, frame_dir, frame: int) -> list[Path]:
        """The layer files of one frame (all must exist for the frame to count as done)."""
        anim = animation(self.tier, self.animation)
        return [Path(frame_dir) / frame_path(self.tier, self.animation, self.direction, frame,
                                              layer)
                for layer in anim.layers]

    def frame_done(self, frame_dir, frame: int) -> bool:
        return all(path.is_file() for path in self.frame_files(frame_dir, frame))

    def missing(self, frame_dir) -> list[int]:
        """Frames (0-based) not on disk yet."""
        return [f for f in range(self.frames()) if not self.frame_done(frame_dir, f)]

    def as_list(self) -> list:
        return [self.tier, self.animation, self.direction]


def select_units(tiers=None, animations=None, directions=None) -> list[Unit]:
    """Units of a render, in contract order. ``None`` = all; e.g. ``tiers=["heavy"]`` for one
    tier, ``animations=["running"]`` for one animation on every tier that has it.
    ``directions`` limits each animation to those directions (ones it lacks are ignored)."""
    tier_ids = [t.id for t in TIERS] if tiers is None else [tier(t).id for t in tiers]
    wanted = None if animations is None else set(animations)
    units = []
    for tier_id in tier_ids:
        for anim in tier(tier_id).animations:
            if wanted is not None and anim.name not in wanted:
                continue
            for direction in range(anim.directions):
                if directions is None or direction in directions:
                    units.append(Unit(tier_id, anim.name, direction))
    if wanted is not None:
        known = {a.name for t in tier_ids for a in tier(t).animations}
        if wanted - known:
            raise KeyError(f"no selected tier has animation(s) {sorted(wanted - known)}")
    return units


def split_units(units, workers: int, weights=None) -> list[list[Unit]]:
    """Share ``units`` among at most ``workers`` workers, balanced by ``weights[unit]``
    (frames left; default the unit's frame count). Units of weight 0 are left out; heaviest
    first to the least loaded worker; each share is in contract order. Empty shares are
    dropped, so fewer workers than asked start when there is little to do."""
    if workers < 1:
        raise ValueError(f"need at least one worker, got {workers}")
    weight = (lambda u: u.frames()) if weights is None else weights.__getitem__
    todo = sorted((u for u in units if weight(u) > 0), key=lambda u: (-weight(u), u))
    shares = [[] for _ in range(workers)]
    loads = [0] * workers
    for unit in todo:
        i = loads.index(min(loads))
        shares[i].append(unit)
        loads[i] += weight(unit)
    return [sorted(share) for share in shares if share]


# --- small file helpers --------------------------------------------------------------------


#: Windows refuses to replace or open a file another process has open at that moment
#: (``PermissionError``); the parent reads the state files the children rewrite. Such a
#: clash lasts milliseconds, so the file helpers retry for up to about two seconds.
_SHARING_RETRIES = 100
_SHARING_WAIT = 0.02


def _retry_sharing(action):
    for attempt in range(_SHARING_RETRIES):
        try:
            return action()
        except PermissionError:
            if attempt == _SHARING_RETRIES - 1:
                raise
            time.sleep(_SHARING_WAIT)


def _write_json(path: Path, data) -> None:
    """Atomic: written to ``<path>.tmp``, then renamed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
    _retry_sharing(lambda: os.replace(tmp, path))


def _read_json(path: Path, default=None):
    try:
        text = _retry_sharing(lambda: Path(path).read_text(encoding="utf-8"))
        return json.loads(text)
    except (OSError, ValueError):
        return default


def worker_state_path(frame_dir, index: int) -> Path:
    return Path(frame_dir) / WORKER_DIR / f"worker-{index}.json"


def worker_log_path(frame_dir, index: int) -> Path:
    return Path(frame_dir) / WORKER_DIR / f"worker-{index}.log"


# --- stamps --------------------------------------------------------------------------------


def _file_token(path) -> str:
    try:
        st = os.stat(path)
    except OSError:
        return f"{os.path.abspath(path)}|missing"
    return f"{os.path.abspath(path)}|{st.st_size}|{st.st_mtime_ns}"


def source_token(blend_path, files=()) -> str:
    """Identity of what the children render from: path, size and modification time of the
    saved working copy and of ``files``, the files it reads from outside (texture images,
    linked libraries: :func:`external_files`). Unchanged → same token → frames are kept
    (resume); the UI saves the copy only when it is dirty, so any edit, also a texture
    re-exported in place, gives a new token and stale frames are discarded."""
    token = _file_token(blend_path)
    extra = sorted({_file_token(path) for path in files})
    if extra:
        token += "|" + hashlib.sha256("\n".join(extra).encode()).hexdigest()[:20]
    return token


def external_files() -> list[str]:
    """Files outside the open .blend that a render reads: unpacked file images (textures)
    and linked libraries, as absolute paths. Needs bpy."""
    import bpy

    paths = set()
    for image in bpy.data.images:
        if image.source in {"FILE", "SEQUENCE", "TILED"} and image.packed_file is None \
                and image.filepath:
            paths.add(bpy.path.abspath(image.filepath, library=image.library))
    for library in bpy.data.libraries:
        paths.add(bpy.path.abspath(library.filepath))
    return sorted(os.path.normpath(p) for p in paths)


def unit_key(unit: Unit, engine_id: str, source: str) -> str:
    """Hash of everything that decides a unit's pixels: stamp version, engine, the
    animation's contract values (frames, loop, crop boxes, prop) and the source token."""
    anim = animation(unit.tier, unit.animation)
    boxes = {layer: [b.left, b.top, b.right, b.bottom] for layer, b in anim.boxes.items()}
    data = [STAMP_VERSION, engine_id, source, unit.as_list(), anim.frames, anim.directions,
            anim.loop, anim.prop, boxes]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:20]


def stamp_path(frame_dir, tier_id: str, animation_name: str) -> Path:
    return Path(frame_dir) / tier_id / animation_name / STAMP_FILE


def apply_stamps(frame_dir, units, engine_id: str, source: str) -> list[Unit]:
    """Delete the frames of every unit whose stamp differs from its new key (or has none),
    then record the new keys. Returns the units whose frames were discarded. Leftover
    ``.tmp`` files of the units are removed too."""
    frame_dir = Path(frame_dir)
    by_anim = {}
    for unit in units:
        by_anim.setdefault((unit.tier, unit.animation), []).append(unit)
    discarded = []
    for (tier_id, name), anim_units in by_anim.items():
        path = stamp_path(frame_dir, tier_id, name)
        stamp = _read_json(path, {})
        keys = stamp.get("directions", {}) if isinstance(stamp, dict) else {}
        for unit in anim_units:
            key = unit_key(unit, engine_id, source)
            stale = keys.get(str(unit.direction)) != key
            for frame in range(unit.frames()):
                for file in unit.frame_files(frame_dir, frame):
                    tmp = file.with_name(file.name + ".tmp")
                    for victim in ((file, tmp) if stale else (tmp,)):
                        if victim.exists():
                            victim.unlink()
            if stale:
                discarded.append(unit)
            keys[str(unit.direction)] = key
        _write_json(path, {"version": STAMP_VERSION, "directions": keys})
    return discarded


# --- lock ----------------------------------------------------------------------------------

#: Renders started in this Blender session, by frame folder.
_ACTIVE: dict = {}


def _states(frame_dir, count: int) -> list:
    return [_read_json(worker_state_path(frame_dir, i), {}) or {} for i in range(count)]


def _state_live(state: dict, now: float) -> bool:
    if state.get("state") in FINAL:
        return False
    beat = state.get("beat")
    return isinstance(beat, (int, float)) and now - beat < STALE_AFTER


def render_running(frame_dir) -> bool:
    """Whether a render is running in ``frame_dir``: ``Popen.poll()`` for children this
    session started, else the heartbeat of the worker state files the lock names. A lock
    that can't be read yet counts as live while it is younger than :data:`STALE_AFTER`."""
    frame_dir = Path(frame_dir)
    job = _ACTIVE.get(str(frame_dir.resolve()))
    if job is not None and job.processes:
        return any(p.poll() is None for p in job.processes)
    lock = frame_dir / LOCK_FILE
    if not lock.exists():
        return False
    now = time.time()
    data = _read_json(lock)
    if not isinstance(data, dict):
        try:
            return now - lock.stat().st_mtime < STALE_AFTER
        except OSError:
            return False
    if data.get("starting"):
        return now - data.get("created", 0) < STALE_AFTER
    return any(_state_live(s, now) for s in _states(frame_dir, int(data.get("workers", 0))))


def any_render_running() -> bool:
    """Whether a render this session started is still running (one render at a time)."""
    return any(render_running(folder) for folder in list(_ACTIVE))


def _acquire_lock(frame_dir: Path, data: dict) -> None:
    lock = frame_dir / LOCK_FILE
    for _ in range(2):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if render_running(frame_dir):
                raise RenderBusy(f"a render is already running in {frame_dir}") from None
            try:
                lock.unlink()  # dead render: take over
            except FileNotFoundError:
                pass
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        return
    raise RenderBusy(f"could not take the render lock in {frame_dir}")


def _release_lock(frame_dir: Path, job_id: str) -> None:
    lock = frame_dir / LOCK_FILE
    data = _read_json(lock)
    if isinstance(data, dict) and data.get("job") == job_id:
        lock.unlink(missing_ok=True)


def request_stop(frame_dir) -> None:
    """Ask the render in ``frame_dir`` to stop after each worker's current frame."""
    path = Path(frame_dir) / STOP_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("stop\n", encoding="utf-8")


# --- launch --------------------------------------------------------------------------------


def child_command(binary, package, blend=None, args=()):
    """Command line for one worker: ``[binary, "-b", blend, ..., "--", package, *args]``.

    ``binary`` is ``bpy.app.binary_path``, ``package`` the extension's root package name.
    The package imports without ``--addons``; it is passed so the extension is also
    registered when it is not enabled in the saved preferences. No ``--factory-startup``:
    the child keeps the user's preferences (Cycles GPU device). See docs/blender-platform.md.
    """
    command = [binary, "-b"]
    if blend is not None:
        command.append(blend)
    command += ["--addons", package, "--python-exit-code", "1"]
    command += ["--python-expr", PYTHON_EXPR, "--", package]
    command += [str(arg) for arg in args]
    return command


def popen_options() -> dict:
    """Children outlive the parent and open no console window (Windows)."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW
                | subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def start_render(frame_dir, units, workers: int, source: str, *, blend=None, package=None,
                 binary=None, scene=None, engine_id: str = "CYCLES", command=None):
    """Start a render of ``units`` into ``frame_dir`` with up to ``workers`` children.

    ``source`` is the stamp's source token (:func:`source_token` of the saved working copy).
    Frames of units whose stamp differs are discarded; frames already on disk are kept and
    skipped (resume). Raises :class:`RenderBusy` if a render this session started is still
    running, or one is running in ``frame_dir``.

    The children are ``child_command(binary, package, blend, [job.json, index])``
    (``binary`` defaults to ``bpy.app.binary_path``); ``command(index, job_path)`` replaces
    that, for tests. ``scene`` is the scene name the children render (default: the file's
    active scene).
    """
    frame_dir = Path(frame_dir).resolve()
    if any_render_running():
        raise RenderBusy("a render is already running; one render at a time")
    frame_dir.mkdir(parents=True, exist_ok=True)
    job_id = f"{time.time():.6f}-{os.getpid()}"
    now = time.time()
    _acquire_lock(frame_dir, {"job": job_id, "created": now, "starting": True})
    try:
        (frame_dir / STOP_FILE).unlink(missing_ok=True)
        units = sorted(set(units))
        apply_stamps(frame_dir, units, engine_id, source)
        left = {u: len(u.missing(frame_dir)) for u in units}
        frames_total = sum(u.frames() for u in units)
        shares = split_units(units, workers, left)
        job = {
            "job": job_id,
            "frame_dir": str(frame_dir),
            "engine": engine_id,
            "scene": scene,
            "source": source,
            "started": now,
            "frames_total": frames_total,
            "frames_done_at_start": frames_total - sum(left.values()),
            "units": [u.as_list() for u in units],
            "shares": [[u.as_list() for u in share] for share in shares],
        }
        worker_dir = frame_dir / WORKER_DIR
        worker_dir.mkdir(exist_ok=True)
        for old in worker_dir.glob("worker-*"):
            old.unlink()
        job_path = frame_dir / JOB_FILE
        _write_json(job_path, job)
        for index, share in enumerate(shares):
            _write_json(worker_state_path(frame_dir, index),
                        {"index": index, "state": RUNNING, "beat": now, "rendered": 0,
                         "skipped": 0, "frames": sum(left[u] for u in share)})
        if command is None:
            if binary is None:
                import bpy

                binary = bpy.app.binary_path
            if package is None:
                package = __package__.rsplit(".", 1)[0]

            def command(index, path):
                return child_command(binary, package, blend, [path, index])

        processes = []
        for index in range(len(shares)):
            with open(worker_log_path(frame_dir, index), "wb") as log:
                processes.append(subprocess.Popen(
                    command(index, str(job_path)), stdin=subprocess.DEVNULL, stdout=log,
                    stderr=subprocess.STDOUT, **popen_options()))
        _write_json(frame_dir / LOCK_FILE,
                    {"job": job_id, "created": now, "workers": len(shares),
                     "pids": [p.pid for p in processes]})
    except BaseException:
        _release_lock(frame_dir, job_id)
        raise
    render = RenderJob(frame_dir, job, processes)
    _ACTIVE[str(frame_dir)] = render
    render.poll()
    return render


def attach(frame_dir):
    """The render last started in ``frame_dir`` (by this or an earlier Blender session),
    or ``None`` if there is no job file. Liveness then comes from the heartbeats."""
    frame_dir = Path(frame_dir).resolve()
    job = _ACTIVE.get(str(frame_dir))
    if job is not None:
        return job
    data = _read_json(frame_dir / JOB_FILE)
    return RenderJob(frame_dir, data, []) if isinstance(data, dict) else None


# --- parent: progress ----------------------------------------------------------------------


class RenderJob:
    """A started render. Call :meth:`poll` regularly (e.g. from ``bpy.app.timers``): it
    checks the children, writes ``progress.json`` and releases the lock at the end."""

    def __init__(self, frame_dir, job: dict, processes):
        self.frame_dir = Path(frame_dir)
        self.job = job
        self.processes = list(processes)
        self.progress = None

    @property
    def running(self) -> bool:
        return self.progress is None or self.progress["state"] == RUNNING

    def poll(self) -> dict:
        """Current progress; also written to ``progress.json``."""
        now = time.time()
        shares = self.job.get("shares", [])
        states = _states(self.frame_dir, len(shares))
        workers = []
        for index, state in enumerate(states):
            code = self.processes[index].poll() if index < len(self.processes) else None
            status = state.get("state", RUNNING)
            if self.processes:
                if code is not None and status not in FINAL:
                    status = FAILED  # exited (killed, crashed) without saying so
            elif not _state_live(state, now) and status not in FINAL:
                status = FAILED  # no heartbeat
            workers.append({
                "index": index,
                "state": status,
                "pid": state.get("pid"),
                "exit_code": code,
                "units": len(shares[index]),
                "frames": state.get("frames", 0),
                "rendered": state.get("rendered", 0),
                "skipped": state.get("skipped", 0),
                "unit": state.get("unit"),
                "error": state.get("error"),
            })
        total = self.job.get("frames_total", 0)
        at_start = self.job.get("frames_done_at_start", 0)
        rendered = sum(w["rendered"] for w in workers)
        done = min(total, at_start + rendered)
        live = [w for w in workers if w["state"] == RUNNING]
        if live:
            state = RUNNING
        elif done >= total:
            state = DONE
        elif (self.frame_dir / STOP_FILE).exists() or any(w["state"] == STOPPED
                                                         for w in workers):
            state = STOPPED
        else:
            state = FAILED
        started = self.job.get("started", now)
        eta = None
        if state == RUNNING and rendered > 0:
            eta = round((now - started) / rendered * (total - done), 1)
        elif state == DONE:
            eta = 0.0
        self.progress = {
            "job": self.job.get("job"),
            "state": state,
            "frames_total": total,
            "frames_done": done,
            "frames_done_at_start": at_start,
            "fraction": round(done / total, 4) if total else 1.0,
            "eta_seconds": eta,
            "started": started,
            "updated": now,
            "workers": workers,
        }
        _write_json(self.frame_dir / PROGRESS_FILE, self.progress)
        if state != RUNNING:
            _release_lock(self.frame_dir, self.job.get("job"))
            if _ACTIVE.get(str(self.frame_dir)) is self:
                del _ACTIVE[str(self.frame_dir)]
        return self.progress

    def stop(self, kill: bool = False) -> None:
        """Ask the children to stop after their current frame; ``kill`` terminates them now
        (only children this session started)."""
        request_stop(self.frame_dir)
        if kill:
            for process in self.processes:
                if process.poll() is None:
                    process.terminate()

    def wait(self, timeout=None, interval: float = 0.5) -> dict:
        """Poll until the render ends (or ``timeout`` seconds); returns the progress."""
        end = None if timeout is None else time.monotonic() + timeout
        while True:
            progress = self.poll()
            if progress["state"] != RUNNING or (end is not None and time.monotonic() > end):
                return progress
            time.sleep(interval)


# --- child ---------------------------------------------------------------------------------


def run_worker(job_path, index: int, render_frame) -> dict:
    """Render worker ``index``'s share of the job, skipping frames already on disk.

    ``render_frame(unit, frame, layers)`` renders the missing ``layers`` of one frame.
    Updates the worker state file (heartbeat) after every frame and stops early when the
    ``stop`` file appears. Returns the final state.
    """
    job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    frame_dir = Path(job["frame_dir"])
    share = [Unit(t, a, int(d)) for t, a, d in job["shares"][index]]
    state_path = worker_state_path(frame_dir, index)
    state = {"index": index, "pid": os.getpid(), "state": RUNNING, "beat": time.time(),
             "rendered": 0, "skipped": 0, "unit": None,
             "frames": sum(len(u.missing(frame_dir)) for u in share)}

    def save(**changes):
        state.update(changes, beat=time.time())
        _write_json(state_path, state)

    save()
    try:
        for unit in share:
            save(unit=unit.as_list())
            anim = animation(unit.tier, unit.animation)
            for frame in range(anim.frames):
                if (frame_dir / STOP_FILE).exists():
                    save(state=STOPPED)
                    return state
                files = unit.frame_files(frame_dir, frame)
                layers = [layer for layer, path in zip(anim.layers, files, strict=True)
                          if not path.is_file()]
                if not layers:
                    state["skipped"] += 1
                    continue
                render_frame(unit, frame, layers)
                save(rendered=state["rendered"] + 1)
        save(state=DONE, unit=None)
    except BaseException as exc:
        save(state=FAILED, error=f"{type(exc).__name__}: {exc}")
        raise
    return state


def blender_renderer(frame_dir, scene_name=None, engine_id: str = "CYCLES"):
    """``render_frame`` for :func:`run_worker` inside Blender: ``render/passes.py`` on the
    loaded file's scene (posed at the animation's sample time, one file per layer)."""
    import bpy

    from . import passes

    scene = bpy.data.scenes[scene_name] if scene_name else bpy.context.scene
    passes.setup(scene, engine_id)

    def render_frame(unit, frame, layers):
        anim = animation(unit.tier, unit.animation)
        with passes.posed(scene, unit.tier, unit.animation, unit.direction, frame):
            for layer in layers:
                path = Path(frame_dir) / frame_path(unit.tier, unit.animation,
                                                    unit.direction, frame, layer)
                passes.render_layer(scene, layer, anim.boxes[layer], path, engine_id)

    return render_frame


def worker_args(argv=None):
    """Arguments after ``--``: the package name, then the worker's own arguments."""
    argv = sys.argv if argv is None else argv
    rest = argv[argv.index("--") + 1 :]
    return rest[0], rest[1:]


def main(argv=None):
    """Child entry point. Prints one ready line as JSON; with ``<job.json> <index>`` after
    the package name, then renders that worker's share."""
    import addon_utils
    import bpy

    package, args = worker_args(argv)
    info = {
        "package": package,
        "module": __name__,
        "blender": bpy.app.version_string,
        "python": sys.version.split()[0],
        "background": bpy.app.background,
        "registered": addon_utils.check(package)[1],
        "in_preferences": package in bpy.context.preferences.addons,
        "args": args,
    }
    print(READY_PREFIX + json.dumps(info), flush=True)
    if len(args) >= 2:
        job_path, index = args[0], int(args[1])
        job = json.loads(Path(job_path).read_text(encoding="utf-8"))
        render = blender_renderer(job["frame_dir"], job.get("scene"), job["engine"])
        state = run_worker(job_path, index, render)
        print(f"FAB_WORKER_END {json.dumps(state)}", flush=True)
