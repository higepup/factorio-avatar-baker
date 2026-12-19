# SPDX-License-Identifier: GPL-3.0-or-later
"""Sheet layout: columns, rows, files and the 8192 px limit."""

import ast
import importlib

import pytest
from conftest import PACKAGE, ROOT

anim = importlib.import_module(f"{PACKAGE}.contract.animations")
layout = importlib.import_module(f"{PACKAGE}.contract.layout")

MAX = layout.MAX_SHEET_PX


def _check_packing(lay):
    """Every frame has its own slot, inside its file, and no file passes the limit."""
    seen = set()
    for direction in range(lay.directions):
        for frame in range(lay.frames):
            f, x, y = lay.position(direction, frame)
            assert direction in lay.file_directions(f)
            w, h = lay.file_size(f)
            assert 0 <= x and x + lay.frame_width <= w
            assert 0 <= y and y + lay.frame_height <= h
            seen.add((f, x, y))
    assert len(seen) == lay.frames * lay.directions
    for f in range(lay.file_count):
        w, h = lay.file_size(f)
        assert w <= MAX and h <= MAX
    assert sum(len(lay.file_directions(f)) for f in range(lay.file_count)) == lay.directions


def test_eight_directions_one_file():
    lay = layout.layer_layout("none", "idle", anim.MAIN)  # 128 x 176 px, 22 x 8
    assert (lay.line_length, lay.lines_per_direction) == (22, 1)
    assert lay.file_count == 1 and not lay.split
    assert lay.lines_per_file == 8
    assert lay.file_size(0) == (22 * 128, 8 * 176)
    assert lay.position(0, 0) == (0, 0, 0)
    assert lay.position(3, 5) == (0, 5 * 128, 3 * 176)
    _check_packing(lay)


def test_forty_directions_must_split():
    # 22 x 40 like mech running_with_gun, with frames too tall for 40 rows in 8192 px.
    lay = layout.sheet_layout(160, 256, 22, 40)
    assert lay.line_length == 22 and lay.lines_per_direction == 1
    assert lay.split and lay.file_count == 2
    assert lay.lines_per_file == 20
    assert list(lay.file_directions(1)) == list(range(20, 40))
    assert lay.file_size(0) == (22 * 160, 20 * 256)
    assert lay.position(20, 0) == (1, 0, 0)
    assert lay.position(39, 21) == (1, 21 * 160, 19 * 256)
    _check_packing(lay)


def test_forty_directions_wrapped_like_vanilla_mech():
    # Too wide for 22 frames on one line: wraps to 11 per line, 2 lines per direction.
    # Same shape as vanilla mech running_with_gun: 5 files, lines_per_file 16.
    lay = layout.sheet_layout(400, 448, 22, 40)
    assert (lay.line_length, lay.lines_per_direction) == (11, 2)
    assert lay.file_count == 5 and lay.lines_per_file == 16
    assert lay.position(9, 13) == (1, 2 * 400, 3 * 448)
    _check_packing(lay)


def test_uneven_split_last_file_shorter():
    lay = layout.sheet_layout(100, 1000, 4, 18)  # 8 rows per file at most
    assert lay.file_count == 3 and lay.lines_per_file == 6
    assert [len(lay.file_directions(f)) for f in range(3)] == [6, 6, 6]
    lay = layout.sheet_layout(100, 1000, 4, 17)
    assert [len(lay.file_directions(f)) for f in range(3)] == [6, 6, 5]
    assert lay.file_size(2) == (400, 5000)
    _check_packing(lay)


def test_prime_frame_count_wraps_to_single_frames():
    lay = layout.sheet_layout(5000, 100, 5, 8)
    assert lay.line_length == 1 and lay.lines_per_direction == 5
    _check_packing(lay)


@pytest.mark.parametrize(
    "args",
    [(0, 10, 1, 1), (10, 10, 0, 1), (MAX + 2, 10, 1, 1), (10, 10, 3, 1, 25)],
)
def test_impossible_layouts_rejected(args):
    with pytest.raises(ValueError):
        layout.sheet_layout(*args)


def test_out_of_range():
    lay = layout.sheet_layout(10, 10, 4, 8)
    with pytest.raises(IndexError):
        lay.position(8, 0)
    with pytest.raises(IndexError):
        lay.position(0, 4)
    with pytest.raises(IndexError):
        lay.file_directions(1)
    with pytest.raises(KeyError):
        layout.layer_layout("none", anim.FLIPPED_SHADOW, anim.MAIN)


def test_every_contract_layer_fits():
    for t in anim.TIERS:
        for a in t.animations:
            for layer in a.layers:
                lay = layout.layer_layout(t.id, a.name, layer)
                assert lay.frames == a.frames and lay.directions == a.directions
                _check_packing(lay)


def test_no_blender_imports():
    tree = ast.parse((ROOT / "contract" / "layout.py").read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names.add(node.module.split(".")[0])
    assert not names & {"bpy", "mathutils", "bmesh"}


# --- resolution ----------------------------------------------------------------------------


def test_every_layer_has_a_layout_at_2x():
    """2× doubles each crop box; every layer still fits (wrapping or splitting as needed)."""
    for t in anim.TIERS:
        for a in t.animations:
            for layer in a.layers:
                one = layout.layer_layout(t.id, a.name, layer)
                two = layout.layer_layout(t.id, a.name, layer, 2)
                assert (two.frame_width, two.frame_height) == (2 * one.frame_width,
                                                               2 * one.frame_height)
                _check_packing(two)


def test_2x_splits_the_tallest_layers():
    # Mech running_with_gun main: 40 directions of 384 px no longer fit one 8192 px file.
    lay = layout.layer_layout("mech", "running_with_gun", anim.MAIN, 2)
    assert lay.split and lay.file_count == 2
    assert not layout.layer_layout("mech", "running_with_gun", anim.MAIN).split


def test_bad_resolution():
    with pytest.raises(ValueError):
        layout.layer_layout("none", "idle", anim.MAIN, 3)
