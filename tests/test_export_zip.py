# SPDX-License-Identifier: GPL-3.0-or-later
"""Zipping the written mod folder (output/export.py ``export_zip``): one ``<name>_<version>``
folder inside, forward-slash names, byte-identical zips for the same mod."""

import importlib
import os
import zipfile
from dataclasses import replace

import pytest
from conftest import PACKAGE

mod = importlib.import_module(f"{PACKAGE}.output.mod")
export = importlib.import_module(f"{PACKAGE}.output.export")

SPEC = mod.ModSpec(name="nova-character", skin_id="nova", title="Nova", character_name="Nova",
                   version="1.4.2")
FOLDER = "nova-character_1.4.2"


def _write(mod_dir):
    mod.write_mod(SPEC, mod_dir)
    sheet = mod.sheet_dir(mod_dir) / "light" / "idle-main.png"
    sheet.parent.mkdir(parents=True)
    sheet.write_bytes(b"\x89PNG not really")
    return mod_dir


def test_folder_and_forward_slash_paths(tmp_path):
    mod_dir = _write(tmp_path / "out" / "nova-character")
    (mod_dir / "data.lua.tmp").write_text("half written", encoding="utf-8")
    (mod_dir / ".DS_Store").write_bytes(b"x")
    result = export.export_zip(mod_dir, tmp_path / "nova.zip", name="nova-character")

    assert result.folder == FOLDER
    with zipfile.ZipFile(result.zip_path) as archive:
        names = archive.namelist()
        assert names == list(result.names)
        assert all("\\" not in n for n in names)
        assert {n.split("/")[0] for n in names} == {FOLDER}
        assert names[0] == f"{FOLDER}/"
        files = {n.removeprefix(f"{FOLDER}/") for n in names if not n.endswith("/")}
        expected = {str(rel) for rel in mod.text_files(SPEC)} | {
            str(mod.ICON_PATH), "graphics/light/idle-main.png"}
        assert files == expected
        assert {n for n in names if n.endswith("/")} >= {
            f"{FOLDER}/graphics/", f"{FOLDER}/graphics/light/", f"{FOLDER}/locale/en/"}
        for rel in expected:
            assert archive.read(f"{FOLDER}/{rel}") == (mod_dir / rel).read_bytes()
        info = archive.getinfo(f"{FOLDER}/info.json")
        assert info.date_time == export.ZIP_DATE
        assert info.compress_type == zipfile.ZIP_DEFLATED
        assert archive.getinfo(f"{FOLDER}/graphics/icon.png").compress_type == zipfile.ZIP_STORED
        assert archive.testzip() is None
    # A folder comes before what it holds.
    for index, name in enumerate(names):
        parent = name.rstrip("/").rpartition("/")[0] + "/"
        if parent != "/":
            assert names.index(parent) < index


def test_same_mod_same_bytes(tmp_path):
    first = _write(tmp_path / "a" / "nova-character")
    second = _write(tmp_path / "b" / "nova-character")
    os.utime(second / "info.json", (0, 0))
    os.chmod(second / "data.lua", 0o600)
    a = export.export_zip(first, tmp_path / "a.zip").zip_path.read_bytes()
    b = export.export_zip(second, tmp_path / "b.zip").zip_path.read_bytes()
    assert a == b
    assert export.export_zip(first, tmp_path / "a.zip").zip_path.read_bytes() == a
    assert not list(tmp_path.glob("*.tmp"))


def test_version_comes_from_written_folder(tmp_path):
    mod_dir = tmp_path / "nova-character"
    mod.write_mod(replace(SPEC, version="2.0.0"), mod_dir)
    result = export.export_zip(mod_dir, tmp_path / "x.zip")
    assert result.folder == "nova-character_2.0.0"


def test_refuses_unwritten_or_foreign_folder(tmp_path):
    with pytest.raises(mod.ModError, match="write the mod first"):
        export.export_zip(tmp_path / "missing", tmp_path / "x.zip")
    mod_dir = _write(tmp_path / "nova-character")
    with pytest.raises(mod.ModError, match="not 'other-mod'"):
        export.export_zip(mod_dir, tmp_path / "x.zip", name="other-mod")
    with pytest.raises(mod.ModError, match="inside the mod folder"):
        export.export_zip(mod_dir, mod_dir / "nova.zip")
    (mod_dir / "info.json").write_text('{"name": "nova-character", "version": "x"}',
                                       encoding="utf-8")
    with pytest.raises(mod.ModError, match="version"):
        export.export_zip(mod_dir, tmp_path / "x.zip")
    assert not (tmp_path / "x.zip").exists()
