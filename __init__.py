# SPDX-License-Identifier: GPL-3.0-or-later
"""factorio-avatar-baker: turn a humanoid avatar into a Factorio character skin mod.

Only registers and unregisters. Each submodule that defines Blender classes exposes its
own register()/unregister() and is listed in _MODULES. They need bpy, so they are
imported here only when Blender calls register(), which keeps the package importable
by plain pytest.
"""

import importlib

_MODULES = (
    "rig.props",
    "rig.operators",
    "motion.props",
    "motion.operators",
    "ui.props",
    "ui.operators",
    "ui.overlay",
    "ui.panel",
)


def _modules():
    return [importlib.import_module(f".{name}", __package__) for name in _MODULES]


def register():
    for module in _modules():
        module.register()


def unregister():
    for module in reversed(_modules()):
        module.unregister()
