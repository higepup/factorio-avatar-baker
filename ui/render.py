# SPDX-License-Identifier: GPL-3.0-or-later
"""The panel's render: names for the mod, and the session that follows a render to the mod
folder. Pure Python (no bpy), so tests drive it without Blender; ``ui/operators.py`` starts
it and calls :meth:`RenderSession.tick` from a ``bpy.app.timers`` callback.

A session goes RENDERING → PACKING → DONE, or ends STOPPED / FAILED. Packing (sheets, then
the mod's text files: ``output/export.py``) runs in a thread, so Blender stays usable; it
touches no Blender data. Only one session at a time (:func:`busy`).
"""

import re
import threading
import unicodedata
from pathlib import Path

from ..contract.camera import DEFAULT_RESOLUTION, RESOLUTIONS, sprite_scale
from ..output.export import export_mod
from ..output.mod import ANIMATIONS_LUA, ModError, ModSpec
from ..render import render_copy, workers

RENDERING = "rendering"
PACKING = "packing"
DONE = "done"
STOPPED = "stopped"
FAILED = "failed"
BUSY = (RENDERING, PACKING)

#: Seconds between two ticks of the panel's timer.
TICK = 0.5

#: Folder next to the working copy that holds the frames: ``<stem>_frames``; a 2× render
#: uses ``<stem>_frames_2x``, so switching resolution back finds the old frames.
FRAMES_SUFFIX = "_frames"

_MOD_SUFFIX = "-character"


# --- names ---------------------------------------------------------------------------------


def slug(text: str) -> str:
    """Lower-case ASCII letters and digits joined by ``-``: ``"Nova Star!"`` → ``nova-star``.
    Accents are dropped (``é`` → ``e``); other scripts give nothing."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


def derived_names(character: str) -> dict:
    """Mod name, skin id and title made from the character name (design/features/
    mod-output.md): ``Nova`` → ``nova-character``, ``nova``, ``Nova character skin``.
    Empty values when the name has no usable letters."""
    base = slug(character)[:39].strip("-")
    name = character.strip()
    return {
        "mod_name": f"{base}{_MOD_SUFFIX}" if base else "",
        "skin_id": base,
        "title": f"{name} character skin" if name else "",
    }


def mod_spec(character: str, mod_name: str = "", skin_id: str = "", title: str = "",
             resolution: int = DEFAULT_RESOLUTION) -> ModSpec:
    """The :class:`ModSpec` of the panel's settings; a blank field takes the name derived from
    the character name. Raises ``ModError`` with a message for the user."""
    character = character.strip()
    derived = derived_names(character)
    mod_name = mod_name.strip() or derived["mod_name"]
    skin_id = skin_id.strip() or derived["skin_id"]
    title = title.strip() or derived["title"]
    if not character:
        raise ModError("Type a character name")
    if not mod_name or not skin_id:
        raise ModError("Type a mod name and skin id (the character name has no Latin letters)")
    return ModSpec(name=mod_name, skin_id=skin_id, title=title, character_name=character,
                   resolution=resolution)


def frames_dir(blend_path, resolution: int = DEFAULT_RESOLUTION) -> Path:
    """The frame folder of a working copy: ``<folder>/<stem>_frames``, at 2×
    ``<stem>_frames_2x``. Frames of each resolution keep their own folder (and stamps)."""
    blend_path = Path(blend_path)
    suffix = FRAMES_SUFFIX if resolution == DEFAULT_RESOLUTION else f"{FRAMES_SUFFIX}_{resolution}x"
    return blend_path.with_name(blend_path.stem + suffix)


_SCALE = re.compile(rb"^\s*scale = ([0-9.]+),$", re.MULTILINE)
#: ``animations.lua`` path → ((mtime_ns, size), resolution or None): the panel redraws often.
_WRITTEN: dict = {}


def written_resolution(mod_dir) -> int | None:
    """The resolution the mod in ``mod_dir`` was written at, from the ``scale`` in its
    ``animations.lua``; ``None`` when there is none or it is not one this extension writes."""
    path = Path(mod_dir) / ANIMATIONS_LUA
    try:
        stat = path.stat()
    except OSError:
        return None
    stamp = (stat.st_mtime_ns, stat.st_size)
    cached = _WRITTEN.get(str(path))
    if cached is not None and cached[0] == stamp:
        return cached[1]
    found = None
    try:
        match = _SCALE.search(path.read_bytes())
    except OSError:
        match = None
    if match is not None:
        try:
            scale = float(match.group(1))
        except ValueError:
            scale = None
        found = next((r for r in RESOLUTIONS if sprite_scale(r) == scale), None)
    _WRITTEN[str(path)] = (stamp, found)
    return found


def resolution_warning(mod_dir, resolution: int) -> tuple[str, ...]:
    """The panel's warning lines when the picked resolution differs from the one the mod in
    ``mod_dir`` was written at: writing it changes the Lua, so the version goes up. Empty
    when they match or no mod is written yet (its first version is not a bump)."""
    written = written_resolution(mod_dir)
    if written is None or written == resolution:
        return ()
    return (f"Mod written at {written}×: {resolution}× changes its Lua,",
            "so the mod version goes up and every player",
            "needs the new version")


def format_eta(seconds) -> str:
    """``None`` → estimating; under a minute → seconds; else whole minutes (rounded up)."""
    if seconds is None:
        return "estimating time left"
    if seconds < 60:
        return f"{max(0, round(seconds))} s left"
    minutes = int(-(-seconds // 60))
    if minutes < 60:
        return f"{minutes} min left"
    return f"{minutes // 60} h {minutes % 60:02d} min left"


def progress_text(progress: dict) -> str:
    """``"312 / 1528 frames · 4 min left"`` for the progress bar."""
    done, total = progress.get("frames_done", 0), progress.get("frames_total", 0)
    return f"{done} / {total} frames · {format_eta(progress.get('eta_seconds'))}"


# --- session -------------------------------------------------------------------------------


class RenderSession:
    """Follows one render to the mod folder. ``job`` is a ``workers.RenderJob`` rendering into
    ``frame_dir``; without one the session only packs what is there (Write Mod).
    ``export(frame_dir, mod_dir, spec, progress)`` defaults to ``output.export.export_mod``."""

    def __init__(self, frame_dir, mod_dir, spec: ModSpec, label: str, job=None,
                 export=export_mod):
        self.job = job
        self.frame_dir = Path(frame_dir)
        self.mod_dir = Path(mod_dir)
        self.spec = spec
        self.label = label
        self.export = export
        self.phase = RENDERING
        self.progress = None
        self.result = None  # output.export.Export when DONE
        self.message = ""
        self.sheets_done = 0
        self._thread = None
        self._error = None
        if job is None:
            self._start_packing()

    @property
    def busy(self) -> bool:
        return self.phase in BUSY

    @property
    def fraction(self) -> float:
        if self.phase == RENDERING and self.progress:
            return float(self.progress.get("fraction", 0.0))
        return 1.0 if self.phase != RENDERING else 0.0

    def status(self) -> str:
        """One line for the panel."""
        if self.phase == RENDERING:
            if self.progress is None:
                return f"{self.label}: starting"
            return f"{self.label}: {progress_text(self.progress)}"
        if self.phase == PACKING:
            return f"Packing sheets: {self.sheets_done} written"
        return self.message

    def tick(self) -> bool:
        """Advance; returns whether the session is still busy (keep the timer going)."""
        if self.phase == RENDERING:
            self.progress = self.job.poll()
            state = self.progress["state"]
            if state == workers.DONE:
                self._start_packing()
            elif state == workers.STOPPED:
                self._end(STOPPED, f"{self.label} stopped at {self.progress['frames_done']} / "
                                   f"{self.progress['frames_total']} frames: Render resumes it")
            elif state == workers.FAILED:
                self._end(FAILED, f"{self.label} failed: {self._worker_error()}")
        if self.phase == PACKING and not self._thread.is_alive():
            self._thread.join()
            if self._error is not None:
                self._end(FAILED, f"Writing the mod failed: {self._error}")
            else:
                self._end(DONE, self._done_message())
        return self.busy

    def wait(self, timeout=None, interval: float = 0.2) -> str:
        """Tick until the session ends (tests); returns the phase."""
        import time

        end = None if timeout is None else time.monotonic() + timeout
        while self.tick():
            if end is not None and time.monotonic() > end:
                break
            time.sleep(interval)
        return self.phase

    def stop(self) -> None:
        """Ask the render to stop after each worker's current frame (packing can't stop)."""
        if self.phase == RENDERING:
            self.job.stop()

    # --- internals -------------------------------------------------------------------------

    def _start_packing(self):
        self.phase = PACKING

        def counted(_path):
            self.sheets_done += 1

        def run():
            try:
                self.result = self.export(self.frame_dir, self.mod_dir, self.spec, counted)
            except Exception as exc:  # reported in the panel
                self._error = exc

        self._thread = threading.Thread(target=run, name="fab-export", daemon=True)
        self._thread.start()

    def _end(self, phase, message):
        self.phase = phase
        self.message = message

    def _worker_error(self) -> str:
        copy = (self.progress or {}).get("render_copy") or {}
        if copy.get("state") == workers.FAILED:
            log = render_copy.log_path(self.frame_dir)
            return f"making the render copy failed: {copy.get('error')} (log: {log})"
        for worker in (self.progress or {}).get("workers", []):
            if worker.get("state") == workers.FAILED:
                log = workers.worker_log_path(self.frame_dir, worker["index"])
                return f"{worker.get('error') or 'worker exited'} (log: {log})"
        return "frames missing"

    def _done_message(self) -> str:
        result = self.result
        text = f"Wrote {result.mod_dir} (version {result.spec.version})"
        if result.bumped:
            text += (f": the Lua changed, so the version went up from {result.previous_version}"
                     "; every player needs this version")
        return text


#: Tests only: ``make(blend) -> command(index, job_path)`` replaces the child Blender command
#: (``workers.start_render``'s ``command``), as the extension isn't installed there.
child_command = None

#: The session of this Blender session (one render at a time).
current: RenderSession | None = None


def busy() -> bool:
    return current is not None and current.busy

#: Lines of the last crop-box fit check (``render.fit.summary``); ``None`` before the first
#: check of this Blender session or file, and while a check runs. Python state only, like
#: :data:`current`.
fit_lines: list[str] | None = None

#: The background fit check Render started (``render.fit_job.FitJob``), until it ends.
fit_job = None

#: Why the last background fit check gave no lines (failed, stopped); ``None`` otherwise.
fit_error: str | None = None

#: ``(done, total)`` evaluations of the Check Fit button's check while it runs, else ``None``.
fit_progress: tuple[int, int] | None = None


def follow_fit(job) -> None:
    """Show ``job``'s result when it is there (:func:`poll_fit`); the old lines go now."""
    global fit_job, fit_lines, fit_error
    fit_job, fit_lines, fit_error = job, None, None
    poll_fit()


def poll_fit() -> bool:
    """Advance the background fit check: its lines go to :data:`fit_lines` once written.
    Returns whether it is still running (keep the timer going)."""
    global fit_job, fit_lines, fit_error
    if fit_job is None:
        return False
    state = fit_job.poll()
    if state == "running":
        return True
    if state == "done":
        fit_lines = fit_job.lines
    else:
        fit_error = fit_job.error
    fit_job = None
    return False


def fit_checking() -> bool:
    """A fit check is running: Check Fit's, or Render's in the background."""
    return fit_progress is not None or fit_job is not None


def forget_fit() -> None:
    """A newly loaded file has not been checked; a background check still running is ended
    (nobody would read its result)."""
    global fit_job, fit_lines, fit_error, fit_progress
    if fit_job is not None:
        fit_job.end()
    fit_job, fit_lines, fit_error, fit_progress = None, None, None, None
