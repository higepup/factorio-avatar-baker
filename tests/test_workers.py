# SPDX-License-Identifier: GPL-3.0-or-later
"""Render workers without Blender: launch command, units, split, stamps, lock, resume and
progress, with tests/workers_fake_child.py standing in for the child Blender."""

import hashlib
import importlib
import json
import os
import subprocess
import sys
import threading
import time

import pytest
from conftest import PACKAGE, ROOT

workers = importlib.import_module(f"{PACKAGE}.render.workers")
animations = importlib.import_module(f"{PACKAGE}.contract.animations")

FAKE_CHILD = str(ROOT / "tests" / "workers_fake_child.py")
#: mech hover: 5 frames × 8 directions, main + shadow.
HOVER = dict(tiers=["mech"], animations=["idle_with_gun_in_air"])


# --- launch command ------------------------------------------------------------------------


def test_child_command_shape():
    cmd = workers.child_command("/bin/blender", "bl_ext.user_default.x", "work.blend", [3, "a"])
    assert cmd[:3] == ["/bin/blender", "-b", "work.blend"]
    assert cmd[cmd.index("--addons") + 1] == "bl_ext.user_default.x"
    assert cmd.index("--addons") < cmd.index("--python-expr")
    assert cmd[cmd.index("--python-expr") + 1] == workers.PYTHON_EXPR
    assert cmd[cmd.index("--") :] == ["--", "bl_ext.user_default.x", "3", "a"]


def test_child_command_without_blend():
    cmd = workers.child_command("/bin/blender", "pkg")
    assert cmd[:2] == ["/bin/blender", "-b"]
    assert cmd[2] == "--addons"


def test_worker_args_ignores_blender_args():
    argv = ["blender", "-b", "x.blend", "--python-expr", "...", "--", "pkg", "1", "2"]
    assert workers.worker_args(argv) == ("pkg", ["1", "2"])


def test_python_expr_imports_package_from_argv(tmp_path):
    """The expression resolves ``<package>.render.workers`` from the argument after ``--``."""
    pkg = tmp_path / "fakepkg" / "render"
    pkg.mkdir(parents=True)
    (tmp_path / "fakepkg" / "__init__.py").write_text("")
    (pkg / "__init__.py").write_text("")
    (pkg / "workers.py").write_text("def main():\n    print('ok ' + __name__)\n")
    out = subprocess.run(
        [sys.executable, "-c", workers.PYTHON_EXPR, "--", "fakepkg"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert out.stdout.strip() == "ok fakepkg.render.workers"


def test_no_ctypes():
    source = (ROOT / "render" / "workers.py").read_text()
    assert "ctypes" not in source.replace("No ctypes", "")
    assert "os.kill" not in source


# --- units and split -----------------------------------------------------------------------


def test_select_units_all_and_subsets():
    every = workers.select_units()
    expected = sum(a.directions for t in animations.TIERS for a in t.animations)
    assert len(every) == expected == len(set(every))
    heavy = workers.select_units(tiers=["heavy"])
    assert {u.tier for u in heavy} == {"heavy"}
    assert len(heavy) == sum(a.directions for a in animations.tier("heavy").animations)
    hover = workers.select_units(**HOVER)
    assert [u.direction for u in hover] == list(range(8))
    assert len(workers.select_units(**HOVER, directions=[0, 3, 99])) == 2
    running = workers.select_units(animations=["running"])
    assert {u.tier for u in running} == {"none", "heavy", "power"}
    with pytest.raises(KeyError):
        workers.select_units(tiers=["mech"], animations=["running"])
    with pytest.raises(KeyError):
        workers.select_units(tiers=["nope"])


def test_split_balances_and_drops_empty():
    units = workers.select_units(tiers=["none"])
    shares = workers.split_units(units, 4)
    assert sorted(u for s in shares for u in s) == sorted(units)
    loads = [sum(u.frames() for u in s) for s in shares]
    assert max(loads) - min(loads) <= 26
    assert all(s == sorted(s) for s in shares)
    weights = {u: 0 for u in units}
    weights[units[0]] = 5
    assert workers.split_units(units, 4, weights) == [[units[0]]]
    with pytest.raises(ValueError):
        workers.split_units(units, 0)


# --- stamps --------------------------------------------------------------------------------


def _touch_frames(frame_dir, unit, frames):
    for frame in frames:
        for path in unit.frame_files(frame_dir, frame):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x")


def test_stamps_discard_only_stale_units(tmp_path):
    a, b = workers.select_units(**HOVER, directions=[0, 1])
    _touch_frames(tmp_path, a, range(5))
    _touch_frames(tmp_path, b, range(3))
    tmp = a.frame_files(tmp_path, 0)[0].with_name("leftover.png.tmp")
    tmp.write_bytes(b"x")
    # No stamp yet: frames of unknown origin are stale.
    assert workers.apply_stamps(tmp_path, [a, b], "CYCLES", "src1") == [a, b]
    assert a.missing(tmp_path) == list(range(5))
    _touch_frames(tmp_path, a, range(5))
    _touch_frames(tmp_path, b, range(3))
    # Same key: kept.
    assert workers.apply_stamps(tmp_path, [a, b], "CYCLES", "src1") == []
    assert b.missing(tmp_path) == [3, 4]
    # New source for one unit only: the other unit's stamp entry survives.
    assert workers.apply_stamps(tmp_path, [a], "CYCLES", "src2") == [a]
    assert a.missing(tmp_path) == list(range(5))
    assert b.missing(tmp_path) == [3, 4]
    assert workers.apply_stamps(tmp_path, [b], "CYCLES", "src1") == []
    # Another engine is another key.
    assert workers.apply_stamps(tmp_path, [b], "OTHER", "src1") == [b]


def test_quality_and_resolution_are_in_the_key(tmp_path):
    unit = workers.Unit("mech", "idle_with_gun_in_air", 0)
    anim = workers.animation(unit.tier, unit.animation)
    boxes = {layer: [b.left, b.top, b.right, b.bottom] for layer, b in anim.boxes.items()}
    before_presets = hashlib.sha256(json.dumps(
        [workers.STAMP_VERSION, "CYCLES", "src", unit.as_list(), anim.frames, anim.directions,
         anim.loop, anim.prop, boxes], sort_keys=True).encode()).hexdigest()[:20]
    # Fast at 1x is what every render used before presets: frames on disk are kept.
    assert workers.unit_key(unit, "CYCLES", "src") == before_presets
    assert workers.unit_key(unit, "CYCLES", "src", "FAST", 1) == before_presets
    keys = {workers.unit_key(unit, "CYCLES", "src", q, r)
            for q in ("FAST", "BEST") for r in (1, 2)}
    assert len(keys) == 4
    _touch_frames(tmp_path, unit, range(5))
    workers.apply_stamps(tmp_path, [unit], "CYCLES", "src")
    _touch_frames(tmp_path, unit, range(5))
    assert workers.apply_stamps(tmp_path, [unit], "CYCLES", "src", "FAST", 1) == []
    assert workers.apply_stamps(tmp_path, [unit], "CYCLES", "src", "BEST", 1) == [unit]
    assert unit.missing(tmp_path) == list(range(5))


def test_source_per_unit(tmp_path):
    """A source function gives each unit its own token: a change seen by one unit (its
    outfit, its action) discards only that unit's frames."""
    a = workers.Unit("mech", "idle_with_gun_in_air", 0)
    b = workers.Unit("mech", "idle_with_gun_in_air", 1)
    c = workers.Unit("heavy", "idle", 0)
    tokens = {a: "x", b: "x", c: "y"}
    workers.apply_stamps(tmp_path, [a, b, c], "CYCLES", tokens.__getitem__)
    for unit in (a, b, c):
        _touch_frames(tmp_path, unit, range(unit.frames()))
    assert workers.apply_stamps(tmp_path, [a, b, c], "CYCLES", tokens.__getitem__) == []
    tokens[c] = "z"
    assert workers.apply_stamps(tmp_path, [a, b, c], "CYCLES", tokens.__getitem__) == [c]
    assert a.missing(tmp_path) == [] and b.missing(tmp_path) == []
    # A plain string is the same token for every unit.
    assert workers.unit_source("s", a) == workers.unit_source("s", c) == "s"


# --- render with fake children -------------------------------------------------------------


@pytest.fixture
def fake(monkeypatch):
    workers._ACTIVE.clear()
    monkeypatch.setenv("FAB_FAKE_DELAY", "0")
    for name in ("FAB_FAKE_FAIL_AT", "FAB_FAKE_HANG_AT", "FAB_FAKE_COPY_GATE",
                 "FAB_FAKE_COPY_DELAY", "FAB_FAKE_COPY_FAIL", "FAB_FAKE_SETUP"):
        monkeypatch.delenv(name, raising=False)

    def command(index, job_path):
        return [sys.executable, FAKE_CHILD, job_path, str(index)]

    yield command
    for job in list(workers._ACTIVE.values()):
        for process in job.all_processes():
            if process.poll() is None:
                process.kill()
                process.wait()
    workers._ACTIVE.clear()


def _mtimes(frame_dir):
    return {p: p.stat().st_mtime_ns for p in frame_dir.glob("mech/**/*.png")}


def _until(condition, what, timeout=60.0):
    """Wait for ``condition()`` (a state a child reaches and keeps, not a moment in time)."""
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, f"timed out waiting for {what}"
        time.sleep(0.01)


def _finish(job, timeout=60.0):
    """Wait until every child this session started has exited, then return the progress.

    ``job.wait`` alone returns once the state files are final, while the children may still
    be exiting with their log files open (Windows then refuses to delete those files)."""
    for process in job.all_processes():
        process.wait(timeout=timeout)
    progress = job.wait(timeout=timeout, interval=0.05)
    assert progress["state"] != workers.RUNNING, progress
    return progress


def test_job_carries_quality_and_resolution(tmp_path, fake):
    units = workers.select_units(**HOVER, directions=[0])
    job = workers.start_render(tmp_path, units, 1, "src", command=fake, quality="BEST",
                               resolution=2)
    _finish(job)
    saved = json.loads((tmp_path / workers.JOB_FILE).read_text())
    assert (saved["quality"], saved["resolution"]) == ("BEST", 2)
    stamp = json.loads(workers.stamp_path(tmp_path, *units[0].as_list()[:2]).read_text())
    assert stamp["directions"]["0"] == workers.unit_key(units[0], "CYCLES", "src", "BEST", 2)


def test_full_render_and_progress(tmp_path, fake):
    units = workers.select_units(**HOVER)
    job = workers.start_render(tmp_path, units, 3, "src", command=fake)
    assert len(job.processes) == 3
    progress = job.wait(timeout=60, interval=0.05)
    assert progress["state"] == workers.DONE, progress
    assert progress["frames_done"] == progress["frames_total"] == 40
    assert progress["eta_seconds"] == 0.0
    assert all(not u.missing(tmp_path) for u in units)
    assert len(list(tmp_path.glob("mech/**/*.png"))) == 80
    on_disk = json.loads((tmp_path / workers.PROGRESS_FILE).read_text())
    assert on_disk["state"] == workers.DONE and on_disk["frames_done"] == 40
    assert sum(w["rendered"] for w in on_disk["workers"]) == 40
    assert not (tmp_path / workers.LOCK_FILE).exists()
    assert not workers.render_running(tmp_path)


def test_switching_engine_renders_again(tmp_path, fake):
    """The engine is in every unit's stamp key and in job.json: the same render with the
    other engine discards the frames and renders them all again; switching back does too."""
    units = workers.select_units(**HOVER)
    for engine_id, rendered in (("CYCLES", 40), ("CYCLES", 0), ("EEVEE", 40), ("CYCLES", 40)):
        job = workers.start_render(tmp_path, units, 2, "src", engine_id=engine_id,
                                   command=fake)
        assert job.job["engine"] == engine_id
        assert json.loads((tmp_path / workers.JOB_FILE).read_text())["engine"] == engine_id
        progress = _finish(job)
        assert progress["state"] == workers.DONE, progress
        assert progress["frames_done_at_start"] == 40 - rendered, (engine_id, progress)


def test_unknown_engine_is_refused(tmp_path, fake):
    with pytest.raises(KeyError, match="BLENDER_WORKBENCH"):
        workers.start_render(tmp_path, workers.select_units(**HOVER), 1, "src",
                             engine_id="BLENDER_WORKBENCH", command=fake)
    assert not (tmp_path / workers.LOCK_FILE).exists()


def test_unknown_quality_is_refused(tmp_path, fake):
    with pytest.raises(KeyError, match="ULTRA"):
        workers.start_render(tmp_path, workers.select_units(**HOVER), 1, "src",
                             quality="ULTRA", command=fake)
    assert not (tmp_path / workers.LOCK_FILE).exists()


def test_killed_render_resumes_without_rerendering(tmp_path, fake, monkeypatch):
    # Each worker renders 4 frames, writes the first layer of its 5th and hangs there: the
    # kill comes at that known point, with a half-written frame on disk.
    monkeypatch.setenv("FAB_FAKE_HANG_AT", "4")
    units = workers.select_units(**HOVER)
    job = workers.start_render(tmp_path, units, 2, "src", command=fake)
    markers = [workers.worker_state_path(tmp_path, i).with_suffix(".hang") for i in range(2)]
    _until(lambda: all(m.exists() for m in markers), "both workers to hang")
    for process in job.processes:
        process.kill()
        process.wait()
    progress = job.poll()
    assert progress["state"] == workers.FAILED
    assert progress["frames_done"] == 8
    assert not (tmp_path / workers.LOCK_FILE).exists()
    before = _mtimes(tmp_path)
    assert len(before) == 8 * 2 + 2  # 8 frames of main + shadow, 2 frames with one layer
    finished = sum(1 for u in units for f in range(5) if u.frame_done(tmp_path, f))
    assert finished == 8

    monkeypatch.delenv("FAB_FAKE_HANG_AT")
    job = workers.start_render(tmp_path, units, 2, "src", command=fake)
    assert job.job["frames_done_at_start"] == finished
    progress = _finish(job)
    assert progress["state"] == workers.DONE, progress
    # The half-written frames count as rendered: only their missing layer is written.
    assert sum(w["rendered"] for w in progress["workers"]) == 40 - finished
    assert sum(w["skipped"] for w in progress["workers"]) == finished
    after = _mtimes(tmp_path)
    assert all(after[path] == mtime for path, mtime in before.items())
    assert len(after) == 80


def test_second_start_is_refused(tmp_path, fake, monkeypatch):
    monkeypatch.setenv("FAB_FAKE_DELAY", "0.2")
    units = workers.select_units(**HOVER)
    job = workers.start_render(tmp_path, units, 1, "src", command=fake)
    # Same session, any folder.
    with pytest.raises(workers.RenderBusy):
        workers.start_render(tmp_path / "other", units, 1, "src", command=fake)
    # Another Blender session: no Popen objects, only the lock and the heartbeats.
    workers._ACTIVE.clear()
    assert workers.render_running(tmp_path)
    with pytest.raises(workers.RenderBusy):
        workers.start_render(tmp_path, units, 1, "src", command=fake)
    attached = workers.attach(tmp_path)
    assert attached.poll()["state"] == workers.RUNNING
    job.stop()
    assert job.wait(timeout=30, interval=0.05)["state"] == workers.STOPPED
    assert not workers.render_running(tmp_path)


def test_dead_lock_is_taken_over(tmp_path, fake, monkeypatch):
    units = workers.select_units(**HOVER, directions=[0])
    # A render whose Blender and workers died: lock left, heartbeat old.
    old = time.time() - workers.STALE_AFTER - 10
    (tmp_path / workers.LOCK_FILE).write_text(json.dumps({"job": "old", "workers": 1}))
    workers._write_json(workers.worker_state_path(tmp_path, 0),
                        {"state": workers.RUNNING, "beat": old})
    assert not workers.render_running(tmp_path)
    assert workers.attach(tmp_path) is None
    job = workers.start_render(tmp_path, units, 1, "src", command=fake)
    assert job.wait(timeout=30, interval=0.05)["state"] == workers.DONE
    # A lock being written right now (no worker list yet) counts as live.
    (tmp_path / workers.LOCK_FILE).write_text(json.dumps(
        {"job": "new", "created": time.time(), "starting": True}))
    assert workers.render_running(tmp_path)
    (tmp_path / workers.LOCK_FILE).write_text("")
    assert workers.render_running(tmp_path)
    os.utime(tmp_path / workers.LOCK_FILE, (old, old))
    assert not workers.render_running(tmp_path)


def test_failed_worker_and_attached_progress(tmp_path, fake, monkeypatch):
    monkeypatch.setenv("FAB_FAKE_FAIL_AT", "2")
    units = workers.select_units(**HOVER, directions=[0, 1])
    job = workers.start_render(tmp_path, units, 1, "src", command=fake)
    progress = job.wait(timeout=30, interval=0.05)
    assert progress["state"] == workers.FAILED
    assert progress["frames_done"] == 2
    assert "fake failure" in progress["workers"][0]["error"]
    # The state says failed before the child has printed its traceback and exited.
    assert job.processes[0].wait(timeout=30) != 0
    assert "fake failure" in workers.worker_log_path(tmp_path, 0).read_text()
    attached = workers.attach(tmp_path)
    assert attached.poll()["state"] == workers.FAILED


def test_nothing_left_starts_no_worker(tmp_path, fake):
    units = workers.select_units(**HOVER, directions=[2])
    assert workers.start_render(tmp_path, units, 2, "src", command=fake).wait(
        timeout=30, interval=0.05)["state"] == workers.DONE
    job = workers.start_render(tmp_path, units, 2, "src", command=fake)
    assert job.processes == []
    assert job.progress["state"] == workers.DONE
    assert not (tmp_path / workers.LOCK_FILE).exists()
    # A new source re-renders the subset.
    job = workers.start_render(tmp_path, units, 2, "src2", command=fake)
    assert job.job["frames_done_at_start"] == 0
    assert job.wait(timeout=30, interval=0.05)["frames_done"] == 5


def test_eta_from_rendered_frames(tmp_path):
    units = workers.select_units(**HOVER, directions=[0, 1])
    job_data = {"job": "j", "started": time.time() - 10, "frames_total": 10,
                "frames_done_at_start": 4, "shares": [[u.as_list() for u in units]]}
    workers._write_json(workers.worker_state_path(tmp_path, 0),
                        {"state": workers.RUNNING, "beat": time.time(), "rendered": 2})
    progress = workers.RenderJob(tmp_path, job_data, []).poll()
    assert progress["state"] == workers.RUNNING
    assert progress["frames_done"] == 6
    assert progress["eta_seconds"] == pytest.approx(20, abs=0.5)  # 5 s per frame, 4 left


# --- render copy ---------------------------------------------------------------------------

render_copy = importlib.import_module(f"{PACKAGE}.render.render_copy")


def _frame_bytes(frame_dir):
    return {p.read_bytes() for p in frame_dir.glob("mech/**/*.png")}


def test_copy_key():
    assert render_copy.copy_key(["a", "b"], "Scene") == render_copy.copy_key(["b", "a", "a"],
                                                                             "Scene")
    assert render_copy.copy_key(["a", "b"], "Scene") != render_copy.copy_key(["a", "c"],
                                                                             "Scene")
    assert render_copy.copy_key("a", "Scene") != render_copy.copy_key("a", "Other")
    # A per-unit source: every unit of every tier counts, not only the rendered ones.
    heavy = workers.copy_tokens(lambda u: "x" if u.tier != "heavy" else "y", "S")
    assert heavy != workers.copy_tokens(lambda u: "x", "S")


def test_render_from_copy_then_reuse_it(tmp_path, fake, monkeypatch):
    units = workers.select_units(**HOVER, directions=[0, 1])
    gate = tmp_path / "copy-gate"
    monkeypatch.setenv("FAB_FAKE_COPY_GATE", str(gate))
    job = workers.start_render(tmp_path, units, 2, "src", command=fake, copy=True)
    assert job.copy_process is not None and len(job.processes) == 2
    assert job.job["render_copy"]["reused"] is False
    # The copy maker waits for the gate: the render is running, no frame is made yet.
    assert workers.render_running(tmp_path)
    assert job.poll()["state"] == workers.RUNNING
    assert _frame_bytes(tmp_path) == set()
    gate.write_text("open")
    progress = _finish(job)
    assert progress["state"] == workers.DONE, progress
    assert progress["render_copy"]["state"] == workers.DONE
    assert progress["render_copy"]["removed"] == 3
    # Every frame came from the copy, none from the setup file.
    assert _frame_bytes(tmp_path) == {b"copy of setup"}
    copy = render_copy.copy_path(tmp_path)
    state = json.loads(render_copy.state_path(tmp_path).read_text())
    assert state["state"] == workers.DONE and state["key"] == job.job["render_copy"]["key"]
    made = copy.stat().st_mtime_ns

    # Same source, frames missing again: the copy is reused, no copy maker starts.
    for unit in units:
        for path in unit.frame_files(tmp_path, 0):
            path.unlink()
    monkeypatch.setenv("FAB_FAKE_SETUP", "changed")
    job = workers.start_render(tmp_path, units, 2, "src", command=fake, copy=True)
    assert job.copy_process is None and job.job["render_copy"]["reused"] is True
    progress = _finish(job)
    assert progress["state"] == workers.DONE, progress
    assert progress["render_copy"]["reused"] is True
    assert copy.stat().st_mtime_ns == made
    assert _frame_bytes(tmp_path) == {b"copy of setup"}

    # A new source: frames discarded and the copy made again.
    job = workers.start_render(tmp_path, units, 2, "src2", command=fake, copy=True)
    assert job.copy_process is not None
    assert _finish(job)["state"] == workers.DONE
    assert _frame_bytes(tmp_path) == {b"copy of changed"}

    # Nothing left to render: no copy maker, no workers.
    job = workers.start_render(tmp_path, units, 2, "src3x", command=fake, copy=False)
    assert _finish(job)["state"] == workers.DONE
    job = workers.start_render(tmp_path, units, 2, "src3x", command=fake, copy=True)
    assert job.processes == [] and job.copy_process is None
    assert job.progress["state"] == workers.DONE


def test_failed_copy_fails_the_render(tmp_path, fake, monkeypatch):
    monkeypatch.setenv("FAB_FAKE_COPY_FAIL", "1")
    units = workers.select_units(**HOVER, directions=[0])
    job = workers.start_render(tmp_path, units, 2, "src", command=fake, copy=True)
    progress = job.wait(timeout=60, interval=0.05)
    assert progress["state"] == workers.FAILED, progress
    assert progress["frames_done"] == 0
    assert "fake copy failure" in progress["render_copy"]["error"]
    assert all("RenderCopyError" in w["error"] for w in progress["workers"]), progress
    assert "fake copy failure" in render_copy.log_path(tmp_path).read_text()
    assert not render_copy.copy_path(tmp_path).exists()
    assert not workers.render_running(tmp_path)


def test_killed_copy_maker_fails_waiting_workers(tmp_path, fake, monkeypatch):
    monkeypatch.setenv("FAB_FAKE_COPY_DELAY", "30")
    units = workers.select_units(**HOVER, directions=[0])
    job = workers.start_render(tmp_path, units, 1, "src", command=fake, copy=True)
    job.copy_process.kill()
    job.copy_process.wait()
    progress = job.wait(timeout=30, interval=0.05)
    assert progress["state"] == workers.FAILED, progress
    assert "exited without making it" in progress["render_copy"]["error"]
    assert "RenderCopyError" in progress["workers"][0]["error"]


def test_stop_while_the_copy_is_made(tmp_path, fake, monkeypatch):
    monkeypatch.setenv("FAB_FAKE_COPY_DELAY", "30")
    units = workers.select_units(**HOVER, directions=[0])
    job = workers.start_render(tmp_path, units, 2, "src", command=fake, copy=True)
    job.stop()
    progress = job.wait(timeout=30, interval=0.05)
    assert progress["state"] == workers.STOPPED, progress
    assert job.copy_process.poll() is not None
    assert all(w["state"] == workers.STOPPED for w in progress["workers"]), progress
    # The next render makes the copy afresh.
    monkeypatch.setenv("FAB_FAKE_COPY_DELAY", "0")
    job = workers.start_render(tmp_path, units, 2, "src", command=fake, copy=True)
    assert job.copy_process is not None
    assert job.wait(timeout=60, interval=0.05)["state"] == workers.DONE


def test_copy_maker_in_another_session_keeps_the_lock(tmp_path, fake, monkeypatch):
    monkeypatch.setenv("FAB_FAKE_COPY_DELAY", "1")
    units = workers.select_units(**HOVER, directions=[0])
    job = workers.start_render(tmp_path, units, 1, "src", command=fake, copy=True)
    workers._ACTIVE.clear()
    assert workers.render_running(tmp_path)
    with pytest.raises(workers.RenderBusy):
        workers.start_render(tmp_path, units, 1, "src", command=fake, copy=True)
    assert job.wait(timeout=60, interval=0.05)["state"] == workers.DONE


def test_default_commands_open_the_setup_file_only_in_the_copy_maker(tmp_path):
    workers._ACTIVE.clear()
    units = workers.select_units(**HOVER, directions=[0, 1])
    # A binary that exits at once: only the command lines are looked at.
    job = workers.start_render(tmp_path, units, 2, "src", blend="setup.blend",
                               package="pkg", binary=sys.executable, copy=True)
    try:
        assert job.copy_process.args[:3] == [sys.executable, "-b", "setup.blend"]
        assert job.copy_process.args[-2:] == [str(tmp_path / workers.JOB_FILE),
                                              workers.COPY_INDEX]
        for index, process in enumerate(job.processes):
            assert "setup.blend" not in process.args
            assert process.args[-1] == str(index)
    finally:
        job.stop(kill=True)
        for process in job.all_processes():
            process.wait()
        job.wait(timeout=30, interval=0.05)
        workers._ACTIVE.clear()


def test_copy_needs_the_setup_file(tmp_path):
    with pytest.raises(ValueError, match="blend"):
        workers.start_render(tmp_path, workers.select_units(**HOVER), 1, "src", copy=True)
    assert not (tmp_path / workers.LOCK_FILE).exists()


def test_wait_for_copy(tmp_path):
    job = {"frame_dir": str(tmp_path), "render_copy": {"path": str(tmp_path / "c.blend"),
                                                       "key": "k"}}
    beats = []
    with pytest.raises(workers.RenderCopyError, match="no render copy"):
        workers.wait_for_copy(job, lambda: beats.append(1), sleep=lambda s: None)
    state = render_copy.state_path(tmp_path)
    workers._write_json(state, {"state": workers.RUNNING, "key": "k", "beat": time.time()})
    calls = []

    def sleep(seconds):
        calls.append(seconds)
        workers._write_json(state, {"state": workers.DONE, "key": "k", "beat": time.time()})

    assert workers.wait_for_copy(job, lambda: beats.append(1), sleep) == tmp_path / "c.blend"
    assert beats == [1] and calls == [workers.COPY_POLL]
    old = time.time() - workers.STALE_AFTER - 1
    workers._write_json(state, {"state": workers.RUNNING, "key": "k", "beat": old})
    with pytest.raises(workers.RenderCopyError, match="stopped answering"):
        workers.wait_for_copy(job, lambda: None, sleep=lambda s: None)
    workers._write_json(state, {"state": workers.DONE, "key": "other", "beat": time.time()})
    with pytest.raises(workers.RenderCopyError):
        workers.wait_for_copy(job, lambda: None, sleep=lambda s: None)
    (tmp_path / workers.STOP_FILE).write_text("stop")
    assert workers.wait_for_copy(job, lambda: None) is None


def _copy_job(tmp_path):
    job_path = tmp_path / workers.JOB_FILE
    workers._write_json(job_path, {"job": "j", "frame_dir": str(tmp_path), "scene": "S",
                                   "render_copy": {"path": str(tmp_path / "c.blend"),
                                                   "key": "k"}})
    return job_path


def _beats(tmp_path):
    return (workers._read_json(render_copy.state_path(tmp_path), {}) or {}).get("beat")


def test_copy_maker_heartbeats_while_making(tmp_path, monkeypatch):
    """A copy that takes longer than STALE_AFTER keeps its heartbeat: from a background
    thread while ``make`` is busy, and from ``make``'s own ``beat()`` between its steps."""
    monkeypatch.setattr(workers, "COPY_BEAT", 0.01)
    job_path = _copy_job(tmp_path)
    seen = []

    def make(scene_name, path, beat):
        assert scene_name == "S"
        first = _beats(tmp_path)
        _until(lambda: (_beats(tmp_path) or 0) > first, "a beat from the thread", 30)
        seen.append(_beats(tmp_path))
        before = _beats(tmp_path)
        beat()
        assert _beats(tmp_path) >= before
        path.write_bytes(b"copy")
        return {"removed": 1, "size": 4}

    state = workers.make_copy(job_path, make)
    assert seen and state["state"] == workers.DONE
    assert not any(t.name == "fab-copy-heartbeat" for t in threading.enumerate())
    # Once done, no late beat overwrites the final state.
    on_disk = workers._read_json(render_copy.state_path(tmp_path))
    assert on_disk["state"] == workers.DONE and on_disk["removed"] == 1


def test_copy_maker_heartbeat_stops_on_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(workers, "COPY_BEAT", 0.01)
    job_path = _copy_job(tmp_path)

    def make(scene_name, path, beat):
        raise RuntimeError("broken")

    with pytest.raises(RuntimeError, match="broken"):
        workers.make_copy(job_path, make)
    assert not any(t.name == "fab-copy-heartbeat" for t in threading.enumerate())
    on_disk = workers._read_json(render_copy.state_path(tmp_path))
    assert on_disk["state"] == workers.FAILED and "broken" in on_disk["error"]


def test_copy_maker_step_beat_error_does_not_fail_the_copy(tmp_path, monkeypatch):
    """A heartbeat write that fails (file kept open past the retries) is skipped, from the
    thread and from ``make``'s ``beat()`` alike: the copy itself goes on."""
    job_path = _copy_job(tmp_path)

    def make(scene_name, path, beat):
        real = workers._write_json

        def refuse(target, data):
            raise PermissionError("held open")

        monkeypatch.setattr(workers, "_write_json", refuse)
        beat()
        monkeypatch.setattr(workers, "_write_json", real)
        path.write_bytes(b"copy")
        return {"removed": 0, "size": 4}

    assert workers.make_copy(job_path, make)["state"] == workers.DONE


def test_shown_names():
    hidden = {"Body": False, "LOD": True, "Hat": False, "Armor": True}
    empty = {"version": 1, "tiers": {}}
    assert render_copy.shown_names(empty, hidden) == {"Body", "Hat"}
    store = {"version": 1, "tiers": {
        "none": {"visible": ["Body"], "shape_keys": {}},
        "mech": {"visible": ["Body", "Armor", "Gone"], "shape_keys": {}}}}
    assert render_copy.shown_names(store, hidden) == {"Body", "Armor"}
