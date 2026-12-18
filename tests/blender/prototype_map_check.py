# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check: the known map maps the prototype rig's mixed-case names fully (#55).

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/prototype_map_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
"""

import os
import sys
import traceback
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bone_map_check import load_package, make_armature, skin  # noqa: E402

# {humanoid bone: armature bone}, exactly as the issue lists them (case and spaces matter).
EXPECTED = {"hips": "hips", "spine": "spine", "chest": "chest", "neck": "neck", "head": "Head"}
for word, tag in (("Left", "L"), ("Right", "R")):
    side = word.lower()
    EXPECTED.update(
        {
            f"{side}UpperLeg": f"upper_leg_{tag}",
            f"{side}LowerLeg": f"lower_leg_{tag}",
            f"{side}Foot": f"foot_{tag}",
            f"{side}Toes": f"{word} Toes",
            f"{side}Shoulder": f"shoulder_{tag}",
            f"{side}UpperArm": f"upper_arm_{tag}",
            f"{side}LowerArm": f"lower_arm_{tag}",
            f"{side}Hand": f"Hand.{tag}",
            f"{side}ThumbMetacarpal": f"{word} Thumb Proximal",
            f"{side}ThumbProximal": f"{word} Thumb Intermediate",
            f"{side}ThumbDistal": f"{word} Thumb Distal",
        }
    )
    for finger in ("Index", "Middle", "Ring", "Little"):
        for part in ("Proximal", "Intermediate", "Distal"):
            EXPECTED[f"{side}{finger}{part}"] = f"{word} {finger} {part}"


def main():
    package = load_package()
    from factorio_avatar_baker.contract import humanoid
    from factorio_avatar_baker.rig import bone_map as bm

    package.register()
    bpy.ops.wm.read_homefile(use_empty=True)

    parents = {}
    for bone, name in EXPECTED.items():
        parent = humanoid.effective_parent(bone, EXPECTED)
        parents[name] = EXPECTED[parent] if parent else None
    # Bones the table doesn't know (hair, ears, tail) must not disturb the map.
    extra = {"Hair_1": "Head", "Left Ear": "Head", "Tail": "hips"}
    parents.update(extra)
    avatar = make_armature("Armature", list(EXPECTED.values()) + list(extra), parents)
    skin(avatar, "Body")

    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    assert bm.read_map(avatar) == EXPECTED, bm.read_map(avatar)
    assert bm.missing_required(avatar) == ()
    assert bm.apply_known_map(avatar) == ("prototype", EXPECTED)
    # No upperChest, eyes or jaw in this rig: every other humanoid bone is mapped.
    unmapped = set(humanoid.BONES) - set(EXPECTED)
    assert unmapped == {"upperChest", "jaw", "leftEye", "rightEye"}, unmapped

    package.unregister()
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    # os._exit: the PyPI bpy module can hang at interpreter exit.
    try:
        main()
    except BaseException:
        traceback.print_exc()
        code = 1
    else:
        code = 0
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
