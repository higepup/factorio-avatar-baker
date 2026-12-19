# SPDX-License-Identifier: GPL-3.0-or-later
"""The crop-box fit check of a render, in a background Blender (the fit checker).

Render must not wait for ``render.fit.check``: on a real avatar it takes tens of seconds.
So the panel's Render starts one more child Blender next to the render workers. It waits
for the render copy like a worker (``workers.wait_for_copy``), opens it, runs
``fit.check`` for the rendered tiers and writes the summary lines to ``fit.json`` in the
frame folder. The panel's timer reads that file (:meth:`FitJob.poll`) and shows the lines
when they are there. With no render copy (nothing left to render) it opens the saved setup
file instead. See docs/fit.md and decision 0035.

``fit.json`` is the request and the result: the parent writes ``running`` with the key,
tiers, scene and render copy; the child adds a heartbeat, then ``done`` with ``lines`` or
``failed`` with ``error``. The key hashes :data:`FIT_VERSION`, the render copy's key (every
unit's source token, ``render/fingerprint.py``) and the tiers, so a render that changes
nothing visible reuses the last result and starts no child.

A warning only: a failed or killed checker never stops or fails the render.

Pure Python: the Blender part (:func:`blender_checker`) imports bpy inside.
"""

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

from . import workers

FIT_FILE = "fit.json"
LOG_FILE = "fit.log"

#: The child's role on its command line (``<fit.json> fit``), like ``workers.COPY_INDEX``.
FIT_INDEX = workers.FIT_INDEX

#: Bump when ``render.fit`` reports differently for the same avatar, so an old result
#: isn't reused.
FIT_VERSION = 1

RUNNING = workers.RUNNING
DONE = workers.DONE
FAILED = workers.FAILED
STOPPED = workers.STOPPED


def fit_path(frame_dir) -> Path:
    return Path(frame_dir) / FIT_FILE


def log_path(frame_dir) -> Path:
    return Path(frame_dir) / LOG_FILE


def fit_key(copy_key: str, tiers=None) -> str:
    """Key of a fit result: the check's version, the render copy's key and the tiers
    checked (``None`` = all)."""
    data = [FIT_VERSION, copy_key, None if tiers is None else sorted(tiers)]
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()[:20]


def read(frame_dir) -> dict:
    return workers._read_json(fit_path(frame_dir), {}) or {}


class FitJob:
    """Follows one fit check. ``lines`` is the summary once ``state`` is ``done``;
    ``error`` says why when ``failed``. ``process`` is the child (``None`` when reused)."""

    def __init__(self, frame_dir, key, process=None):
        self.frame_dir = Path(frame_dir)
        self.key = key
        self.process = process
        self.state = RUNNING
        self.lines = None
        self.error = None

    @property
    def pending(self) -> bool:
        return self.state == RUNNING

    def poll(self) -> str:
        """Read ``fit.json``; returns the state. A child that exited without a final state
        (crashed, killed) is ``failed``; a file another fit check took over is ``failed``."""
        if not self.pending:
            return self.state
        data = read(self.frame_dir)
        if data.get("key") != self.key:
            self._end(FAILED, error="another fit check replaced this one")
        elif data.get("state") == DONE:
            self._end(DONE, lines=list(data.get("lines") or []))
        elif data.get("state") in (FAILED, STOPPED):
            self._end(data["state"], error=data.get("error") or "stopped")
        elif self.process is not None and self.process.poll() is not None:
            self._end(FAILED, error=f"the fit checker exited ({self.process.returncode}); "
                                    f"log: {log_path(self.frame_dir)}")
        return self.state

    def alive(self) -> bool:
        """The check is still running in a child this session started."""
        return (self.poll() == RUNNING and self.process is not None
                and self.process.poll() is None)

    def end(self) -> None:
        """Terminate the child (a newer check replaces it); a no-op once it has exited."""
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
        if self.pending:
            self._end(FAILED, error="replaced by a newer fit check")

    def wait(self, timeout=None, interval: float = 0.2) -> str:
        """Poll until the check ends (tests); returns the state."""
        end = None if timeout is None else time.monotonic() + timeout
        while self.poll() == RUNNING:
            if end is not None and time.monotonic() > end:
                break
            time.sleep(interval)
        return self.state

    def _end(self, state, lines=None, error=None):
        self.state, self.lines, self.error = state, lines, error


def start(frame_dir, job: dict, source, tiers=None, *, blend=None, scene=None, package=None,
          binary=None, command=None, previous=None) -> FitJob:
    """Start the fit check of a render that ``workers.start_render`` started (``job`` is its
    ``job.json`` data), unless ``fit.json`` holds a finished result with the same key; returns
    at once. ``source`` is the render's source token (string or function of the unit).

    The child is ``workers.child_command(binary, package, opens, [fit.json, "fit"])``: it opens
    nothing when the job has a render copy (it waits for it and opens it), else ``blend``.
    ``command(index, path)`` replaces that, for tests, as in ``workers.start_render``.

    ``previous`` is the check the panel still follows, if any: with the same key and its
    child still running it is returned as it is (no second child); otherwise its child is
    ended, so two checkers never write ``fit.json`` at once.
    """
    frame_dir = Path(frame_dir)
    copy = job.get("render_copy")
    copy_key = copy["key"] if copy else workers.copy_tokens(source, scene)
    key = fit_key(copy_key, tiers)
    if previous is not None:
        if previous.key == key and previous.frame_dir == frame_dir and previous.alive():
            return previous
        previous.end()
    old = read(frame_dir)
    if old.get("key") == key and old.get("state") == DONE:
        found = FitJob(frame_dir, key)
        found.poll()
        return found
    if command is None and copy is None and blend is None:
        raise ValueError("the fit check needs the render copy or the saved setup file")
    frame_dir.mkdir(parents=True, exist_ok=True)
    request = {"state": RUNNING, "key": key, "beat": time.time(), "job": job.get("job"),
               "frame_dir": str(frame_dir), "scene": scene,
               "tiers": None if tiers is None else sorted(tiers), "render_copy": copy}
    path = fit_path(frame_dir)
    workers._write_json(path, request)
    if command is None:
        if binary is None:
            import bpy

            binary = bpy.app.binary_path
        if package is None:
            package = __package__.rsplit(".", 1)[0]

        def command(index, request_path):
            return workers.child_command(binary, package, None if copy else blend,
                                         [request_path, index])

    try:
        with open(log_path(frame_dir), "wb") as log:
            process = subprocess.Popen(
                command(FIT_INDEX, str(path)), stdin=subprocess.DEVNULL, stdout=log,
                stderr=subprocess.STDOUT, **workers.popen_options())
    except BaseException as exc:
        request.update(state=FAILED, error=f"{type(exc).__name__}: {exc}")
        workers._write_json(path, request)
        raise
    return FitJob(frame_dir, key, process)


class Stopped(Exception):
    """The render was stopped while the fit checker ran (the ``stop`` file appeared)."""


def run_checker(request_path, check, open_copy=None, sleep=time.sleep) -> dict:
    """The fit checker (child side). With a render copy in the request, waits for it
    (``workers.wait_for_copy``, heartbeat kept, ``stop`` honoured) and calls
    ``open_copy(path)``; then ``check(scene_name, tiers, stopped)`` returns the summary
    lines. ``stopped()`` is true once the render's ``stop`` file exists: ``check`` calls it
    between steps and raises :class:`Stopped`, so a stopped render takes its checker with it.
    Writes ``fit.json``: done with ``lines``, failed with ``error``, or stopped. Returns the
    final state."""
    path = Path(request_path)
    state = json.loads(path.read_text(encoding="utf-8"))
    key = state["key"]
    stop_file = Path(state["frame_dir"]) / workers.STOP_FILE

    def save(**changes):
        current = workers._read_json(path, {}) or {}
        if current.get("key") not in (None, key):
            return  # a newer fit check took the file over: leave it alone
        state.update(changes, pid=os.getpid(), beat=time.time())
        workers._write_json(path, state)

    def stopped():
        return stop_file.exists()

    save()
    try:
        copy = state.get("render_copy")
        if copy:
            found = workers.wait_for_copy({"frame_dir": state["frame_dir"],
                                           "render_copy": copy}, save, sleep)
            if found is None:
                save(state=STOPPED, error="the render was stopped before the render copy")
                return state
            if open_copy is not None:
                open_copy(found)
                save()
        lines = check(state.get("scene"), state.get("tiers"), stopped)
        save(state=DONE, lines=list(lines))
    except Stopped:
        save(state=STOPPED, error="the render was stopped")
    except BaseException as exc:
        save(state=FAILED, error=f"{type(exc).__name__}: {exc}")
        raise
    return state


def blender_checker(scene_name, tiers, stopped=lambda: False):
    """``check`` for :func:`run_checker` inside Blender: ``fit.summary`` of ``fit.steps``
    on the open file's scene (the render copy, or the saved setup file), with ``stopped()``
    looked at after each step (:class:`Stopped`)."""
    import bpy

    from . import fit

    scene = bpy.data.scenes[scene_name] if scene_name else bpy.context.scene
    run = fit.steps(scene, tiers)
    try:
        while True:
            try:
                next(run)
            except StopIteration as done:
                return fit.summary(done.value)
            if stopped():
                raise Stopped
    finally:
        run.close()


def blender_open_copy(path):
    """``open_copy`` for :func:`run_checker` inside Blender."""
    import bpy

    if Path(bpy.data.filepath or ".").resolve() != Path(path).resolve():
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)

