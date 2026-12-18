# SPDX-License-Identifier: GPL-3.0-or-later
"""The humanoid bone set matches docs/bone-mapping.md and the VRM 1.0 hierarchy."""

import importlib
import re

import pytest
from conftest import PACKAGE, ROOT

humanoid = importlib.import_module(f"{PACKAGE}.contract.humanoid")


def _doc_line(label):
    text = (ROOT / "docs" / "bone-mapping.md").read_text(encoding="utf-8")
    match = re.search(rf"^- {label} \((\d+)\): (.+)\.$", text, re.MULTILINE)
    assert match, f"'- {label} (n): ...' line missing from docs/bone-mapping.md"
    return int(match.group(1)), match.group(2)


def test_required_matches_doc():
    # "- Required (15): hips, spine, head; left/right upperArm, lowerArm, ..."
    count, body = _doc_line("Required")
    center, sided = body.split("; left/right ")
    expected = {b.strip() for b in center.split(",")}
    for name in sided.split(","):
        name = name.strip()
        stem = name[0].upper() + name[1:]
        expected |= {"left" + stem, "right" + stem}
    assert len(expected) == count == 15
    assert set(humanoid.REQUIRED) == expected


def test_optional_matches_doc():
    # "- Optional (40): chest, upperChest, neck, jaw; left/right shoulder, toes, eye; 30 finger ..."
    count, body = _doc_line("Optional")
    assert len(humanoid.OPTIONAL) == count == 40
    fingers = [b for b in humanoid.OPTIONAL if re.search("Thumb|Index|Middle|Ring|Little", b)]
    assert f"{len(fingers)} finger bones" in body
    stems = {b.removeprefix("left").removeprefix("right").lower() for b in humanoid.OPTIONAL}
    for word in ("chest", "upperChest", "neck", "shoulder", "toes", "eye", "jaw"):
        assert word.lower() in stems
        assert word in body


def test_sets_partition_bones():
    assert len(humanoid.BONES) == len(set(humanoid.BONES)) == 55
    assert set(humanoid.REQUIRED) | set(humanoid.OPTIONAL) == set(humanoid.BONES)
    assert not set(humanoid.REQUIRED) & set(humanoid.OPTIONAL)


def test_parents_come_first():
    seen = set()
    for bone in humanoid.BONES:
        parent = humanoid.PARENT[bone]
        assert parent is None or parent in seen, bone
        seen.add(bone)
    assert [b for b in humanoid.BONES if humanoid.PARENT[b] is None] == ["hips"]


def test_required_chain_is_closed():
    # Required bones form a tree on their own once optional bones are skipped.
    required = set(humanoid.REQUIRED)
    for bone in humanoid.REQUIRED:
        parent = humanoid.effective_parent(bone, required)
        assert parent is None if bone == "hips" else parent in required


def test_pairs_and_mirror():
    assert len(humanoid.PAIRS) == 24
    assert len(humanoid.CENTER) == 55 - 48 == 7
    for left, right in humanoid.PAIRS:
        assert humanoid.mirror(left) == right and humanoid.mirror(right) == left
        assert humanoid.side(left) == "left" and humanoid.side(right) == "right"
        # Parents mirror too.
        parent = humanoid.PARENT[left]
        assert humanoid.PARENT[right] == (parent and humanoid.mirror(parent))
    assert humanoid.mirror("head") == "head" and humanoid.side("head") is None
    with pytest.raises(KeyError):
        humanoid.mirror("tail")


@pytest.mark.parametrize(
    ("bone", "present", "expected"),
    [
        ("head", {"hips", "spine", "neck"}, "neck"),
        ("head", {"hips", "spine"}, "spine"),
        ("leftUpperArm", {"hips", "spine", "chest"}, "chest"),
        ("leftUpperArm", {"hips", "spine", "leftShoulder"}, "leftShoulder"),
        ("hips", set(humanoid.BONES), None),
    ],
)
def test_effective_parent(bone, present, expected):
    assert humanoid.effective_parent(bone, present) == expected


def test_missing_required():
    assert humanoid.missing_required(humanoid.BONES) == ()
    assert humanoid.missing_required({"hips"})[:2] == ("spine", "head")
