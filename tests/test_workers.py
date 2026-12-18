# SPDX-License-Identifier: GPL-3.0-or-later
"""Render workers without Blender: launch command, units, split, stamps, lock, resume and
progress, with tests/workers_fake_child.py standing in for the child Blender."""

import importlib
import json
import os
import subprocess
import sys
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


def test_source_token_follows_file(tmp_path):
    blend = tmp_path / "copy.blend"
    blend.write_bytes(b"one")
    token = workers.source_token(blend)
    assert workers.source_token(blend) == token
    blend.write_bytes(b"other content")
    assert workers.source_token(blend) != token


def test_source_token_follows_external_files(tmp_path):
    """A texture re-exported in place (the .blend unchanged) still gives a new token."""
    blend = tmp_path / "copy.blend"
    blend.write_bytes(b"blend")
    texture = tmp_path / "Body.png"
    texture.write_bytes(b"one")
    gone = tmp_path / "gone.png"
    token = workers.source_token(blend, [texture, gone])
    assert workers.source_token(blend, [gone, texture]) == token
    assert token.startswith(workers.source_token(blend))
    texture.write_bytes(b"other content")
    assert workers.source_token(blend, [texture, gone]) != token
    after = workers.source_token(blend, [texture, gone])
    gone.write_bytes(b"now here")
    assert workers.source_token(blend, [texture, gone]) != after


# --- render with fake children -------------------------------------------------------------


@pytest.fixture
def fake(monkeypatch):
    workers._ACTIVE.clear()
    monkeypatch.setenv("FAB_FAKE_DELAY", "0")
    monkeypatch.delenv("FAB_FAKE_FAIL_AT", raising=False)

    def command(index, job_path):
        return [sys.executable, FAKE_CHILD, job_path, str(index)]

    yield command
    for job in list(workers._ACTIVE.values()):
        for process in job.processes:
            if process.poll() is None:
                process.kill()
                process.wait()
    workers._ACTIVE.clear()


def _mtimes(frame_dir):
    return {p: p.stat().st_mtime_ns for p in frame_dir.glob("mech/**/*.png")}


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


def test_killed_render_resumes_without_rerendering(tmp_path, fake, monkeypatch):
    monkeypatch.setenv("FAB_FAKE_DELAY", "0.1")
    units = workers.select_units(**HOVER)
    job = workers.start_render(tmp_path, units, 2, "src", command=fake)
    deadline = time.monotonic() + 30
    while job.poll()["frames_done"] < 8 and time.monotonic() < deadline:
        time.sleep(0.05)
    for process in job.processes:
        process.kill()
        process.wait()
    progress = job.poll()
    assert progress["state"] == workers.FAILED
    assert 8 <= progress["frames_done"] < 40
    assert not (tmp_path / workers.LOCK_FILE).exists()
    before = _mtimes(tmp_path)
    finished = sum(1 for u in units for f in range(5) if u.frame_done(tmp_path, f))
    assert finished >= 8

    monkeypatch.setenv("FAB_FAKE_DELAY", "0")
    job = workers.start_render(tmp_path, units, 2, "src", command=fake)
    assert job.job["frames_done_at_start"] == finished
    progress = job.wait(timeout=60, interval=0.05)
    assert progress["state"] == workers.DONE, progress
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
