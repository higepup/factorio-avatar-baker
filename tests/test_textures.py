# SPDX-License-Identifier: GPL-3.0-or-later
"""Texture matching by name (rig/textures.py), without Blender."""

from pathlib import Path

from factorio_avatar_baker.rig import textures as tx

FOLDER = Path("/textures")


def index(*names):
    return tx.TextureIndex(FOLDER / name for name in names)


def test_file_name_splits_windows_and_blender_paths():
    assert tx.file_name("C:\\Avatar\\Textures\\Body.png") == "Body.png"
    assert tx.file_name("//textures/Hair.TGA") == "Hair.TGA"
    assert tx.file_name("Face.png") == "Face.png"


def test_material_key_drops_duplicate_suffix_separators_and_case():
    assert tx.material_key("Body.001") == "body"
    assert tx.material_key("Hair_Front") == "hairfront"
    assert tx.material_key("v1.2") == "v12"


def test_scan_finds_images_in_subfolders_only(tmp_path):
    (tmp_path / "sub").mkdir()
    for name in ("a.png", "sub/b.TGA", "notes.txt", "sub/c.blend"):
        (tmp_path / name).write_bytes(b"")
    found = tx.TextureIndex.scan(tmp_path)
    assert sorted(path.name for path in found.paths) == ["a.png", "b.TGA"]


def test_exact_file_name_first_ignoring_case():
    match = tx.match_texture(index("body.PNG", "Body.tga"), "C:\\x\\Body.png", "Skin")
    assert match.path == FOLDER / "body.PNG"
    assert match.by == "file name"


def test_same_stem_with_another_extension():
    match = tx.match_texture(index("Hair_Col.png"), "//old/hair_col.TGA", "Hair")
    assert match.path == FOLDER / "Hair_Col.png"
    assert match.by == "file stem"


def test_material_name_then_base_colour_suffix():
    assert tx.match_texture(index("Face.png", "Face_normal.png"), None, "Face").by == (
        "material name"
    )
    match = tx.match_texture(index("Face_BaseColor.png", "Face_Normal.png"), None, "Face.001")
    assert match.path == FOLDER / "Face_BaseColor.png"
    assert match.by == "material name + suffix"


def test_no_very_short_suffixes():
    # With separators dropped, d/col/tex would turn other names into this material's.
    for name in ("Body_D.png", "Body_col.png", "Body_tex.png", "Head.png"):
        match = tx.match_texture(index(name), None, "Body" if name != "Head.png" else "Hea")
        assert match.path is None, name
    assert tx.match_texture(index("Body_Color.png"), None, "Body").path is not None


def test_a_tie_is_reported_not_guessed():
    match = tx.match_texture(index("a/Eyes.png", "b/Eyes.png"), "Eyes.png", "Eyes")
    assert match.path is None
    assert match.by == "file name"
    assert len(match.ties) == 2
    assert "2 files match by file name" in match.reason
    # A tie in one step doesn't fall through to the next.
    match = tx.match_texture(index("Eyes_albedo.png", "Eyes_diffuse.png"), None, "Eyes")
    assert match.path is None and match.by == "material name + suffix"


def test_no_similar_name_matching():
    match = tx.match_texture(
        index("Body_v2.png", "Bod.png", "Cloth_normal.png"), "Body.png", "Cloth"
    )
    assert match.path is None
    assert match.reason == "no file with a matching name"


def test_summary_lists_unmatched_materials():
    report = tx.TextureReport(
        linked={"Body": [FOLDER / "Body.png"]}, unmatched={"Cloth": "no file with a matching name"}
    )
    assert (
        report.summary() == "Linked 1 texture(s); not linked: Cloth: no file with a matching name"
    )
