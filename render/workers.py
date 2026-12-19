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
``render-copy.blend``, ``render-copy.json``, ``render-copy.log``
    With ``copy=True``: the stripped copy of the setup file the workers open, made by one
    more child (the copy maker, ``render/render_copy.py``) and reused while its key holds;
    its state (heartbeat, key, error); the copy maker's output. Workers wait for it.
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
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from ..contract.animations import TIERS, animation, frame_path, tier
from ..contract.camera import DEFAULT_RESOLUTION
from . import render_copy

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

#: The copy maker's index argument (workers get a number).
COPY_INDEX = "copy"
#: The fit checker's index argument (``render/fit_job.py``).
FIT_INDEX = "fit"
#: Seconds between two looks at the render copy's state while a worker waits for it.
COPY_POLL = 0.5
#: Seconds between two heartbeats of the copy maker's background thread.
COPY_BEAT = 10.0

#: Bump when a change here or in ``render/passes.py`` changes the pixels of a frame.
STAMP_VERSION = 1

#: Quality the stamp key leaves out (``render.passes.DEFAULT_QUALITY``; not imported, as
#: ``passes`` imports the render scene). Fast is the settings every render used before
#: presets existed, so its keys, and the frames on disk, stay as they were.
KEY_DEFAULT_QUALITY = "FAST"

# Worker states. RUNNING covers "starting" (loading the .blend) too.
RUNNING = "running"
DONE = "done"
STOPPED = "stopped"
FAILED = "failed"
FINAL = (DONE, STOPPED, FAILED)


class RenderBusy(RuntimeError):
    """A render is already running (in this session or in this frame folder)."""


class RenderCopyError(RuntimeError):
    """The render copy could not be made; the workers have nothing to open."""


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


def _unlink(path: Path) -> None:
    """Delete ``path`` if it is there, retrying while another process has it open."""
    _retry_sharing(lambda: Path(path).unlink(missing_ok=True))


def worker_state_path(frame_dir, index: int) -> Path:
    return Path(frame_dir) / WORKER_DIR / f"worker-{index}.json"


def worker_log_path(frame_dir, index: int) -> Path:
    return Path(frame_dir) / WORKER_DIR / f"worker-{index}.log"


# --- stamps --------------------------------------------------------------------------------


def unit_source(source, unit) -> str:
    """The source token of ``unit``: ``source`` itself, or ``source(unit)`` when it is a
    function (``render.fingerprint.unit_sources``: a token per tier and animation)."""
    return source(unit) if callable(source) else source


def unit_key(unit: Unit, engine_id: str, source: str, quality: str = KEY_DEFAULT_QUALITY,
             resolution: int = DEFAULT_RESOLUTION) -> str:
    """Hash of everything that decides a unit's pixels: stamp version, engine, the
    animation's contract values (frames, loop, crop boxes, prop), the source token, the
    quality preset and the resolution. Fast at 1× hashes as before presets existed (the
    same settings), so those frames are kept; any other quality or resolution is its own
    key."""
    anim = animation(unit.tier, unit.animation)
    boxes = {layer: [b.left, b.top, b.right, b.bottom] for layer, b in anim.boxes.items()}
    data = [STAMP_VERSION, engine_id, source, unit.as_list(), anim.frames, anim.directions,
            anim.loop, anim.prop, boxes]
    options = {}
    if quality != KEY_DEFAULT_QUALITY:
        options["quality"] = quality
    if resolution != DEFAULT_RESOLUTION:
        options["resolution"] = resolution
    if options:
        data.append(options)
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:20]


def stamp_path(frame_dir, tier_id: str, animation_name: str) -> Path:
    return Path(frame_dir) / tier_id / animation_name / STAMP_FILE


def apply_stamps(frame_dir, units, engine_id: str, source: str,
                 quality: str = KEY_DEFAULT_QUALITY,
                 resolution: int = DEFAULT_RESOLUTION) -> list[Unit]:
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
            key = unit_key(unit, engine_id, unit_source(source, unit), quality, resolution)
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
    if job is not None and (job.processes or job.copy_process is not None):
        return any(p.poll() is None for p in job.all_processes())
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
    if data.get("copy") and _state_live(_read_json(render_copy.state_path(frame_dir), {}) or {},
                                        now):
        return True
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


def copy_ready(frame_dir, key: str) -> bool:
    """Whether ``frame_dir`` holds a finished render copy with this key."""
    state = _read_json(render_copy.state_path(frame_dir), {}) or {}
    return (state.get("state") == DONE and state.get("key") == key
            and render_copy.copy_path(frame_dir).is_file())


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


def copy_tokens(source, scene_name) -> str:
    """The render copy's key for ``source``: over every unit of every tier, since the copy
    keeps what any tier shows."""
    if not callable(source):
        return render_copy.copy_key(source, scene_name)
    return render_copy.copy_key([source(u) for u in select_units()], scene_name)


def start_render(frame_dir, units, workers: int, source: str, *, blend=None, package=None,
                 binary=None, scene=None, engine_id: str = "CYCLES", command=None,
                 copy: bool = False, quality: str = KEY_DEFAULT_QUALITY,
                 resolution: int = DEFAULT_RESOLUTION):
    """Start a render of ``units`` into ``frame_dir`` with up to ``workers`` children.

    ``source`` is the stamp's source token: a string, or a function of the unit
    (:func:`render.fingerprint.unit_sources`, a content hash of what the frames show).
    Frames of units whose stamp differs are discarded; frames already on disk are kept and
    skipped (resume). Raises :class:`RenderBusy` if a render this session started is still
    running, or one is running in ``frame_dir``.

    The children are ``child_command(binary, package, blend, [job.json, index])``
    (``binary`` defaults to ``bpy.app.binary_path``); ``command(index, job_path)`` replaces
    that, for tests. ``scene`` is the scene name the children render (default: the file's
    active scene). ``engine_id`` is a key of ``passes.ENGINES`` (``KeyError`` otherwise); it
    is part of every unit's stamp key, so switching engine renders the units again.
    ``quality`` (``render.passes.QUALITIES``) and ``resolution``
    (``contract.camera.RESOLUTIONS``) go to the children and into the stamp key; frames
    of another quality or resolution are discarded like any stale frame.

    With ``copy``, the workers don't open ``blend`` (the setup file): one more child, the
    copy maker (``index`` = :data:`COPY_INDEX`), opens it, strips it and saves the render
    copy (``render/render_copy.py``), unless the copy of an earlier render has the same key;
    the workers start with no file, wait for the copy and open it. ``blend`` is never
    written.
    """
    if copy and blend is None and command is None:
        raise ValueError("a render copy is made from a saved setup file: pass blend")
    from . import passes

    passes.engine(engine_id)  # an unknown engine or quality fails here, not in every child
    passes.check_quality(quality)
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
        apply_stamps(frame_dir, units, engine_id, source, quality, resolution)
        left = {u: len(u.missing(frame_dir)) for u in units}
        frames_total = sum(u.frames() for u in units)
        shares = split_units(units, workers, left)
        job = {
            "job": job_id,
            "frame_dir": str(frame_dir),
            "engine": engine_id,
            "quality": quality,
            "resolution": resolution,
            "scene": scene,
            "sources": {f"{u.tier}/{u.animation}/{u.direction}": unit_source(source, u)
                        for u in units},
            "started": now,
            "frames_total": frames_total,
            "frames_done_at_start": frames_total - sum(left.values()),
            "units": [u.as_list() for u in units],
            "shares": [[u.as_list() for u in share] for share in shares],
        }
        make_copy = False
        if copy and shares:
            key = copy_tokens(source, scene)
            make_copy = not copy_ready(frame_dir, key)
            job["render_copy"] = {"path": str(render_copy.copy_path(frame_dir)), "key": key,
                                  "reused": not make_copy}
            if make_copy:
                _unlink(render_copy.copy_path(frame_dir))
                _write_json(render_copy.state_path(frame_dir),
                            {"state": RUNNING, "beat": now, "key": key, "job": job_id})
        worker_dir = frame_dir / WORKER_DIR
        worker_dir.mkdir(exist_ok=True)
        for old in worker_dir.glob("worker-*"):
            _unlink(old)  # the last render's children may still be exiting (logs open)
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
                # With a render copy, only the copy maker opens the setup file.
                opens = blend if not copy or index == COPY_INDEX else None
                return child_command(binary, package, opens, [path, index])

        def launch(index, log_path):
            with open(log_path, "wb") as log:
                return subprocess.Popen(
                    command(index, str(job_path)), stdin=subprocess.DEVNULL, stdout=log,
                    stderr=subprocess.STDOUT, **popen_options())

        copy_process = None
        if make_copy:
            copy_process = launch(COPY_INDEX, render_copy.log_path(frame_dir))
        processes = [launch(index, worker_log_path(frame_dir, index))
                     for index in range(len(shares))]
        _write_json(frame_dir / LOCK_FILE,
                    {"job": job_id, "created": now, "workers": len(shares),
                     "copy": make_copy, "pids": [p.pid for p in processes]})
    except BaseException:
        _release_lock(frame_dir, job_id)
        raise
    render = RenderJob(frame_dir, job, processes, copy_process)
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

    def __init__(self, frame_dir, job: dict, processes, copy_process=None):
        self.frame_dir = Path(frame_dir)
        self.job = job
        self.processes = list(processes)
        self.copy_process = copy_process
        self.progress = None

    def all_processes(self) -> list:
        """The children this session started: the workers, and the copy maker if any."""
        extra = [self.copy_process] if self.copy_process is not None else []
        return self.processes + extra

    def _poll_copy(self, now: float):
        """The render copy's state for the progress; ``None`` without one. A copy maker that
        exited without a final state is marked failed, so waiting workers stop at once."""
        if not self.job.get("render_copy"):
            return None
        path = render_copy.state_path(self.frame_dir)
        state = _read_json(path, {}) or {}
        status = state.get("state", RUNNING)
        if status not in FINAL:
            code = self.copy_process.poll() if self.copy_process is not None else None
            if code is not None or (self.copy_process is None and not _state_live(state, now)):
                status = FAILED
                error = "exited without making it" if code is not None else "no heartbeat"
                state.update(state=FAILED, error=f"render copy maker {error} "
                                                 f"(log: {render_copy.log_path(self.frame_dir)})")
                _write_json(path, state)
        return {"state": status, "error": state.get("error"),
                "removed": state.get("removed"), "size": state.get("size"),
                "reused": bool(self.job["render_copy"].get("reused"))}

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
        copy = self._poll_copy(now)
        live = [w for w in workers if w["state"] == RUNNING]
        if copy is not None and copy["state"] == RUNNING:
            live.append(copy)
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
            "render_copy": copy,
        }
        _write_json(self.frame_dir / PROGRESS_FILE, self.progress)
        if state != RUNNING:
            _release_lock(self.frame_dir, self.job.get("job"))
            if _ACTIVE.get(str(self.frame_dir)) is self:
                del _ACTIVE[str(self.frame_dir)]
        return self.progress

    def stop(self, kill: bool = False) -> None:
        """Ask the children to stop after their current frame; ``kill`` terminates them now
        (only children this session started). A copy maker this session started is
        terminated either way: a half-made copy is of no use, the next render makes it."""
        request_stop(self.frame_dir)
        doomed = self.all_processes() if kill else [self.copy_process]
        for process in doomed:
            if process is not None and process.poll() is None:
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


def wait_for_copy(job: dict, beat, sleep=time.sleep):
    """Wait until the job's render copy is made; returns its path, or ``None`` when the
    ``stop`` file appears first. ``beat()`` is called between looks (the worker's
    heartbeat). Raises :class:`RenderCopyError` when the copy maker failed or went silent."""
    frame_dir = Path(job["frame_dir"])
    wanted = job["render_copy"]
    path = render_copy.state_path(frame_dir)
    while True:
        if (frame_dir / STOP_FILE).exists():
            return None
        state = _read_json(path, {}) or {}
        if state.get("key") == wanted["key"]:
            if state.get("state") == DONE:
                return Path(wanted["path"])
            if state.get("state") in FINAL:
                raise RenderCopyError(f"the render copy was not made: {state.get('error')}")
            if not _state_live(state, time.time()):
                raise RenderCopyError("the render copy maker stopped answering (log: "
                                      f"{render_copy.log_path(frame_dir)})")
        else:
            raise RenderCopyError("no render copy is being made for this render")
        beat()
        sleep(COPY_POLL)


def run_worker(job_path, index: int, render_frame, open_copy=None) -> dict:
    """Render worker ``index``'s share of the job, skipping frames already on disk.

    ``render_frame(unit, frame, layers)`` renders the missing ``layers`` of one frame.
    Updates the worker state file (heartbeat) after every frame and stops early when the
    ``stop`` file appears. Returns the final state.

    A job with a render copy first waits for it (:func:`wait_for_copy`); then
    ``open_copy(path)``, if given, opens it and returns the ``render_frame`` to use.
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
        if job.get("render_copy") and share:
            path = wait_for_copy(job, save)
            if path is None:
                save(state=STOPPED)
                return state
            if open_copy is not None:
                render_frame = open_copy(path)
                save()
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


def make_copy(job_path, make) -> dict:
    """The copy maker: ``make(scene_name, path, beat)`` strips the open setup file and saves
    the render copy (``render_copy.make``). Writes the copy's state file: running with a
    heartbeat, then done with the key, or failed with the error. Returns the final state.

    The heartbeat, like a worker's, keeps waiting workers and a later Blender session from
    taking the copy maker for dead (:data:`STALE_AFTER`): a background thread writes it every
    :data:`COPY_BEAT` seconds, and ``make`` calls ``beat()`` between its steps. A Blender call
    that holds Python's lock (one long save) stops the thread until it returns."""
    job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    frame_dir = Path(job["frame_dir"])
    wanted = job["render_copy"]
    path = render_copy.state_path(frame_dir)
    state = {"state": RUNNING, "key": wanted["key"], "job": job["job"], "pid": os.getpid(),
             "beat": time.time()}
    writing = threading.Lock()

    def beat():
        with writing:  # the thread and ``make`` both beat; one writer of the .tmp at a time
            if state["state"] == RUNNING:
                state["beat"] = time.time()
                _write_json(path, state)

    def beat_quietly():
        try:
            beat()
        except OSError:
            pass  # a missed beat is retried at the next one; the copy goes on

    beat()
    stopped = threading.Event()

    def beat_until_stopped():
        while not stopped.wait(COPY_BEAT):
            beat_quietly()

    thread = threading.Thread(target=beat_until_stopped, name="fab-copy-heartbeat",
                              daemon=True)
    thread.start()
    try:
        try:
            info = make(job.get("scene"), Path(wanted["path"]), beat_quietly)
        finally:
            stopped.set()
            thread.join()
        state.update(info, state=DONE, beat=time.time())
    except BaseException as exc:
        state.update(state=FAILED, beat=time.time(), error=f"{type(exc).__name__}: {exc}")
        _write_json(path, state)
        raise
    _write_json(path, state)
    return state


def blender_copy_maker(scene_name, path, beat=None):
    """``make`` for :func:`make_copy` inside Blender: ``render_copy.make`` on the loaded
    setup file's scene, with ``beat()`` between its steps."""
    import bpy

    scene = bpy.data.scenes[scene_name] if scene_name else bpy.context.scene
    info = render_copy.make(scene, path, beat)
    return {"removed": len(info["removed"]), "size": info["size"]}


def blender_renderer(frame_dir, scene_name=None, engine_id: str = "CYCLES",
                     quality: str = KEY_DEFAULT_QUALITY, resolution: int = DEFAULT_RESOLUTION):
    """``render_frame`` for :func:`run_worker` inside Blender: ``render/passes.py`` on the
    loaded file's scene (posed at the animation's sample time, one file per layer), at
    ``quality`` and ``resolution``."""
    import bpy

    from . import passes

    scene = bpy.data.scenes[scene_name] if scene_name else bpy.context.scene
    passes.setup(scene, engine_id, resolution)

    def render_frame(unit, frame, layers):
        anim = animation(unit.tier, unit.animation)
        with passes.posed(scene, unit.tier, unit.animation, unit.direction, frame):
            for layer in layers:
                path = Path(frame_dir) / frame_path(unit.tier, unit.animation,
                                                    unit.direction, frame, layer)
                passes.render_layer(scene, layer, anim.boxes[layer], path, engine_id,
                                    quality, resolution)

    return render_frame


def worker_args(argv=None):
    """Arguments after ``--``: the package name, then the worker's own arguments."""
    argv = sys.argv if argv is None else argv
    rest = argv[argv.index("--") + 1 :]
    return rest[0], rest[1:]


def main(argv=None):
    """Child entry point. Prints one ready line as JSON; with ``<job.json> <index>`` after
    the package name, then renders that worker's share (``<job.json> copy``: makes the
    render copy; ``<fit.json> fit``: runs the crop-box fit check, ``render/fit_job.py``)."""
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
    if len(args) >= 2 and args[1] == FIT_INDEX:
        from . import fit_job

        state = fit_job.run_checker(args[0], fit_job.blender_checker, fit_job.blender_open_copy)
        print(f"FAB_FIT_END {json.dumps(state)}", flush=True)
    elif len(args) >= 2 and args[1] == COPY_INDEX:
        state = make_copy(args[0], blender_copy_maker)
        print(f"FAB_COPY_END {json.dumps(state)}", flush=True)
    elif len(args) >= 2:
        job_path, index = args[0], int(args[1])
        job = json.loads(Path(job_path).read_text(encoding="utf-8"))

        def renderer():
            return blender_renderer(job["frame_dir"], job.get("scene"), job["engine"],
                                    job.get("quality", KEY_DEFAULT_QUALITY),
                                    job.get("resolution", DEFAULT_RESOLUTION))

        if job.get("render_copy"):
            def open_copy(path):
                if Path(bpy.data.filepath or ".").resolve() != Path(path).resolve():
                    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
                return renderer()

            state = run_worker(job_path, index, None, open_copy)
        else:
            state = run_worker(job_path, index, renderer())
        print(f"FAB_WORKER_END {json.dumps(state)}", flush=True)
