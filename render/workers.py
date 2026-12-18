# SPDX-License-Identifier: GPL-3.0-or-later
"""Background render workers: child Blender processes started by the UI.

Only the launch is implemented so far: ``child_command`` builds the command line and
``main`` is the child's entry point. It renders nothing yet; it reports that the
extension package imported in the child and exits.

The child is started with ``--python-expr`` rather than ``--python <file>`` so that the
package is imported as a package and relative imports work. The package name
(``__package__`` of the extension, e.g. ``bl_ext.user_default.factorio_avatar_baker``) is
passed after ``--``, so nothing here hard-codes ``bl_ext.*``.
"""

import json
import sys

# First output line of a worker that started; the parent looks for it.
READY_PREFIX = "FAB_WORKER_READY "

PYTHON_EXPR = (
    "import importlib, sys; "
    "importlib.import_module(sys.argv[sys.argv.index('--') + 1] + '.render.workers').main()"
)


def child_command(binary, package, blend=None, args=()):
    """Command line for one worker: ``[binary, "-b", blend, ..., "--", package, *args]``.

    ``binary`` is ``bpy.app.binary_path``, ``package`` the extension's root package name.
    The package imports without ``--addons``; it is passed so the extension is also
    registered when it is not enabled in the saved preferences. No ``--factory-startup``:
    the child keeps the user's preferences (Cycles GPU device). See docs/blender-platform.md.
    """
    command = [binary, "-b"]
    if blend is not None:
        command.append(blend)
    command += ["--addons", package, "--python-exit-code", "1"]
    command += ["--python-expr", PYTHON_EXPR, "--", package]
    command += [str(arg) for arg in args]
    return command


def worker_args(argv=None):
    """Arguments after ``--``: the package name, then the worker's own arguments."""
    argv = sys.argv if argv is None else argv
    rest = argv[argv.index("--") + 1 :]
    return rest[0], rest[1:]


def main(argv=None):
    """Child entry point. Prints one ready line as JSON and returns."""
    import addon_utils
    import bpy

    package, args = worker_args(argv)
    info = {
        "package": package,
        "module": __name__,
        "blender": bpy.app.version_string,
        "python": sys.version.split()[0],
        "background": bpy.app.background,
        "registered": addon_utils.check(package)[1],
        "in_preferences": package in bpy.context.preferences.addons,
        "args": args,
    }
    print(READY_PREFIX + json.dumps(info), flush=True)
