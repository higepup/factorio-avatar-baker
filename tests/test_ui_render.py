# SPDX-License-Identifier: GPL-3.0-or-later
"""The panel's render session without Blender (ui/render.py): names, time left, and a
session following fake workers (tests/workers_fake_child.py) to the export."""

import importlib
import sys
import threading

import pytest
from conftest import PACKAGE, ROOT

render_ui = importlib.import_module(f"{PACKAGE}.ui.render")
workers = importlib.import_module(f"{PACKAGE}.render.workers")
mod = importlib.import_module(f"{PACKAGE}.output.mod")

FAKE_CHILD = str(ROOT / "tests" / "workers_fake_child.py")
HOVER = dict(tiers=["mech"], animations=["idle_with_gun_in_air"])


# --- names ---------------------------------------------------------------------------------


@pytest.mark.parametrize("text, expected", [
    ("Nova", "nova"),
    ("  Nova Star! ", "nova-star"),
    ("Zoë_2", "zoe-2"),
    ("ノヴァ", ""),
])
def test_slug(text, expected):
    assert render_ui.slug(text) == expected


def test_derived_names():
    assert render_ui.derived_names("Nova") == {
        "mod_name": "nova-character", "skin_id": "nova", "title": "Nova character skin"}
    long = render_ui.derived_names("x" * 80)
    assert len(long["mod_name"]) <= 49
    mod.ModSpec(name=long["mod_name"], skin_id=long["skin_id"], title="t", character_name="c")


def test_mod_spec_blank_fields_take_derived_names():
    spec = render_ui.mod_spec("Nova", "", " ", "")
    assert (spec.name, spec.skin_id, spec.title, spec.character_name) == (
        "nova-character", "nova", "Nova character skin", "Nova")
    spec = render_ui.mod_spec("Nova", "my_mod", "n1", "My title")
    assert (spec.name, spec.skin_id, spec.title) == ("my_mod", "n1", "My title")
    assert spec.version == "1.0.0"


@pytest.mark.parametrize("args", [("",), ("ノヴァ",), ("Nova", "x"), ("Engineer",)])
def test_mod_spec_errors(args):
    with pytest.raises(mod.ModError):
        render_ui.mod_spec(*args)


def test_mod_spec_non_latin_with_own_names():
    spec = render_ui.mod_spec("ノヴァ", "nova-character", "nova")
    assert spec.title == "ノヴァ character skin"


def test_frames_dir(tmp_path):
    assert render_ui.frames_dir(tmp_path / "avatar_factorio.blend") == \
        tmp_path / "avatar_factorio_frames"
    assert render_ui.frames_dir(tmp_path / "avatar_factorio.blend", 1) == \
        tmp_path / "avatar_factorio_frames"
    assert render_ui.frames_dir(tmp_path / "avatar_factorio.blend", 2) == \
        tmp_path / "avatar_factorio_frames_2x"


def test_mod_spec_resolution():
    assert render_ui.mod_spec("Nova").resolution == 1
    assert render_ui.mod_spec("Nova", resolution=2).resolution == 2
    with pytest.raises(mod.ModError):
        render_ui.mod_spec("Nova", resolution=4)


def test_resolution_warning(tmp_path):
    folder = tmp_path / "nova-character"
    assert render_ui.written_resolution(folder) is None
    assert render_ui.resolution_warning(folder, 2) == ()  # nothing written: no bump
    mod.write_mod(render_ui.mod_spec("Nova"), folder)
    assert render_ui.written_resolution(folder) == 1
    assert render_ui.resolution_warning(folder, 1) == ()
    lines = render_ui.resolution_warning(folder, 2)
    assert lines and "1×" in lines[0] and "version" in " ".join(lines)
    mod.write_mod(render_ui.mod_spec("Nova", resolution=2), folder)
    assert render_ui.written_resolution(folder) == 2
    assert render_ui.resolution_warning(folder, 2) == ()
    assert render_ui.resolution_warning(folder, 1)
    (folder / mod.ANIMATIONS_LUA).write_text("-- edited by hand\n", encoding="utf-8")
    assert render_ui.written_resolution(folder) is None


@pytest.mark.parametrize("seconds, text", [
    (None, "estimating time left"), (0.0, "0 s left"), (42.4, "42 s left"),
    (60, "1 min left"), (61, "2 min left"), (3540, "59 min left"),
    (3599, "1 h 00 min left"), (3600, "1 h 00 min left"),
    (5000, "1 h 24 min left"),
])
def test_format_eta(seconds, text):
    assert render_ui.format_eta(seconds) == text


def test_progress_text():
    progress = {"frames_done": 312, "frames_total": 1528, "eta_seconds": 230}
    assert render_ui.progress_text(progress) == "312 / 1528 frames · 4 min left"


# --- session -------------------------------------------------------------------------------


@pytest.fixture
def fake(monkeypatch):
    workers._ACTIVE.clear()
    monkeypatch.setenv("FAB_FAKE_DELAY", "0")
    monkeypatch.delenv("FAB_FAKE_FAIL_AT", raising=False)

    def command(index, job_path):
        return [sys.executable, FAKE_CHILD, job_path, str(index)]

    yield command
    for job in list(workers._ACTIVE.values()):
        for process in job.all_processes():
            if process.poll() is None:
                process.kill()
                process.wait()
    workers._ACTIVE.clear()


SPEC = render_ui.mod_spec("Nova")


class FakeExport:
    def __init__(self, error=None):
        self.calls = []
        self.error = error
        self.release = threading.Event()

    def __call__(self, frame_dir, mod_dir, spec, progress):
        self.release.wait(10)
        self.calls.append((frame_dir, mod_dir, spec))
        progress(mod_dir / "a.png")
        if self.error:
            raise self.error
        return type("Result", (), {"mod_dir": mod_dir, "spec": spec, "bumped": False,
                                   "previous_version": None})()


def test_session_renders_then_exports(tmp_path, fake):
    units = workers.select_units(**HOVER)
    job = workers.start_render(tmp_path / "frames", units, 2, "src", command=fake)
    exporter = FakeExport()
    session = render_ui.RenderSession(tmp_path / "frames", tmp_path / "mod", SPEC, "Mech",
                                      job, export=exporter)
    assert session.busy and session.status() == "Mech: starting"
    while session.phase == render_ui.RENDERING:
        assert session.tick()
        if session.phase == render_ui.RENDERING:
            assert session.status().startswith("Mech: ")
        assert 0.0 <= session.fraction <= 1.0
    assert session.phase == render_ui.PACKING and session.progress["frames_done"] == 40
    assert session.status().startswith("Packing sheets")
    exporter.release.set()
    assert session.wait(timeout=10) == render_ui.DONE
    assert not session.busy and session.fraction == 1.0
    assert exporter.calls == [((tmp_path / "frames").resolve(), tmp_path / "mod", SPEC)]
    assert session.sheets_done == 1
    assert "version 1.0.0" in session.status()


def test_session_export_error_is_reported(tmp_path):
    exporter = FakeExport(error=ValueError("tier 'none' is partly rendered"))
    exporter.release.set()
    session = render_ui.RenderSession(tmp_path, tmp_path / "mod", SPEC, "Write Mod",
                                      export=exporter)
    assert session.phase == render_ui.PACKING
    assert session.wait(timeout=10) == render_ui.FAILED
    assert "partly rendered" in session.status()


def test_session_reports_failed_worker(tmp_path, fake, monkeypatch):
    monkeypatch.setenv("FAB_FAKE_FAIL_AT", "1")
    units = workers.select_units(**HOVER)
    job = workers.start_render(tmp_path, units, 1, "src", command=fake)
    exporter = FakeExport()
    session = render_ui.RenderSession(tmp_path, tmp_path / "mod", SPEC, "Mech", job,
                                      export=exporter)
    assert session.wait(timeout=30) == render_ui.FAILED
    assert "fake failure" in session.status() and "worker-0.log" in session.status()
    assert exporter.calls == []


def test_session_stop(tmp_path, fake, monkeypatch):
    monkeypatch.setenv("FAB_FAKE_DELAY", "0.2")
    units = workers.select_units(**HOVER)
    job = workers.start_render(tmp_path, units, 1, "src", command=fake)
    session = render_ui.RenderSession(tmp_path, tmp_path / "mod", SPEC, "Mech", job,
                                      export=FakeExport())
    session.stop()
    assert session.wait(timeout=30) == render_ui.STOPPED
    assert "Render resumes it" in session.status()


def test_session_reports_failed_render_copy(tmp_path, fake, monkeypatch):
    monkeypatch.setenv("FAB_FAKE_COPY_FAIL", "1")
    units = workers.select_units(**HOVER, directions=[0])
    job = workers.start_render(tmp_path, units, 1, "src", command=fake, copy=True)
    session = render_ui.RenderSession(tmp_path, tmp_path / "mod", SPEC, "Mech", job,
                                      export=FakeExport())
    assert session.wait(timeout=30) == render_ui.FAILED
    assert "making the render copy failed" in session.status()
    assert "render-copy.log" in session.status()
