# SPDX-License-Identifier: GPL-3.0-or-later
"""Working-copy naming and marker lookup, without Blender."""

from itertools import islice
from pathlib import Path

from factorio_avatar_baker.rig import working_copy as wc


def test_candidates_sit_next_to_the_original():
    original = Path("/avatars/Some Avatar.blend")
    names = [path.name for path in islice(wc.copy_path_candidates(original), 3)]
    assert names == [
        "Some Avatar_factorio.blend",
        "Some Avatar_factorio_2.blend",
        "Some Avatar_factorio_3.blend",
    ]
    assert all(
        path.parent == original.parent for path in islice(wc.copy_path_candidates(original), 3)
    )


def test_free_copy_path_never_picks_an_existing_file():
    original = Path("/avatars/a.blend")
    taken = {Path("/avatars/a_factorio.blend"), Path("/avatars/a_factorio_2.blend")}
    assert wc.free_copy_path(original, exists=taken.__contains__) == Path(
        "/avatars/a_factorio_3.blend"
    )
    assert wc.free_copy_path(original, exists=lambda path: False) == Path(
        "/avatars/a_factorio.blend"
    )


def test_free_copy_path_never_returns_the_original():
    original = Path("/avatars/a_factorio.blend")
    assert wc.free_copy_path(original, exists=lambda path: path == original) != original


def test_copy_of_reads_the_marker_from_any_scene():
    assert wc.copy_of([{}, {}]) is None
    assert wc.copy_of([{}, {wc.MARKER: "a.blend"}]) == "a.blend"
    assert wc.copy_of([]) is None
