# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless end-to-end check of the panel's Render (ui/operators.py, ui/render.py): real
child Blenders render, the sheets are packed and the mod folder is written.

A full tier is ~1500 frames, too slow for a test. So the test rig of passes_check.py is
saved as a working copy, and every mech frame except the hover animation (5 frames × 8
directions) is written beforehand as an earlier render of this very file would have left
it: transparent frames at crop-box size, stamped with the file's key. Render on the mech
tier then resumes: two child Blenders (workers_child.py) render only the hover frames.

Checks: Render returns before the crop-box fit result exists (the fit checker waits behind a
gate the test opens afterwards), the timer then shows the same lines as ``fit.check`` in
this session, and the next Render reuses them; the file isn't saved again (unchanged) and
the workers render from the render copy without touching it (its bytes are the same after),
the copy is reused while nothing visible changes, the render follows the timer to the mod
folder, every sheet passes ``check_sheets``, a second Render is refused while busy, Stop
stops, and rendering the tier again (some frames deleted) leaves info.json's version and
every Lua file byte-identical. Write Mod after a title change keeps them too; Export Zip
zips that folder as ``<name>_<version>/`` (twice: same bytes). A file with unsaved changes
that change nothing visible is saved and keeps its frames; a visible change (a material)
makes them start over (stopped at once).

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/render_panel_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
Files go to $FAB_TEST_DIR, or a new temp folder.
"""

import importlib.util
import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PACKAGE = "factorio_avatar_baker"
HOVER = "idle_with_gun_in_air"


def load(name, path, package=False):
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=[str(path.parent)] if package else None
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def follow(render_ui, operators, timeout=600):
    """Run the panel's timer callback until the session ends (no event loop headless)."""
    deadline = time.monotonic() + timeout
    while operators._tick() is not None:
        assert time.monotonic() < deadline, render_ui.current.status()
        time.sleep(0.1)
    return render_ui.current


def main():
    package = load(PACKAGE, ROOT / "__init__.py", package=True)
    poses_check = load("fab_poses_check", HERE / "poses_check.py")
    passes_check = load("fab_passes_check", HERE / "passes_check.py")
    workers_check = load("fab_workers_check", HERE / "workers_check.py")
    import numpy as np
    from factorio_avatar_baker.contract.animations import animation, tier
    from factorio_avatar_baker.output import mod, sheets
    from factorio_avatar_baker.output.png import encode_png
    from factorio_avatar_baker.render import fingerprint, fit, fit_job, render_copy, workers
    from factorio_avatar_baker.render import scene as render_scene
    from factorio_avatar_baker.ui import operators
    from factorio_avatar_baker.ui import render as render_ui
    from factorio_avatar_baker.ui.props import SCENE_OUTPUT

    package.register()
    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_render_"))
    folder.mkdir(parents=True, exist_ok=True)
    # The fit checker waits behind a gate the test opens (gate_child.py).
    gate = folder / "fit-gate"
    gate.unlink(missing_ok=True)

    def gated(blend):
        command = workers_check.child_command(blend)

        def wrapped(index, path):
            real = command(index, path)
            if str(index) == fit_job.FIT_INDEX:
                return [sys.executable, str(HERE / "gate_child.py"), str(gate), *real]
            return real

        return wrapped

    render_ui.child_command = gated

    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    rig = poses_check.make_rig()
    passes_check.add_body(rig)
    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    settings = getattr(scene, SCENE_OUTPUT)
    settings.character_name = "Test Bot"
    settings.output_dir = str(folder / "mods")
    settings.workers = 2

    # Not the working copy yet: refused.
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "avatar.blend"))
    try:
        result = bpy.ops.factorio_avatar_baker.render(tier="mech")
        assert result == {"CANCELLED"}, result
    except RuntimeError:
        pass  # reported as an error: fine
    assert bpy.ops.factorio_avatar_baker.make_factorio_copy() == {"FINISHED"}
    render_scene.build(scene, rig)
    bpy.ops.wm.save_mainfile()
    blend = bpy.data.filepath
    assert blend.endswith("avatar_factorio.blend"), blend
    # Headless, bpy.data.is_dirty doesn't follow edits as the UI does; the test says when.
    changed = [False]
    operators.file_changed = lambda: changed[0]

    # An earlier render of this file: every mech frame but the hover ones.
    frame_dir = render_ui.frames_dir(blend)
    source = fingerprint.unit_sources(scene)
    earlier = [u for u in workers.select_units(tiers=["mech"]) if u.animation != HOVER]
    workers.apply_stamps(frame_dir, earlier, "CYCLES", source)
    blanks = {}
    for unit in earlier:
        anim = animation(unit.tier, unit.animation)
        for frame in range(anim.frames):
            for layer, path in zip(anim.layers, unit.frame_files(frame_dir, frame), strict=True):
                box = anim.boxes[layer]
                size = (box.width, box.height)
                if size not in blanks:
                    blanks[size] = encode_png(np.zeros((box.height, box.width, 4), np.uint8))
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(blanks[size])
    mtime = os.stat(blend).st_mtime_ns
    setup_bytes = Path(blend).read_bytes()

    # --- render the mech tier ---------------------------------------------------------------
    render_ui.fit_lines = None
    began = time.monotonic()
    assert bpy.ops.factorio_avatar_baker.render(tier="mech") == {"FINISHED"}
    seconds = time.monotonic() - began
    # Render returned before any fit result exists: the checker is still behind the gate.
    assert render_ui.fit_lines is None and render_ui.fit_job is not None
    assert render_ui.fit_job.pending and render_ui.fit_checking()
    fit_state = fit_job.read(frame_dir)
    assert fit_state["state"] == fit_job.RUNNING and "lines" not in fit_state, fit_state
    assert fit_state["tiers"] == ["mech"], fit_state
    print(f"Render returned in {seconds:.2f} s, fit check pending")
    gate.touch()
    assert os.stat(blend).st_mtime_ns == mtime, "an unchanged file was saved again"
    session = render_ui.current
    assert session.busy and session.label == tier("mech").label
    assert session.job.job["frames_done_at_start"] == sum(u.frames() for u in earlier)
    try:
        result = bpy.ops.factorio_avatar_baker.render(tier="none")
        assert result == {"CANCELLED"}, result
    except RuntimeError:
        pass
    assert session.job.copy_process is not None, "no render copy made"
    session = follow(render_ui, operators)
    assert session.phase == render_ui.DONE, session.status()
    # The timer showed the background check's lines: those of the check in this session.
    assert render_ui.fit_job is None and render_ui.fit_error is None, render_ui.fit_error
    expected = fit.summary(fit.check(scene, ["mech"]))
    assert render_ui.fit_lines == expected, (render_ui.fit_lines, expected)
    assert fit_job.read(frame_dir)["state"] == fit_job.DONE
    print(f"fit lines from the background check: {render_ui.fit_lines}")
    # The workers rendered from the render copy; the setup file is byte for byte the same.
    assert Path(blend).read_bytes() == setup_bytes, "the setup file changed"
    copy = render_copy.copy_path(frame_dir)
    assert session.progress["render_copy"]["state"] == workers.DONE, session.progress
    copy_mtime = copy.stat().st_mtime_ns
    hover = [u for u in workers.select_units(tiers=["mech"], animations=[HOVER])]
    rendered = sum(w["rendered"] for w in session.progress["workers"])
    assert rendered == sum(u.frames() for u in hover) == 40, session.progress
    mod_dir = folder / "mods" / "test-bot-character"
    assert session.result.mod_dir == mod_dir
    assert session.result.tiers == {"none": sheets.STAND_IN, "heavy": sheets.STAND_IN,
                                    "power": sheets.STAND_IN, "mech": sheets.RENDERED}
    problems = sheets.check_sheets(mod.sheet_dir(mod_dir))
    assert problems == [], problems
    info = json.loads((mod_dir / "info.json").read_text(encoding="utf-8"))
    assert (info["name"], info["version"], info["title"]) == (
        "test-bot-character", "1.0.0", "Test Bot character skin"), info
    spec = session.result.spec

    def lua():
        return {rel: (mod_dir / rel).read_bytes() for rel in mod.lua_files(spec)}

    first_lua = lua()
    hover_sheet = mod.sheet_dir(mod_dir) / sheets.sheet_paths("mech", HOVER, "main")[0]
    first_sheet = hover_sheet.stat().st_mtime_ns
    print(f"rendered {rendered} frames, mod at {mod_dir}")

    # --- stop -----------------------------------------------------------------------------
    for unit in hover:
        for path in unit.frame_files(frame_dir, 0):
            path.unlink()
    assert bpy.ops.factorio_avatar_baker.render(tier="mech") == {"FINISHED"}
    # Nothing visible changed: the last fit result is reused at once, no checker starts.
    assert render_ui.fit_job is None and render_ui.fit_lines == expected
    assert bpy.ops.factorio_avatar_baker.stop_render() == {"FINISHED"}
    session = follow(render_ui, operators)
    assert session.phase in (render_ui.STOPPED, render_ui.DONE), session.status()
    print(f"stop: {session.status()}")

    # --- render the tier again: version and Lua unchanged ----------------------------------
    for unit in hover[:3]:
        for path in unit.frame_files(frame_dir, 1):
            path.unlink(missing_ok=True)
    assert bpy.ops.factorio_avatar_baker.render(tier="mech") == {"FINISHED"}
    assert os.stat(blend).st_mtime_ns == mtime
    session = follow(render_ui, operators)
    assert session.phase == render_ui.DONE, session.status()
    assert 3 <= sum(w["rendered"] for w in session.progress["workers"]) <= 11
    assert session.progress["render_copy"]["reused"], "an unchanged setup made a new copy"
    assert copy.stat().st_mtime_ns == copy_mtime
    assert not session.result.bumped
    info = json.loads((mod_dir / "info.json").read_text(encoding="utf-8"))
    assert info["version"] == "1.0.0", info
    assert lua() == first_lua, "re-rendering a tier changed the Lua"
    assert hover_sheet.stat().st_mtime_ns != first_sheet, "sheet not repacked"
    assert sheets.check_sheets(mod.sheet_dir(mod_dir)) == []

    # --- Write Mod after a title change: no render, same version and Lua --------------------
    settings.title = "Renamed"
    assert bpy.ops.factorio_avatar_baker.write_mod() == {"FINISHED"}
    session = follow(render_ui, operators)
    assert session.phase == render_ui.DONE, session.status()
    info = json.loads((mod_dir / "info.json").read_text(encoding="utf-8"))
    assert (info["version"], info["title"]) == ("1.0.0", "Renamed"), info
    assert lua() == first_lua
    assert not workers.render_running(frame_dir)

    # --- Export Zip: the written folder as <name>_<version>/, the same bytes twice -----------
    import zipfile

    zip_path = folder / "shared" / "test-bot-character_1.0.0.zip"
    assert bpy.ops.factorio_avatar_baker.export_zip(filepath=str(zip_path)) == {"FINISHED"}
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        assert archive.testzip() is None
        assert {n.split("/")[0] for n in names} == {"test-bot-character_1.0.0"}, names[:5]
        assert "test-bot-character_1.0.0/info.json" in names
        assert archive.read("test-bot-character_1.0.0/data.lua") == first_lua["data.lua"]
        hover_name = "test-bot-character_1.0.0/graphics/" + str(
            sheets.sheet_paths("mech", HOVER, "main")[0])
        assert hover_name in names, hover_name
    first_zip = zip_path.read_bytes()
    assert bpy.ops.factorio_avatar_baker.export_zip(filepath=str(zip_path)) == {"FINISHED"}
    assert zip_path.read_bytes() == first_zip
    print(f"zipped {len(names)} entries to {zip_path}")

    # --- a file with unsaved changes is saved first; nothing visible changed: frames kept -----
    changed[0] = True
    other = earlier[0]
    assert not other.missing(frame_dir)
    total = sum(u.frames() for u in workers.select_units(tiers=["mech"]))
    assert bpy.ops.factorio_avatar_baker.render(tier="mech") == {"FINISHED"}
    assert os.stat(blend).st_mtime_ns != mtime, "a changed file was not saved"
    session = render_ui.current
    assert session.job.job["frames_done_at_start"] == total, "a plain save discarded frames"
    session = follow(render_ui, operators)
    assert session.phase == render_ui.DONE, session.status()

    # --- the panel's engine: Cycles by default; EEVEE discards the frames, reuses the copy -----
    assert settings.engine == "CYCLES"
    assert session.job.job["engine"] == "CYCLES"
    settings.engine = "EEVEE"
    assert bpy.ops.factorio_avatar_baker.render(tier="mech") == {"FINISHED"}
    session = render_ui.current
    assert session.job.job["engine"] == "EEVEE", session.job.job
    assert session.job.job["frames_done_at_start"] == 0, "frames of the other engine kept"
    assert session.job.job["render_copy"]["reused"], "the engine is not part of the copy"
    session.job.stop(kill=True)
    session = follow(render_ui, operators)
    assert session.phase in (render_ui.STOPPED, render_ui.FAILED), session.status()
    settings.engine = "CYCLES"

    # --- a visible change (the body's colour) discards the tier's frames ------------------------
    material = bpy.data.materials.new("Paint")
    material.diffuse_color = (0.9, 0.1, 0.1, 1.0)
    body = next(o for o in scene.objects if o.type == "MESH" and "fab_own" not in o)
    body.data.materials.append(material)
    assert bpy.ops.factorio_avatar_baker.render(tier="mech") == {"FINISHED"}
    session = render_ui.current
    assert session.job.job["frames_done_at_start"] == 0, "stale frames kept"
    session.job.stop(kill=True)
    session = follow(render_ui, operators)
    assert session.phase in (render_ui.STOPPED, render_ui.FAILED), session.status()
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)
    sys.stdout.flush()
    os._exit(0)
