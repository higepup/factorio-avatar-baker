# SPDX-License-Identifier: GPL-3.0-or-later
"""Make the repo root importable as the extension package, without Blender.

Blender imports the extension as ``bl_ext.<repo>.factorio_avatar_baker``; subpackages use
relative imports, so tests load the repo root under the manifest id instead of putting
subpackages on ``sys.path`` as top-level modules.
"""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "factorio_avatar_baker"


def _load_package():
    if PACKAGE in sys.modules:
        return sys.modules[PACKAGE]
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


_load_package()
