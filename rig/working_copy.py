# SPDX-License-Identifier: GPL-3.0-or-later
"""The "Make Factorio copy" working copy.

The tool only ever works in a separate .blend next to the avatar's own file, so the
original is never written. The copy is made with ``save_as_mainfile``, which writes the
new file and switches the session to it; nothing is written to the original's path.

A copy is recognised by a marker stored in the file (a custom property on every scene),
not by its name: a user's own file that happens to end in ``_factorio`` must never be
treated as disposable. The naming helpers here are pure Python; only
:func:`make_working_copy` needs Blender, and it imports ``bpy`` itself.
"""

import os
from collections.abc import Callable
from pathlib import Path

COPY_SUFFIX = "_factorio"
"""Added to the original file name: ``avatar.blend`` → ``avatar_factorio.blend``."""

MARKER = "factorio_avatar_baker_copy_of"
"""Scene custom property that marks a working copy; its value is the original's file name."""


class WorkingCopyError(Exception):
    """The working copy can't be made; the message is meant for the user."""


def copy_path_candidates(original: Path):
    """Yield the paths a copy of ``original`` may take, in order of preference.

    ``avatar.blend`` → ``avatar_factorio.blend``, ``avatar_factorio_2.blend``, ...
    The copy always sits in the original's folder, so relative texture paths still resolve.
    """
    original = Path(original)
    stem = original.stem + COPY_SUFFIX
    yield original.with_name(f"{stem}.blend")
    number = 2
    while True:
        yield original.with_name(f"{stem}_{number}.blend")
        number += 1


def free_copy_path(original: Path, exists: Callable[[Path], bool] = os.path.exists) -> Path:
    """The first candidate copy path that doesn't exist yet. Existing files are never replaced."""
    for candidate in copy_path_candidates(original):
        if not exists(candidate):
            return candidate
    raise AssertionError("unreachable")  # pragma: no cover


def copy_of(scenes) -> str | None:
    """The original's file name if ``scenes`` (``bpy.data.scenes``) carry the copy marker."""
    for scene in scenes:
        value = scene.get(MARKER)
        if value:
            return str(value)
    return None


def make_working_copy() -> tuple[Path, bool]:
    """Save the open file as a working copy next to it and switch to that copy.

    Returns ``(path of the working copy, created)``. If the open file already is a working
    copy, nothing is saved and ``created`` is False. Unsaved changes in the open file go
    into the copy; the original file on disk is left as it is.
    """
    import bpy

    current = bpy.data.filepath
    if not current:
        raise WorkingCopyError("Save the avatar as a .blend file first")
    if copy_of(bpy.data.scenes):
        return Path(current), False

    original = Path(current)
    target = free_copy_path(original)
    marked = [scene for scene in bpy.data.scenes if MARKER not in scene]
    for scene in marked:
        scene[MARKER] = original.name
    try:
        result = bpy.ops.wm.save_as_mainfile(
            filepath=str(target), check_existing=False, copy=False
        )
    except RuntimeError as error:
        _unmark(marked)
        raise WorkingCopyError(f"Could not save {target.name}: {error}") from error
    if "FINISHED" not in result or Path(bpy.data.filepath) != target:
        _unmark(marked)
        raise WorkingCopyError(f"Could not save {target.name}")
    return target, True


def _unmark(scenes):
    for scene in scenes:
        if MARKER in scene:
            del scene[MARKER]
