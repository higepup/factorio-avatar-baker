# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for "Make Factorio copy" (rig/working_copy.py).

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/working_copy_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
Files go to $FAB_TEST_DIR, or a new temp folder.
"""

import hashlib
import importlib.util
import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "factorio_avatar_baker"


def load_package():
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


def fingerprint(path):
    data = path.read_bytes()
    return path.stat().st_mtime_ns, hashlib.sha256(data).hexdigest()


def make_copy():
    return bpy.ops.factorio_avatar_baker.make_factorio_copy()


def blend_files(folder):
    # *.blend only: the test's own save of the copy leaves an avatar_factorio.blend1 backup.
    return sorted(path.name for path in folder.glob("*.blend"))


def main():
    package = load_package()
    from factorio_avatar_baker.rig.working_copy import MARKER

    package.register()
    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_copy_"))
    folder.mkdir(parents=True, exist_ok=True)
    original = folder / "avatar.blend"
    copy = folder / "avatar_factorio.blend"

    # An unsaved file has no "next to the original": refuse, write nothing.
    bpy.ops.wm.read_homefile(use_empty=True)
    try:
        make_copy()
    except RuntimeError as error:
        assert "Save the avatar" in str(error), error
    else:
        raise AssertionError("copy of an unsaved file should be refused")
    assert blend_files(folder) == []

    # The original, saved once by the test itself.
    bpy.ops.mesh.primitive_cube_add()
    bpy.context.object.name = "Avatar"
    bpy.ops.wm.save_as_mainfile(filepath=str(original))
    before = fingerprint(original)
    # An unsaved change in the original goes into the copy, not into the original.
    bpy.ops.mesh.primitive_uv_sphere_add()
    bpy.context.object.name = "Unsaved"

    assert make_copy() == {"FINISHED"}
    assert Path(bpy.data.filepath) == copy, bpy.data.filepath
    assert fingerprint(original) == before, "original was written"
    assert not (folder / "avatar.blend1").exists()
    assert bpy.context.scene[MARKER] == "avatar.blend"
    assert blend_files(folder) == ["avatar.blend", "avatar_factorio.blend"]

    # Running it on the copy doesn't make a copy of the copy.
    assert make_copy() == {"FINISHED"}
    assert Path(bpy.data.filepath) == copy
    assert blend_files(folder) == ["avatar.blend", "avatar_factorio.blend"]

    # Still a copy after reopening it from disk: the marker is saved in the file.
    bpy.ops.wm.save_mainfile()
    bpy.ops.wm.open_mainfile(filepath=str(copy))
    assert "Unsaved" in bpy.data.objects
    assert make_copy() == {"FINISHED"}
    assert Path(bpy.data.filepath) == copy
    assert fingerprint(original) == before

    # Back in the original: the marker never reached it, and an existing copy is not
    # overwritten; the next free name is used.
    copy_before = fingerprint(copy)
    bpy.ops.wm.open_mainfile(filepath=str(original))
    assert "Unsaved" not in bpy.data.objects
    assert MARKER not in bpy.context.scene
    assert make_copy() == {"FINISHED"}
    assert Path(bpy.data.filepath) == folder / "avatar_factorio_2.blend"
    assert fingerprint(copy) == copy_before
    assert fingerprint(original) == before
    assert blend_files(folder) == [
        "avatar.blend",
        "avatar_factorio.blend",
        "avatar_factorio_2.blend",
    ]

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
