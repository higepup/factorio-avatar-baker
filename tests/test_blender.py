# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the headless Blender checks in tests/blender/ when a Blender is available.

Set ``BLENDER`` to a Blender executable (or put ``blender`` on PATH) to run them, or set
``BPY_PYTHON`` to a Python that can ``import bpy`` (the ``bpy`` module from PyPI). Without
either, these tests are skipped so ``python -m pytest tests`` works without Blender.
A script that lacks something else it needs (e.g. ``VRM_ADDON_DIR`` for the VRM add-on)
prints a line starting with ``SKIPPED:`` and exits 0; the test is then skipped too.
"""

import os
import shutil
import subprocess

import pytest
from conftest import ROOT

SCRIPTS = sorted((ROOT / "tests" / "blender").glob("*_check.py"))


def _command(script):
    blender = os.environ.get("BLENDER") or shutil.which("blender")
    if blender:
        return [blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python", script]
    python = os.environ.get("BPY_PYTHON")
    if python:
        return [python, script]
    return None


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda path: path.stem)
def test_headless_blender(script, tmp_path):
    command = _command(str(script))
    if command is None:
        pytest.skip("no Blender: set BLENDER or BPY_PYTHON")
    env = dict(os.environ, HOME=str(tmp_path / "home"), FAB_TEST_DIR=str(tmp_path / "work"))
    result = subprocess.run(command, capture_output=True, text=True, env=env, timeout=600)
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-4000:]
    skipped = [line for line in result.stdout.splitlines() if line.startswith("SKIPPED:")]
    if skipped:
        pytest.skip(skipped[0].removeprefix("SKIPPED:").strip())
    assert "ALL CHECKS PASSED" in result.stdout
