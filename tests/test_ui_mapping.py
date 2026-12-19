# SPDX-License-Identifier: GPL-3.0-or-later
"""The panel's bone list, bone fixes and import hints (ui/mapping.py), without Blender."""

import sys

import pytest
from factorio_avatar_baker.contract import humanoid
from factorio_avatar_baker.ui.mapping import (
    FOUND,
    IMPORTERS,
    MISSING,
    UNMAPPED,
    assign,
    bone_label,
    bone_rows,
    importer_hints,
    optional_rows,
    required_rows,
)


def test_ui_mapping_imports_without_bpy():
    assert "bpy" not in sys.modules


def test_bone_label():
    assert bone_label("leftUpperArm") == "Left upper arm"
    assert bone_label("hips") == "Hips"
    assert bone_label("rightThumbMetacarpal") == "Right thumb metacarpal"


def test_rows_states():
    stored = {"hips": "Hips", "spine": "Gone", "chest": "Chest", "neck": "OldNeck"}
    rows = {row.bone: row for row in bone_rows(stored, ["Hips", "Chest"])}
    assert [row.bone for row in bone_rows({}, [])] == list(humanoid.BONES)
    assert rows["hips"].state == FOUND and not rows["hips"].stale
    assert rows["spine"].state == MISSING and rows["spine"].stale  # stored, bone gone
    assert rows["head"].state == MISSING and not rows["head"].stale
    assert rows["chest"].state == FOUND and not rows["chest"].required
    assert rows["neck"].state == UNMAPPED and rows["neck"].stale
    assert rows["jaw"].state == UNMAPPED and rows["jaw"].stored == ""


def test_required_and_optional_rows_split():
    assert [r.bone for r in required_rows({}, [])] == list(humanoid.REQUIRED)
    assert [r.bone for r in optional_rows({}, [])] == list(humanoid.OPTIONAL)
    assert all(r.state == MISSING for r in required_rows({}, []))
    assert all(r.state == UNMAPPED for r in optional_rows({}, []))


def test_assign_sets_clears_and_moves():
    stored = {"hips": "A", "spine": "B", "neck": "Stale"}
    new, taken = assign(stored, "head", "C")
    assert new == {"hips": "A", "spine": "B", "neck": "Stale", "head": "C"} and taken is None
    assert list(new) == [b for b in humanoid.BONES if b in new]  # BONES order
    new, taken = assign(stored, "chest", "B")  # B moves from spine to chest
    assert new == {"hips": "A", "chest": "B", "neck": "Stale"} and taken == "spine"
    new, taken = assign(stored, "spine", "B")  # same bone again: nothing moves
    assert new == stored and taken is None
    new, taken = assign(stored, "hips", "")
    assert new == {"spine": "B", "neck": "Stale"} and taken is None
    assert stored == {"hips": "A", "spine": "B", "neck": "Stale"}  # input untouched
    with pytest.raises(KeyError):
        assign(stored, "tail", "A")


def test_importer_hints():
    assert [i.files for i in importer_hints(lambda _op: False)] == ["VRM", "PMX"]
    assert importer_hints(lambda _op: True) == []
    only_vrm = importer_hints(lambda op: op == "import_scene.vrm")
    assert [i.addon for i in only_vrm] == ["MMD Tools"]
    assert all(i.url.startswith("https://extensions.blender.org/") for i in IMPORTERS)
