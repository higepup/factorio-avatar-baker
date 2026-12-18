# SPDX-License-Identifier: GPL-3.0-or-later
"""Worker launch command, without Blender."""

import importlib
import subprocess
import sys

from conftest import PACKAGE

workers = importlib.import_module(f"{PACKAGE}.render.workers")


def test_child_command_shape():
    cmd = workers.child_command("/bin/blender", "bl_ext.user_default.x", "work.blend", [3, "a"])
    assert cmd[:3] == ["/bin/blender", "-b", "work.blend"]
    assert cmd[cmd.index("--addons") + 1] == "bl_ext.user_default.x"
    assert cmd.index("--addons") < cmd.index("--python-expr")
    assert cmd[cmd.index("--python-expr") + 1] == workers.PYTHON_EXPR
    assert cmd[cmd.index("--") :] == ["--", "bl_ext.user_default.x", "3", "a"]


def test_child_command_without_blend():
    cmd = workers.child_command("/bin/blender", "pkg")
    assert cmd[:2] == ["/bin/blender", "-b"]
    assert cmd[2] == "--addons"


def test_worker_args_ignores_blender_args():
    argv = ["blender", "-b", "x.blend", "--python-expr", "...", "--", "pkg", "1", "2"]
    assert workers.worker_args(argv) == ("pkg", ["1", "2"])


def test_python_expr_imports_package_from_argv(tmp_path):
    """The expression resolves ``<package>.render.workers`` from the argument after ``--``."""
    pkg = tmp_path / "fakepkg" / "render"
    pkg.mkdir(parents=True)
    (tmp_path / "fakepkg" / "__init__.py").write_text("")
    (pkg / "__init__.py").write_text("")
    (pkg / "workers.py").write_text("def main():\n    print('ok ' + __name__)\n")
    out = subprocess.run(
        [sys.executable, "-c", workers.PYTHON_EXPR, "--", "fakepkg"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert out.stdout.strip() == "ok fakepkg.render.workers"
