# SPDX-License-Identifier: GPL-3.0-or-later
"""The render copy: a stripped copy of the setup file that the background workers open.

The user's setup file (the working copy they edit) is never changed. When a render starts,
a child Blender (the copy maker) opens the saved setup file, deletes every object no tier
look shows (hidden LOD meshes, duplicate armatures and the meshes they deform), purges the
data nothing uses any more and saves the result as ``render-copy.blend`` in the frame
folder. The workers open that smaller file. See docs/render-copy.md and decision 0030.

Kept: the outfit objects some tier's look shows (with no look saved, those not hidden from
renders), the mapped armature, the extension's own objects (``fab_own``), lights and light
probes, the scene camera, the objects of background-set scenes, and every object any of
those reaches (parent, modifier and constraint targets, objects a material or node group
points at, instanced collections). Everything else is deleted.

The copy is reused while its key matches: a hash of every unit's source token
(``render/fingerprint.py``), so it is made again exactly when a frame would change.

The pure helpers need no bpy; the functions that change data import it inside.
"""

import hashlib
import json
import os
from pathlib import Path

from ..contract.animations import TIERS
from . import look

#: The copy and its state file, in the frame folder.
COPY_FILE = "render-copy.blend"
COPY_TMP = "render-copy.tmp.blend"
STATE_FILE = "render-copy.json"
LOG_FILE = "render-copy.log"

#: Bump when what is kept changes, so an old copy isn't reused.
COPY_VERSION = 1

#: Object types kept as they are: they can light the image without being an outfit.
LIGHT_TYPES = frozenset({"LIGHT", "LIGHT_PROBE", "LIGHTPROBE"})

#: ID types a reference is not followed into: a driver reading a scene property doesn't need
#: every object of that scene.
_NOT_FOLLOWED = ("Scene", "WindowManager", "WorkSpace", "Screen")


# --- pure -----------------------------------------------------------------------------------


def copy_path(frame_dir) -> Path:
    return Path(frame_dir) / COPY_FILE


def state_path(frame_dir) -> Path:
    return Path(frame_dir) / STATE_FILE


def log_path(frame_dir) -> Path:
    return Path(frame_dir) / LOG_FILE


def copy_key(tokens, scene_name) -> str:
    """Key of a render copy: the copy format, the scene rendered and every unit's source
    token. ``tokens`` is a string or an iterable of tokens (order doesn't matter)."""
    tokens = [tokens] if isinstance(tokens, str) else sorted(set(tokens))
    data = [COPY_VERSION, scene_name, tokens]
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()[:20]


def shown_names(store, hidden_from_render) -> set:
    """Outfit objects (by full name) that some tier renders.

    ``store`` is the decoded outfit store (``look.load``), ``hidden_from_render`` maps each
    outfit object to its ``hide_render``. A tier renders its look's visible objects, else No
    armor's; with no look saved at all, the objects as they are (not hidden from renders),
    as ``look.apply`` leaves them.
    """
    looks = [look.resolve(store, t.id) for t in TIERS]
    if all(found is None for found in looks):
        return {name for name, hidden in hidden_from_render.items() if not hidden}
    shown = set()
    for found in looks:
        if found is not None:
            shown.update(found["visible"])
    return shown & set(hidden_from_render)


# --- Blender ----------------------------------------------------------------------------------


def _scene_chain(scene):
    """The scene and its background sets (their objects render too)."""
    chain, seen = [], set()
    while scene is not None and scene.name not in seen:
        seen.add(scene.name)
        chain.append(scene)
        scene = scene.background_set
    return chain


def seed_objects(scene) -> set:
    """Objects the render shows or needs directly (before following references)."""
    from . import scene as render_scene

    outfits = look.outfit_objects(scene)
    try:
        store = look.load(scene)
    except ValueError:
        store = None  # unreadable looks: keep every outfit object
    if store is None:
        seeds = set(outfits.values())
    else:
        shown = shown_names(store, {n: o.hide_render for n, o in outfits.items()})
        seeds = {outfits[name] for name in shown}
    armature = render_scene.armature_of(scene)
    if armature is not None:
        seeds.add(armature)
    if scene.camera is not None:
        seeds.add(scene.camera)
    for obj in scene.objects:
        if look.OWN_OBJECT_KEY in obj or obj.type in LIGHT_TYPES:
            seeds.add(obj)
    for background in _scene_chain(scene)[1:]:
        seeds.update(background.objects)
    return seeds


def keep_objects(scene) -> set:
    """Every object the render needs: the seeds and every object they reach through ID
    references (``bpy.data.user_map``), not through scenes."""
    import bpy

    uses = {}
    for used, users in bpy.data.user_map().items():
        for user in users:
            uses.setdefault(user, set()).add(used)
    keep = set()
    todo = list(seed_objects(scene))
    reached = set(todo)
    while todo:
        block = todo.pop()
        if isinstance(block, bpy.types.Object):
            keep.add(block)
        for used in uses.get(block, ()):
            if used in reached or type(used).__name__ in _NOT_FOLLOWED:
                continue
            reached.add(used)
            todo.append(used)
    return keep


def _no_beat():
    pass


def strip(scene, beat=_no_beat) -> list:
    """Delete every object the render of ``scene`` doesn't need, then purge the data nothing
    uses any more. Returns the deleted objects' names. Changes the open file: only the copy
    maker calls it, on the copy. ``beat()`` is called between the steps (heartbeat)."""
    import bpy

    keep = keep_objects(scene)
    beat()
    victims = [obj for obj in bpy.data.objects if obj not in keep]
    names = sorted(obj.name_full for obj in victims)
    if victims:
        bpy.data.batch_remove(victims)
        beat()
    bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
    beat()
    return names


def save_copy(path) -> None:
    """Save the open data as ``path`` without making it the open file. Written to a temporary
    name next to it, then renamed; relative paths (textures) are remapped to the new place."""
    import bpy

    path = Path(path)
    tmp = path.with_name(COPY_TMP)
    tmp.unlink(missing_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp), copy=True, relative_remap=True)
    os.replace(tmp, path)


def make(scene, path, beat=None) -> dict:
    """Strip the open file's data for ``scene`` and save it as the render copy ``path``.
    ``beat()``, if given, is called between the steps (the copy maker's heartbeat)."""
    beat = beat or _no_beat
    removed = strip(scene, beat)
    save_copy(path)
    beat()
    return {"removed": removed, "size": Path(path).stat().st_size}
