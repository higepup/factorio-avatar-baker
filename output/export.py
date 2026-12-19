# SPDX-License-Identifier: GPL-3.0-or-later
"""From a finished render to the mod folder: pack the sheets, then write the text files at
the version :func:`mod.release_version` picks, and from the written folder to a zip
(:func:`export_zip`). No bpy; the panel runs packing in a thread.

Sheets are packed first: a partly rendered tier raises ``SheetError`` before any file of
the mod is touched, and the Lua is written only once every sheet passed ``check_sheets``.
"""

import os
import zipfile
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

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
    the mod's text files. ``progress(path)`` is called per sheet packed. The frames must be
    rendered at ``spec.resolution``."""
    mod_dir = Path(mod_dir)
    version, previous = mod.release_version(spec, mod_dir)
    spec = replace(spec, version=version)
    tiers = sheets.build_sheets(frame_dir, mod.sheet_dir(mod_dir), progress=progress,
                                resolution=spec.resolution)
    mod.write_mod(spec, mod_dir)
    return Export(mod_dir, spec, tiers, previous)


# --- zip -----------------------------------------------------------------------------------

#: Every entry's timestamp: the earliest a zip can hold, so the bytes never depend on when or
#: where the files were written.
ZIP_DATE = (1980, 1, 1, 0, 0, 0)
#: Unix permissions in every entry (``create_system`` 3 = Unix on every platform).
_FILE_ATTR = (0o100644 << 16)
_DIR_ATTR = (0o040755 << 16) | 0x10  # 0x10: MS-DOS directory flag
#: Files that are already compressed: stored, not deflated again.
_STORED_SUFFIXES = frozenset({".png"})
_DEFLATE_LEVEL = 6
#: Left out of the zip: atomic-write leftovers, zips, hidden files (``.git``, ``.DS_Store``).
_SKIPPED_SUFFIXES = frozenset({".tmp", ".zip"})


@dataclass(frozen=True)
class ZipExport:
    """What :func:`export_zip` wrote."""

    zip_path: Path
    folder: str  # ``<name>_<version>``, the one top-level folder in the zip
    names: tuple  # every entry name, in zip order


def _skipped(name: str) -> bool:
    return name.startswith(".") or Path(name).suffix.lower() in _SKIPPED_SUFFIXES


def zip_entries(mod_dir) -> list:
    """``(relative PurePosixPath, is_dir)`` of everything the zip holds, sorted by path parts
    (a folder before its contents). Hidden names, ``*.tmp``, ``*.zip`` and symlinks are left
    out."""
    mod_dir = Path(mod_dir)
    entries = []
    for root, dirs, files in os.walk(mod_dir):
        root_path = Path(root)
        dirs[:] = [d for d in dirs
                   if not d.startswith(".") and not (root_path / d).is_symlink()]
        rel_root = PurePosixPath(*root_path.relative_to(mod_dir).parts)
        for d in dirs:
            entries.append((rel_root / d, True))
        for f in files:
            path = root_path / f
            if not _skipped(f) and path.is_file() and not path.is_symlink():
                entries.append((rel_root / f, False))
    entries.sort(key=lambda entry: entry[0].parts)
    return entries


def _zip_info(name: str, is_dir: bool) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
    info.create_system = 3
    if is_dir:
        info.external_attr = _DIR_ATTR
        info.compress_type = zipfile.ZIP_STORED
    else:
        info.external_attr = _FILE_ATTR
        stored = PurePosixPath(name).suffix.lower() in _STORED_SUFFIXES
        info.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
    return info


def export_zip(mod_dir, zip_path, name: str | None = None) -> ZipExport:
    """Zip the written mod folder ``mod_dir`` into ``zip_path``.

    Inside, one folder ``<name>_<version>`` (from the folder's ``info.json``) holds the mod,
    as Factorio expects of a zipped mod. Entry names use ``/`` on every platform. The bytes
    depend only on the files: fixed timestamps, permissions and order, so the same mod
    gives a byte-identical zip (with the same zlib). Written to a temporary file and moved
    into place. ``name``, if given, must match ``info.json`` (``mod.ModError`` otherwise).
    """
    mod_dir = Path(mod_dir).resolve()
    zip_path = Path(zip_path).resolve()
    folder = mod.written_folder_name(mod_dir, name)
    if zip_path.is_relative_to(mod_dir):
        raise mod.ModError(f"The zip can't go inside the mod folder {mod_dir}")
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    top = PurePosixPath(folder)
    names = []
    tmp = zip_path.with_name(zip_path.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp, "w") as archive:
            archive.writestr(_zip_info(f"{top}/", True), b"")
            names.append(f"{top}/")
            for rel, is_dir in zip_entries(mod_dir):
                entry = f"{top / rel}/" if is_dir else str(top / rel)
                if is_dir:
                    archive.writestr(_zip_info(entry, True), b"")
                else:
                    archive.writestr(_zip_info(entry, False), (mod_dir / rel).read_bytes(),
                                     compresslevel=_DEFLATE_LEVEL)
                names.append(entry)
        os.replace(tmp, zip_path)
    finally:
        tmp.unlink(missing_ok=True)
    return ZipExport(zip_path, folder, tuple(names))
