# SPDX-License-Identifier: GPL-3.0-or-later
"""From a finished render to the mod folder: pack the sheets, then write the text files at
the version :func:`mod.release_version` picks. No bpy; the panel runs it in a thread.

Sheets are packed first: a partly rendered tier raises ``SheetError`` before any file of
the mod is touched, and the Lua is written only once every sheet passed ``check_sheets``.
"""

from dataclasses import dataclass, replace
from pathlib import Path

from . import mod, sheets


@dataclass(frozen=True)
class Export:
    """What :func:`export_mod` wrote."""

    mod_dir: Path
    spec: mod.ModSpec  # with the version written
    tiers: dict  # tier id → sheets.RENDERED | COPIED | STAND_IN
    previous_version: str | None  # set when the Lua changed and the version was bumped

    @property
    def bumped(self) -> bool:
        return self.previous_version is not None


def export_mod(frame_dir, mod_dir, spec: mod.ModSpec, progress=None) -> Export:
    """Pack every tier's sheets from ``frame_dir`` into ``mod_dir``'s ``graphics/`` and write
    the mod's text files. ``progress(path)`` is called per sheet packed."""
    mod_dir = Path(mod_dir)
    version, previous = mod.release_version(spec, mod_dir)
    spec = replace(spec, version=version)
    tiers = sheets.build_sheets(frame_dir, mod.sheet_dir(mod_dir), progress=progress)
    mod.write_mod(spec, mod_dir)
    return Export(mod_dir, spec, tiers, previous)
