# SPDX-License-Identifier: GPL-3.0-or-later
"""Sheet packing, shadow cleaning, stand-ins and the sheet checker, with synthetic frames."""

import importlib
from pathlib import Path

import numpy as np
import pytest
from conftest import PACKAGE

anim = importlib.import_module(f"{PACKAGE}.contract.animations")
layout = importlib.import_module(f"{PACKAGE}.contract.layout")
png = importlib.import_module(f"{PACKAGE}.output.png")
sheets = importlib.import_module(f"{PACKAGE}.output.sheets")


def _tagged(lay, direction, frame):
    """A frame whose pixels say which (direction, frame) it is."""
    px = np.zeros((lay.frame_height, lay.frame_width, 4), np.uint8)
    px[..., 0] = direction
    px[..., 1] = frame
    px[..., 3] = 255
    return px


def _check_placed(lay, arrays):
    """Every frame sits where Factorio reads frame ``direction * frames + frame``."""
    assert len(arrays) == lay.file_count
    for i, arr in enumerate(arrays):
        w, h = lay.file_size(i)
        assert arr.shape == (h, w, 4)
    # Walk Factorio's order: line_length per line, lines_per_file per file.
    for n in range(lay.directions * lay.frames):
        direction, frame = divmod(n, lay.frames)
        line, column = divmod(n, lay.line_length)
        file_index, row = divmod(line, lay.lines_per_file)
        y, x = row * lay.frame_height, column * lay.frame_width
        tile = arrays[file_index][y : y + lay.frame_height, x : x + lay.frame_width]
        assert (tile[..., 0] == direction).all() and (tile[..., 1] == frame).all()


@pytest.mark.parametrize(
    ("args", "sizes"),
    [
        ((4, 6, 5, 3, 8192), [(20, 18)]),  # one line per direction, one file
        ((4, 6, 5, 7, 24), [(20, 24), (20, 18)]),  # split: 4 + 3 directions
        ((4, 6, 6, 2, 16), [(12, 12), (12, 12)]),  # wrap: 3 per line, 1 direction per file
        ((2, 3, 22, 18, 32), [(22, 30), (22, 30), (22, 30), (22, 18)]),  # wrap + split
    ],
)
def test_pack_frames_sizes_and_splits(args, sizes):
    lay = layout.sheet_layout(*args[:4], max_px=args[4])
    arrays = sheets.pack_frames(lay, lambda d, f: _tagged(lay, d, f))
    assert [(a.shape[1], a.shape[0]) for a in arrays] == sizes
    _check_placed(lay, arrays)


def test_pack_frames_rejects_wrong_frame_size():
    lay = layout.sheet_layout(4, 6, 5, 3)
    with pytest.raises(sheets.SheetError, match="expected 4x6"):
        sheets.pack_frames(lay, lambda d, f: np.zeros((6, 5, 4), np.uint8))


def test_clean_shadow():
    frame = np.zeros((10, 10, 4), np.uint8)
    frame[..., :3] = 200  # colour is ignored
    frame[2:6, 2:6, 3] = 120  # a shadow blob: kept
    frame[8, 8, 3] = 200  # isolated speck: dropped
    frame[0, 9, 3] = 5  # faint noise: dropped
    out = sheets.clean_shadow(frame)
    assert (out[..., :3] == 0).all()
    assert (out[2:6, 2:6, 3] == 120).all()
    assert out[8, 8, 3] == 0 and out[0, 9, 3] == 0
    assert np.count_nonzero(out[..., 3]) == 16
    assert frame[8, 8, 3] == 200  # input untouched


def test_sheet_paths():
    assert [str(p) for p in sheets.sheet_paths("none", "idle", anim.MAIN)] == ["none/idle-main.png"]
    assert [str(p) for p in sheets.sheet_paths("mech", "running_with_gun", anim.SHADOW)] == [
        "mech/running_with_gun-shadow.png"
    ]


def _write_frames(frame_dir, tier_id, layer_layout, skip=0):
    """Write every frame of a tier (tagged; shadows as solid blocks), minus the last ``skip``."""
    todo = list(anim.iter_frames(tier_id))
    for tier_id, name, layer, direction, frame in todo[: len(todo) - skip]:
        lay = layer_layout(tier_id, name, layer)
        path = Path(frame_dir) / anim.frame_path(tier_id, name, direction, frame, layer)
        path.parent.mkdir(parents=True, exist_ok=True)
        px = _tagged(lay, direction, frame)
        if layer == anim.SHADOW:
            px[..., :3] = 77
            px[..., 3] = 99
        png.write_png(path, px, row_filter="none", level=1)


def test_pack_layer_real_layout(tmp_path):
    """The smallest contract animation, at its real crop-box sizes."""
    frames, out = tmp_path / "frames", tmp_path / "sheets"
    name = "idle_with_gun_in_air"
    for _, n, layer, direction, frame in anim.iter_frames("mech"):
        if n != name:
            continue
        lay = layout.layer_layout("mech", name, layer)
        path = frames / anim.frame_path("mech", name, direction, frame, layer)
        path.parent.mkdir(parents=True, exist_ok=True)
        px = _tagged(lay, direction, frame)
        if layer == anim.SHADOW:
            px[..., :3] = 50
        png.write_png(path, px, row_filter="none", level=1)

    for layer in (anim.MAIN, anim.SHADOW):
        (path,) = sheets.pack_layer(frames, out, "mech", name, layer)
        lay = layout.layer_layout("mech", name, layer)
        assert png.read_png_size(path) == lay.file_size(0)
        sheet = png.read_png(path)
        if layer == anim.MAIN:
            _check_placed(lay, [sheet])
        else:  # cleaned: colour dropped, alpha kept
            assert (sheet[..., :3] == 0).all() and (sheet[..., 3] == 255).all()
    problems = sheets.check_sheets(out, ["mech"])  # only the other animations are missing
    assert problems and all(p.endswith(": missing") and name not in p for p in problems)


def test_pack_layer_missing_frame(tmp_path):
    with pytest.raises(sheets.SheetError, match="missing frame"):
        sheets.pack_layer(tmp_path, tmp_path / "out", "mech", "idle_with_gun_in_air", "main")


@pytest.fixture
def tiny(monkeypatch):
    """Contract animations at 2x3 px (shadow 4x3) and a 40 px limit: fast, and every
    layer wraps and splits into several files."""

    def tiny_layout(tier_id, name, layer, resolution=1):
        a = anim.animation(tier_id, name)
        width = 4 if layer == anim.SHADOW else 2
        return layout.sheet_layout(width * resolution, 3 * resolution, a.frames, a.directions,
                                   max_px=40 * resolution)

    monkeypatch.setattr(sheets, "layer_layout", tiny_layout)
    return tiny_layout


def test_split_names(tiny):
    paths = sheets.sheet_paths("none", "running_with_gun", anim.MAIN)
    assert [str(p) for p in paths] == [f"none/running_with_gun-main-{i}.png" for i in (1, 2, 3)]


def test_build_sheets_default_tier_only(tmp_path, tiny):
    frames, out = tmp_path / "frames", tmp_path / "sheets"
    _write_frames(frames, "none", tiny)
    status = sheets.build_sheets(frames, out)
    assert status == {
        "none": sheets.RENDERED,
        "heavy": sheets.COPIED,
        "power": sheets.COPIED,
        "mech": sheets.STAND_IN,
    }
    assert sheets.check_sheets(out) == []
    for name, layer in sheets._layers("none"):
        lay = tiny("none", name, layer)
        paths = sheets.sheet_paths("none", name, layer)
        assert len(paths) == lay.file_count > 1
        arrays = [png.read_png(out / p) for p in paths]
        if layer == anim.MAIN:
            _check_placed(lay, arrays)
        else:
            assert all((a[..., :3] == 0).all() and (a[..., 3] == 99).all() for a in arrays)
        for p in paths:
            copy = Path(str(p).replace("none/", "heavy/", 1))
            assert (out / copy).read_bytes() == (out / p).read_bytes()
    for name, layer in sheets._layers("mech"):
        for i, p in enumerate(sheets.sheet_paths("mech", name, layer)):
            blank = png.read_png(out / p)
            assert (blank == 0).all()
            assert (blank.shape[1], blank.shape[0]) == tiny("mech", name, layer).file_size(i)


def test_build_sheets_nothing_rendered(tmp_path, tiny):
    status = sheets.build_sheets(tmp_path / "frames", tmp_path / "sheets")
    assert set(status.values()) == {sheets.STAND_IN}
    assert sheets.check_sheets(tmp_path / "sheets") == []


def test_build_sheets_partial_tier_fails(tmp_path, tiny):
    frames = tmp_path / "frames"
    _write_frames(frames, "none", tiny)
    _write_frames(frames, "heavy", tiny, skip=1)
    with pytest.raises(sheets.SheetError, match="'heavy' is partly rendered: 1 of"):
        sheets.build_sheets(frames, tmp_path / "sheets")
    assert not (tmp_path / "sheets").exists()  # nothing packed before the error


def test_fill_tier_without_source_sheets(tmp_path, tiny):
    # Same layouts as `none`, but `none` has no sheets: stand-ins, not a failed copy.
    assert sheets.fill_tier(tmp_path, "heavy") == sheets.STAND_IN
    assert sheets.check_sheets(tmp_path, ["heavy"]) == []


@pytest.fixture(scope="module")
def stand_ins(tmp_path_factory):
    """Stand-in sheets for all four tiers at the real contract sizes."""
    out = tmp_path_factory.mktemp("stand_ins")
    for t in anim.TIERS:
        assert sheets.fill_tier(out, t.id, None) == sheets.STAND_IN
    return out


def test_checker_passes_real_sizes(stand_ins):
    assert sheets.check_sheets(stand_ins) == []
    sheets.verify_sheets(stand_ins)
    size = png.read_png_size(stand_ins / "mech" / "running_with_gun-main.png")
    assert size == layout.layer_layout("mech", "running_with_gun", anim.MAIN).file_size(0)


def test_checker_fails_on_wrong_size(tmp_path, stand_ins):
    bad = tmp_path / "sheets"
    for t in anim.TIERS:
        (bad / t.id).mkdir(parents=True)
        for p in (stand_ins / t.id).iterdir():
            (bad / t.id / p.name).write_bytes(p.read_bytes())
    w, h = layout.layer_layout("none", "idle", anim.MAIN).file_size(0)
    (bad / "none" / "idle-main.png").write_bytes(png.blank_png(w, h + 1))
    problems = sheets.check_sheets(bad)
    assert problems == [f"none/idle-main.png: {w}x{h + 1}, layout says {w}x{h}"]
    with pytest.raises(sheets.SheetError, match="idle-main.png"):
        sheets.verify_sheets(bad)


def test_checker_reports_missing_stray_and_unreadable(tmp_path):
    sheets.fill_tier(tmp_path, "none", None)
    (tmp_path / "none" / "idle-shadow.png").unlink()
    (tmp_path / "none" / "idle-main-2.png").write_bytes(png.blank_png(2, 2))
    (tmp_path / "none" / "running-main.png").write_bytes(b"not a png")
    problems = sheets.check_sheets(tmp_path, ["none"])
    assert "none/idle-shadow.png: missing" in problems
    assert "none/idle-main-2.png: not in the layout" in problems
    assert any(p.startswith("none/running-main.png: unreadable") for p in problems)
    assert len(problems) == 3


def test_checker_flags_oversized_sheet(tmp_path, monkeypatch):
    big = layout.SheetLayout(9000, 10, 1, 1, 1, 1, 1)  # bypasses sheet_layout's own limit
    monkeypatch.setattr(sheets, "layer_layout", lambda *a: big)
    (tmp_path / "none").mkdir()
    for name, layer in sheets._layers("none"):
        (tmp_path / sheets.sheet_paths("none", name, layer)[0]).write_bytes(png.blank_png(9000, 10))
    problems = sheets.check_sheets(tmp_path, ["none"])
    assert problems and all("larger than 8192 px" in p for p in problems)
