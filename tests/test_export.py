# SPDX-License-Identifier: GPL-3.0-or-later
"""From frames to the mod folder (output/export.py) and the version rule
(mod.release_version): re-exporting keeps the version and every Lua byte; a Lua change
bumps it."""

import importlib
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from conftest import PACKAGE

anim = importlib.import_module(f"{PACKAGE}.contract.animations")
layout = importlib.import_module(f"{PACKAGE}.contract.layout")
png = importlib.import_module(f"{PACKAGE}.output.png")
sheets = importlib.import_module(f"{PACKAGE}.output.sheets")
mod = importlib.import_module(f"{PACKAGE}.output.mod")
export = importlib.import_module(f"{PACKAGE}.output.export")

SPEC = mod.ModSpec(name="nova-character", skin_id="nova", title="Nova", character_name="Nova")


def _lua(mod_dir: Path) -> dict:
    return {rel: (mod_dir / rel).read_bytes() for rel in mod.lua_files(SPEC)}


def _version(mod_dir: Path) -> str:
    return json.loads((mod_dir / "info.json").read_text(encoding="utf-8"))["version"]


# --- release_version -----------------------------------------------------------------------


def test_new_folder_takes_spec_version(tmp_path):
    assert mod.release_version(SPEC, tmp_path / "missing") == ("1.0.0", None)


def test_same_lua_keeps_version(tmp_path):
    mod.write_mod(replace(SPEC, version="1.4.2"), tmp_path)
    # Title, description and the requested version don't touch the Lua: the folder's version
    # is kept.
    assert mod.release_version(replace(SPEC, title="Other"), tmp_path) == ("1.4.2", None)


def test_locale_change_keeps_version(tmp_path):
    # A folder written with older locale text (the corpse used to be "<name> corpse"): the
    # Lua is unchanged, so the version stays and the new locale is written under it.
    mod.write_mod(replace(SPEC, version="1.4.2"), tmp_path)
    locale = tmp_path / mod.LOCALE_PATH
    old = locale.read_text(encoding="utf-8").replace("Nova's remains", "Nova corpse")
    assert old != locale.read_text(encoding="utf-8")
    locale.write_text(old, encoding="utf-8")
    assert mod.release_version(SPEC, tmp_path) == ("1.4.2", None)
    mod.write_mod(replace(SPEC, version="1.4.2"), tmp_path)
    assert "Nova's remains" in locale.read_text(encoding="utf-8")
    assert _version(tmp_path) == "1.4.2"


def test_lua_change_bumps_minor(tmp_path):
    mod.write_mod(replace(SPEC, version="1.4.2"), tmp_path)
    assert mod.release_version(replace(SPEC, skin_id="other"), tmp_path) == ("1.5.0", "1.4.2")
    (tmp_path / "data.lua").write_text("-- edited by hand\n", encoding="utf-8")
    assert mod.release_version(SPEC, tmp_path) == ("1.5.0", "1.4.2")
    (tmp_path / "data.lua").unlink()
    assert mod.release_version(SPEC, tmp_path) == ("1.5.0", "1.4.2")


@pytest.mark.parametrize("info", ['{"name": "someone-else", "version": "3.0.0"}',
                                  '{"name": "nova-character", "version": "x"}',
                                  "not json", "[]"])
def test_foreign_or_broken_info_starts_over(tmp_path, info):
    mod.write_mod(SPEC, tmp_path)
    (tmp_path / "info.json").write_text(info, encoding="utf-8")
    assert mod.release_version(SPEC, tmp_path) == ("1.0.0", None)


# --- export_mod ----------------------------------------------------------------------------


@pytest.fixture
def tiny(monkeypatch):
    """Contract animations at 2x3 px (shadow 4x3), so packing is quick."""

    def tiny_layout(tier_id, name, layer, resolution=1):
        a = anim.animation(tier_id, name)
        width = 4 if layer == anim.SHADOW else 2
        return layout.sheet_layout(width * resolution, 3 * resolution, a.frames, a.directions,
                                   max_px=40 * resolution)

    monkeypatch.setattr(sheets, "layer_layout", tiny_layout)
    monkeypatch.setattr(mod, "layer_layout", tiny_layout)
    return tiny_layout


def _write_tier(frame_dir: Path, tier_id: str, layer_layout, value: int, resolution=1):
    for _t, name, layer, direction, frame in anim.iter_frames(tier_id):
        lay = layer_layout(tier_id, name, layer, resolution)
        path = frame_dir / anim.frame_path(tier_id, name, direction, frame, layer)
        path.parent.mkdir(parents=True, exist_ok=True)
        px = np.full((lay.frame_height, lay.frame_width, 4), value, np.uint8)
        png.write_png(path, px, row_filter="none", level=1)


def test_export_then_rerender_one_tier(tmp_path, tiny):
    frames, mod_dir = tmp_path / "frames", tmp_path / "mods" / SPEC.name
    _write_tier(frames, "none", tiny, 50)
    first = export.export_mod(frames, mod_dir, SPEC)
    assert first.spec.version == "1.0.0" and not first.bumped
    assert first.tiers == {"none": sheets.RENDERED, "heavy": sheets.COPIED,
                           "power": sheets.COPIED, "mech": sheets.STAND_IN}
    assert sheets.check_sheets(mod.sheet_dir(mod_dir)) == []
    lua, version = _lua(mod_dir), _version(mod_dir)
    sheet = mod.sheet_dir(mod_dir) / sheets.sheet_paths("mech", "idle_with_gun", anim.MAIN)[0]
    stand_in = sheet.read_bytes()

    # Render the mech tier on its own: only sprites change.
    _write_tier(frames, "mech", tiny, 200)
    again = export.export_mod(frames, mod_dir, SPEC)
    assert again.tiers["mech"] == sheets.RENDERED and not again.bumped
    assert _version(mod_dir) == version == "1.0.0"
    assert _lua(mod_dir) == lua
    assert sheet.read_bytes() != stand_in
    assert sheets.check_sheets(mod.sheet_dir(mod_dir)) == []


def test_export_partial_tier_writes_nothing(tmp_path, tiny):
    frames, mod_dir = tmp_path / "frames", tmp_path / "mod"
    _write_tier(frames, "none", tiny, 50)
    next(frames.glob("none/idle/*/*.png")).unlink()
    with pytest.raises(sheets.SheetError):
        export.export_mod(frames, mod_dir, SPEC)
    assert not mod_dir.exists()


def test_export_reports_lua_change(tmp_path, tiny):
    frames, mod_dir = tmp_path / "frames", tmp_path / "mod"
    export.export_mod(frames, mod_dir, SPEC)
    changed = export.export_mod(frames, mod_dir, replace(SPEC, skin_id="nova2"))
    assert changed.bumped and changed.previous_version == "1.0.0"
    assert changed.spec.version == "1.1.0" == _version(mod_dir)


def test_resolution_switch_bumps_the_version(tmp_path, tiny):
    """Frames rendered at 2× pack at 2× only; writing the mod at 2× after 1× changes the Lua,
    so the version goes up, and the sheets are the 2× layout."""
    one, two = tmp_path / "frames", tmp_path / "frames_2x"
    mod_dir = tmp_path / "mod"
    _write_tier(one, "none", tiny, 50)
    _write_tier(two, "none", tiny, 60, resolution=2)
    assert not export.export_mod(one, mod_dir, SPEC).bumped
    spec2 = replace(SPEC, resolution=2)
    with pytest.raises(sheets.SheetError):
        export.export_mod(one, mod_dir, spec2)  # 1× frames are the wrong size
    result = export.export_mod(two, mod_dir, spec2)
    assert result.bumped and result.previous_version == "1.0.0"
    assert _version(mod_dir) == "1.1.0"
    assert sheets.check_sheets(mod.sheet_dir(mod_dir), resolution=2) == []
    assert sheets.check_sheets(mod.sheet_dir(mod_dir)) != []
    # Writing it again at 2× keeps the version.
    assert not export.export_mod(two, mod_dir, spec2).bumped
    assert _version(mod_dir) == "1.1.0"


def test_resolution_switch_replaces_split_sheets(tmp_path, monkeypatch):
    """With a fixed sheet limit (as the real 8192 px) a 2× layer splits into more files than
    at 1×; writing the mod at one resolution and then the other removes the files only the
    other names, so the sheet check passes both ways."""

    def fixed_layout(tier_id, name, layer, resolution=1):
        a = anim.animation(tier_id, name)
        width = 4 if layer == anim.SHADOW else 2
        return layout.sheet_layout(width * resolution, 3 * resolution, a.frames, a.directions,
                                   max_px=96)

    monkeypatch.setattr(sheets, "layer_layout", fixed_layout)
    monkeypatch.setattr(mod, "layer_layout", fixed_layout)
    one, two = tmp_path / "frames", tmp_path / "frames_2x"
    mod_dir = tmp_path / "mod"
    _write_tier(one, "none", fixed_layout, 50)
    _write_tier(two, "none", fixed_layout, 60, resolution=2)
    counts = {r: len(sheets.sheet_paths("none", "running_with_gun", anim.SHADOW, r))
              for r in (1, 2)}
    assert counts[1] < counts[2]
    spec2 = replace(SPEC, resolution=2)
    export.export_mod(one, mod_dir, SPEC)
    export.export_mod(two, mod_dir, spec2)
    assert sheets.check_sheets(mod.sheet_dir(mod_dir), resolution=2) == []
    export.export_mod(one, mod_dir, SPEC)
    assert sheets.check_sheets(mod.sheet_dir(mod_dir)) == []
