# SPDX-License-Identifier: GPL-3.0-or-later
"""factorio-avatar-baker: turn a humanoid avatar into a Factorio character skin mod.

Only registers and unregisters. Each submodule that defines Blender classes exposes its
own register()/unregister() and is listed in _MODULES once it exists.
"""

_MODULES = ()


def register():
    for module in _MODULES:
        module.register()


def unregister():
    for module in reversed(_MODULES):
        module.unregister()
