# SPDX-License-Identifier: GPL-3.0-or-later
"""Smoke tests that run without Blender."""

import ast
import importlib
import sys
import tomllib

import pytest
from conftest import PACKAGE, ROOT

# Packages that must import without bpy. ui is the only one allowed to need Blender at
# import time; rig, motion and render import bpy inside their modules, not at package level.
PURE_PACKAGES = ["contract", "rig", "motion", "render", "output"]


@pytest.mark.parametrize("name", PURE_PACKAGES)
def test_package_imports_without_bpy(name):
    module = importlib.import_module(f"{PACKAGE}.{name}")
    assert module.__doc__
    assert "bpy" not in sys.modules


def test_registered_modules_define_register_and_unregister():
    # The modules need bpy, so they are only parsed here; tests/blender/ registers them.
    package = importlib.import_module(PACKAGE)
    for name in package._MODULES:
        source = (ROOT / (name.replace(".", "/") + ".py")).read_text(encoding="utf-8")
        functions = {
            node.name for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)
        }
        assert {"register", "unregister"} <= functions, name


def test_manifest():
    manifest = tomllib.loads((ROOT / "blender_manifest.toml").read_text(encoding="utf-8"))
    assert manifest["id"] == PACKAGE
    assert manifest["type"] == "add-on"
    assert manifest["blender_version_min"] == "4.5.0"
    assert manifest["license"] == ["SPDX:GPL-3.0-or-later"]
    assert set(manifest["permissions"]) == {"files"}
    assert "wheels" not in manifest
    tagline = manifest["tagline"]
    assert len(tagline) <= 64 and tagline[-1].isalnum()
