# SPDX-License-Identifier: GPL-3.0-or-later
"""Fingerprint parts that run without Blender: path strings are hashed in one spelling.

The whole token (needs bpy) is checked in tests/blender/fingerprint_check.py."""

import importlib

import pytest
from conftest import PACKAGE

fingerprint = importlib.import_module(f"{PACKAGE}.render.fingerprint")


@pytest.mark.parametrize("windows", [False, True])
@pytest.mark.parametrize("spelling", [
    "//textures\\skin.png",
    "//textures//skin.png",
    "//\\textures\\skin.png",
    "///textures/skin.png",
    "//./textures/skin.png",
    "//textures/./skin.png",
    "//other/../textures/skin.png",
])
def test_relative_spellings_are_one_path(spelling, windows):
    assert fingerprint.normalise_path(spelling, windows) == \
        fingerprint.normalise_path("//textures/skin.png", windows)


def test_normalise_path_keeps_what_differs():
    norm = fingerprint.normalise_path
    assert norm("//textures/skin.png", False) == "//textures/skin.png"
    assert norm("//../shared/skin.png", False) == "//../shared/skin.png"
    assert norm("//textures/skin.png", False) != norm("textures/skin.png", False)
    assert norm("//a.png", False) != norm("//b.png", False)
    assert norm("", False) == ""
    assert norm("//", False) == "//"
    # Case counts on Linux and macOS file systems that tell it apart, not on Windows.
    assert norm("//Textures/Skin.PNG", False) != norm("//textures/skin.png", False)
    assert norm("//Textures\\Skin.PNG", True) == norm("//textures/skin.png", True)
    assert norm("C:\\Avatars\\Skin.png", True) == norm("c:/avatars/skin.png", True)
    # UNC paths keep their two leading slashes.
    assert norm("\\\\server\\share\\skin.png", False) == "//server/share/skin.png"


# --- the walk: a path property hashed as normalise_path gives it ---------------------------


class _Prop:
    def __init__(self, identifier, type_, subtype="NONE"):
        self.identifier, self.type, self.subtype = identifier, type_, subtype


class _Rna:
    identifier = "Image"
    base = None
    properties = [_Prop("name", "STRING"), _Prop("filepath", "STRING", "FILE_PATH"),
                  _Prop("filepath_raw", "STRING", "FILE_PATH"), _Prop("alpha", "FLOAT")]


class _Image:
    bl_rna = _Rna()

    def __init__(self, path, name="Skin"):
        self.name, self.filepath, self.filepath_raw, self.alpha = name, path, path, 1.0

    def as_pointer(self):
        return id(self)


class _Context:
    def skip_for(self, struct, types):
        return set()


def _walk(struct):
    walker = fingerprint.Walker(_Context())
    walker.visited = set()
    out = []
    walker.walk(struct, struct, out, 0)
    return out


def test_slash_and_backslash_forms_give_the_same_walk():
    forward = _walk(_Image("//textures/skin.png"))
    assert forward == _walk(_Image("//textures\\skin.png"))
    assert forward == _walk(_Image("//textures\\./skin.png"))
    assert forward != _walk(_Image("//textures/face.png"))
    # Only path properties are normalised: a name keeps its backslash.
    assert _walk(_Image("//a.png", "x\\y")) != _walk(_Image("//a.png", "x/y"))
