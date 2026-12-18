# SPDX-License-Identifier: GPL-3.0-or-later
"""Child worker for workers_check.py: the extension isn't installed in tests, so this loads
the repo as the package, registers it and calls ``render.workers.main``, the entry point
``PYTHON_EXPR`` calls in a real child.

Blender: blender -b <blend> --python workers_child.py -- <package> <job.json> <index>
bpy module: python workers_child.py <blend> -- <package> <job.json> <index>
"""

import importlib.util
import os
import sys
import traceback
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "factorio_avatar_baker"


def main():
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)])
    package = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = package
    spec.loader.exec_module(package)
    package.register()
    dash = sys.argv.index("--")
    if dash > 1 and sys.argv[dash - 1].endswith(".blend") and not bpy.data.filepath:
        bpy.ops.wm.open_mainfile(filepath=sys.argv[dash - 1])
    from factorio_avatar_baker.render import workers

    workers.main(sys.argv)


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)
    sys.stdout.flush()
    os._exit(0)
