# SPDX-License-Identifier: GPL-3.0-or-later
"""The background fit check of a render (render/fit_job.py) and the panel's polling
(ui/render.py), with tests/workers_fake_child.py standing in for the child Blenders."""

import importlib
import json
import sys
import time

import pytest
from conftest import PACKAGE, ROOT

fit_job = importlib.import_module(f"{PACKAGE}.render.fit_job")
workers = importlib.import_module(f"{PACKAGE}.render.workers")
render_ui = importlib.import_module(f"{PACKAGE}.ui.render")

FAKE_CHILD = str(ROOT / "tests" / "workers_fake_child.py")
HOVER = {"tiers": ["mech"], "animations": ["idle_with_gun_in_air"], "directions": [0, 1]}


@pytest.fixture
def fake(monkeypatch):
    workers._ACTIVE.clear()
    for name in ("FAB_FAKE_DELAY", "FAB_FAKE_COPY_DELAY"):
        monkeypatch.setenv(name, "0")
    for name in ("FAB_FAKE_FIT_GATE", "FAB_FAKE_FIT_FAIL", "FAB_FAKE_COPY_FAIL"):
        monkeypatch.delenv(name, raising=False)
    started = []

    def command(index, path):
        return [sys.executable, FAKE_CHILD, path, str(index)]

    def start(frame_dir, job, source, tiers=None, previous=None):
        found = fit_job.start(frame_dir, job, source, tiers, command=command,
                              previous=previous)
        started.append(found)
        return found

    yield command, start
    for job in list(workers._ACTIVE.values()):
        for process in job.all_processes():
            if process.poll() is None:
                process.kill()
                process.wait()
    for found in started:
        if found.process is not None and found.process.poll() is None:
            found.process.kill()
            found.process.wait()
    workers._ACTIVE.clear()
    render_ui.forget_fit()


def _render(tmp_path, command, source="src", copy=True):
    units = workers.select_units(**HOVER)
    return workers.start_render(tmp_path, units, 1, source, command=command, copy=copy)


def test_fit_key():
    assert fit_job.fit_key("a") == fit_job.fit_key("a")
    assert fit_job.fit_key("a", ["mech", "none"]) == fit_job.fit_key("a", ["none", "mech"])
    assert len({fit_job.fit_key("a"), fit_job.fit_key("b"), fit_job.fit_key("a", ["mech"])}) == 3


def test_start_returns_before_the_result_exists(tmp_path, fake, monkeypatch):
    """The panel's Render calls ``start`` and returns: the check runs in its own process and
    its lines reach the panel only through the timer (``poll_fit``)."""
    command, start = fake
    gate = tmp_path / "gate"
    monkeypatch.setenv("FAB_FAKE_FIT_GATE", str(gate))
    job = _render(tmp_path / "frames", command)
    began = time.monotonic()
    render_ui.follow_fit(start(tmp_path / "frames", job.job, "src", ["mech"]))
    assert time.monotonic() - began < 1.0
    found = render_ui.fit_job
    assert found.process is not None
    data = fit_job.read(tmp_path / "frames")
    assert data["state"] == fit_job.RUNNING and "lines" not in data
    assert render_ui.fit_lines is None and render_ui.fit_checking()
    # The render runs and ends; the check is still held at the gate.
    assert job.wait(timeout=60, interval=0.05)["state"] == workers.DONE
    time.sleep(0.3)
    assert render_ui.poll_fit() is True and render_ui.fit_lines is None
    gate.touch()
    deadline = time.monotonic() + 30
    while render_ui.poll_fit():
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert render_ui.fit_lines == ["mech from copy of setup"], render_ui.fit_lines
    assert render_ui.fit_job is None and render_ui.fit_error is None
    assert fit_job.read(tmp_path / "frames")["state"] == fit_job.DONE


def test_same_key_reuses_the_result(tmp_path, fake):
    command, start = fake
    frames = tmp_path / "frames"
    job = _render(frames, command)
    first = start(frames, job.job, "src", ["mech"])
    assert first.wait(timeout=30, interval=0.05) == fit_job.DONE
    assert job.wait(timeout=60, interval=0.05)["state"] == workers.DONE
    again = start(frames, job.job, "src", ["mech"])
    assert again.process is None and again.state == fit_job.DONE
    assert again.lines == first.lines
    render_ui.follow_fit(again)
    assert render_ui.fit_lines == first.lines and not render_ui.fit_checking()
    # Other tiers or another source token: a new check.
    other = start(frames, job.job, "src", None)
    assert other.process is not None
    assert other.wait(timeout=30, interval=0.05) == fit_job.DONE
    assert other.lines == ["all from copy of setup"]
    job = _render(frames, command, "src2")  # a visible change: a new render copy key
    changed = start(frames, job.job, "src2", ["mech"])
    assert changed.process is not None and changed.key != first.key
    assert changed.wait(timeout=30, interval=0.05) == fit_job.DONE
    assert job.wait(timeout=60, interval=0.05)["state"] == workers.DONE
    # Without a render copy the key comes from the source token itself.
    plain = {"job": "j"}
    assert start(frames, plain, "a", ["mech"]).key != \
        start(frames, plain, "b", ["mech"]).key


def test_without_a_render_copy_it_checks_the_setup_file(tmp_path, fake):
    command, start = fake
    job = _render(tmp_path, command, copy=False)
    found = start(tmp_path, job.job, "src", ["mech"])
    assert found.wait(timeout=30, interval=0.05) == fit_job.DONE
    assert found.lines == ["mech from setup"]


def test_failure_is_a_warning(tmp_path, fake, monkeypatch):
    command, start = fake
    monkeypatch.setenv("FAB_FAKE_FIT_FAIL", "1")
    job = _render(tmp_path, command)
    render_ui.follow_fit(start(tmp_path, job.job, "src", ["mech"]))
    deadline = time.monotonic() + 30
    while render_ui.poll_fit():
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert render_ui.fit_lines is None
    assert "fake fit failure" in render_ui.fit_error
    # The render itself is not affected.
    assert job.wait(timeout=60, interval=0.05)["state"] == workers.DONE


def test_failed_copy_fails_the_check(tmp_path, fake, monkeypatch):
    command, start = fake
    monkeypatch.setenv("FAB_FAKE_COPY_FAIL", "1")
    job = _render(tmp_path, command)
    found = start(tmp_path, job.job, "src", ["mech"])
    assert found.wait(timeout=30, interval=0.05) == fit_job.FAILED
    assert "render copy" in found.error
    job.wait(timeout=60, interval=0.05)


def test_killed_checker_is_failed(tmp_path, fake, monkeypatch):
    command, start = fake
    monkeypatch.setenv("FAB_FAKE_FIT_GATE", str(tmp_path / "never"))
    job = _render(tmp_path / "frames", command)
    found = start(tmp_path / "frames", job.job, "src", ["mech"])
    assert found.poll() == fit_job.RUNNING
    found.process.kill()
    found.process.wait()
    assert found.wait(timeout=10, interval=0.05) == fit_job.FAILED
    assert "exited" in found.error
    job.wait(timeout=60, interval=0.05)


def test_stop_before_the_copy(tmp_path, fake, monkeypatch):
    command, start = fake
    monkeypatch.setenv("FAB_FAKE_COPY_DELAY", "2")
    job = _render(tmp_path, command)
    found = start(tmp_path, job.job, "src", ["mech"])
    workers.request_stop(tmp_path)
    assert found.wait(timeout=30, interval=0.05) == fit_job.STOPPED
    job.stop(kill=True)
    for process in job.all_processes():
        process.wait()
    job.wait(timeout=30, interval=0.05)


def test_stop_during_the_check_ends_the_checker(tmp_path, fake, monkeypatch):
    """A stopped (or killed) render takes its checker with it, also once the check runs."""
    command, start = fake
    monkeypatch.setenv("FAB_FAKE_FIT_GATE", str(tmp_path / "never"))
    frames = tmp_path / "frames"
    job = _render(frames, command)
    found = start(frames, job.job, "src", ["mech"])
    assert job.wait(timeout=60, interval=0.05)["state"] == workers.DONE  # copy opened
    assert found.poll() == fit_job.RUNNING
    job.stop(kill=True)
    assert found.wait(timeout=30, interval=0.05) == fit_job.STOPPED
    assert found.process.wait(timeout=10) == 0


def test_previous_check_is_followed_or_ended(tmp_path, fake, monkeypatch):
    """Render again while the last check runs: the same key follows it (no second child),
    another key ends it first."""
    command, start = fake
    monkeypatch.setenv("FAB_FAKE_FIT_GATE", str(tmp_path / "never"))
    frames = tmp_path / "frames"
    job = _render(frames, command)
    first = start(frames, job.job, "src", ["mech"])
    assert job.wait(timeout=60, interval=0.05)["state"] == workers.DONE
    assert start(frames, job.job, "src", ["mech"], previous=first) is first
    other = start(frames, job.job, "src", None, previous=first)
    assert other is not first and other.process is not None
    assert first.process.poll() is not None and first.state == fit_job.FAILED
    assert other.poll() == fit_job.RUNNING
    render_ui.follow_fit(other)
    render_ui.forget_fit()  # a file load: nobody reads the result, the child ends
    assert other.process.wait(timeout=10) is not None


def test_a_newer_check_takes_the_file_over(tmp_path):
    path = fit_job.fit_path(tmp_path)
    workers._write_json(path, {"state": fit_job.RUNNING, "key": "old", "frame_dir":
                               str(tmp_path), "scene": None, "tiers": None,
                               "render_copy": None})

    def check(scene_name, tiers, stopped):
        workers._write_json(path, {"state": fit_job.RUNNING, "key": "new"})
        return ["late"]

    fit_job.run_checker(path, check)
    assert json.loads(path.read_text())["key"] == "new"
    old = fit_job.FitJob(tmp_path, "old")
    assert old.poll() == fit_job.FAILED


def test_default_command_opens_the_setup_file_only_without_a_copy(tmp_path):
    with_copy = {"job": "j", "render_copy": {"path": "c.blend", "key": "k"}}
    found = fit_job.start(tmp_path, with_copy, "src", blend="setup.blend", package="pkg",
                          binary=sys.executable)
    found.process.wait()
    assert "setup.blend" not in found.process.args
    assert found.process.args[-2:] == [str(fit_job.fit_path(tmp_path)), fit_job.FIT_INDEX]
    found = fit_job.start(tmp_path / "b", {"job": "j"}, "src", blend="setup.blend",
                          package="pkg", binary=sys.executable)
    found.process.wait()
    assert found.process.args[:3] == [sys.executable, "-b", "setup.blend"]
    with pytest.raises(ValueError):
        fit_job.start(tmp_path / "c", {"job": "j"}, "src")
