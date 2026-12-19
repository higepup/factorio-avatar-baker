# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the bundled clips file (``motion/bundled/ual_clips.blend``) from Quaternius's
Universal Animation Library (CC0, free Standard tier:
https://quaternius.com/packs/universalanimationlibrary.html).

Blender:    blender -b --factory-startup --python scripts/build_bundled_clips.py -- <pack> ...
bpy module: python scripts/build_bundled_clips.py <pack> ...

``<pack>``: the pack's FBX or glTF (``.glb``/``.gltf``) files, or folders holding them
(searched recursively). Every file is imported; the first armature found is the clips' rig
and each clip of ``motion.bundle.CLIPS`` is looked up among the imported actions by name
(``motion.bundle.match_clips``: case, ``_``, ``|`` prefixes ignored, ``_RM`` root-motion twins
never taken); a file holding a single clip goes by its file name. Missing clips are listed
with the names that were found, and nothing is written. ``--out <file>`` writes elsewhere.
Prints the file size: docs/cc0-clips.md expects well under 1 MB.

Commit the result next to ``motion/bundled/CREDITS.txt``. The extension build then ships it
and the panel shows Use Bundled Clips.
"""

import argparse
import importlib.util
import sys
import traceback
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "factorio_avatar_baker"
SUFFIXES = {".fbx", ".glb", ".gltf"}


def load_package():
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


def options(argv=None):
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    parser = argparse.ArgumentParser(prog="build_bundled_clips.py")
    parser.add_argument("pack", nargs="+", help="FBX / glTF files or folders of the pack")
    parser.add_argument("--out", default=None, help="bundle file to write")
    return parser.parse_args(argv)


def pack_files(paths):
    files = []
    for path in map(Path, paths):
        if path.is_dir():
            files.extend(sorted(p for p in path.rglob("*") if p.suffix.lower() in SUFFIXES))
        elif path.suffix.lower() in SUFFIXES:
            files.append(path)
        else:
            raise SystemExit(f"not an FBX / glTF file or a folder: {path}")
    if not files:
        raise SystemExit("no FBX / glTF files found")
    return files


def import_file(path):
    if path.suffix.lower() == ".fbx":
        result = bpy.ops.import_scene.fbx(filepath=str(path), use_anim=True)
    else:
        result = bpy.ops.import_scene.gltf(filepath=str(path))
    if "FINISHED" not in result:
        raise SystemExit(f"{path.name}: import failed")


def build(paths, out=None):
    """Import the pack and write the bundle; returns ``(path, size in bytes)``."""
    from factorio_avatar_baker.motion import bundle, bundled
    from factorio_avatar_baker.rig import bone_map

    bpy.ops.wm.read_homefile(use_empty=True)
    armature = None
    actions = {}  # name to match by → action
    for path in pack_files(paths):
        objects, before = set(bpy.data.objects), set(bpy.data.actions)
        import_file(path)
        if armature is None:
            armature = bone_map.pick_armature([o for o in bpy.data.objects if o not in objects])
        new = [a for a in bpy.data.actions if a not in before]
        # A file with one clip often names its take "Scene": go by the file name then.
        actions.update({path.stem: new[0]} if len(new) == 1 else {a.name: a for a in new})
    if armature is None:
        raise SystemExit("no armature in the pack")
    found, missing = bundle.match_clips(actions)
    if missing:
        raise SystemExit(f"clips not found: {', '.join(missing)}\n"
                         f"actions in the pack: {', '.join(sorted(actions))}")
    # Each clip must retarget: fails here, not on the user's avatar.
    for name in found.values():
        bundled.Source(armature, actions[name])
    out = Path(out) if out else bundled.BUNDLE_FILE
    size = bundled.write_bundle(out, armature, {c: actions[n] for c, n in found.items()})
    return out, size


def main():
    args = options()
    load_package()
    out, size = build(args.pack, args.out)
    print(f"wrote {out} ({size / 1024:.0f} KB)")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException:
        traceback.print_exc()
        sys.exit(1)
