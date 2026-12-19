# SPDX-License-Identifier: GPL-3.0-or-later
"""The bundled CC0 clips → actions on the avatar's mapped armature. Only Blender imports
this module (it needs bpy and mathutils).

The bundle (``motion/bundled/ual_clips.blend``) holds one source armature (the clips' rig,
no mesh) and one action per clip of :data:`.bundle.CLIPS`, each marked with
:data:`BUNDLE_CLIP_KEY`. :func:`write_bundle` makes it (``scripts/build_bundled_clips.py``
calls it on the imported pack); :func:`use_bundled_clips` appends it, retargets each
:data:`.bundle.RECIPES` entry onto the avatar the way Import Clips does
(:class:`.retarget.Source`, :meth:`.actions.Rig.bases_world`), with the upper-body or arm
layer and the hover's slice of :mod:`.bundle`, picks the actions for the animations that
have no clip of the user's own, and removes what it appended.
"""

from pathlib import Path

import bpy

from . import bundle
from .actions import Rig, curves_from_bases, write_curves
from .props import SCENE_ACTIONS
from .retarget import ClipError, Source, _clear, remove_travel

#: The bundle file; absent in a build made without it (the panel then says so).
BUNDLE_DIR = Path(__file__).resolve().parent / "bundled"
BUNDLE_FILE = BUNDLE_DIR / "ual_clips.blend"

#: Custom property on a bundle action: the clip it is (``bundle.CLIPS``).
BUNDLE_CLIP_KEY = "fab_bundle_clip"
#: Custom property on an action made from the bundle: the Factorio animation it plays.
BUNDLED_KEY = "fab_bundled"
#: Custom property on an action made from the bundle: the armature data it was made for.
BUNDLED_ARMATURE = "fab_armature"


class BundleError(ValueError):
    """The bundle is missing or doesn't hold what it should."""


def bundle_path() -> Path:
    return BUNDLE_FILE


def available() -> bool:
    """True when the extension ships the bundle file."""
    return bundle_path().is_file()


def bundled_action_name(armature, animation):
    return f"UAL {animation} ({armature.name})"


def find_bundled_action(armature, animation):
    for action in bpy.data.actions:
        if (action.get(BUNDLED_KEY) == animation
                and action.get(BUNDLED_ARMATURE) == armature.data.name):
            return action
    return None


def is_bundled(action) -> bool:
    return action is not None and action.get(BUNDLED_KEY) is not None


# --- the layer ------------------------------------------------------------------------------


def layered(base_world, upper_world, mask):
    """``base_world`` with the bones of ``mask`` (``bundle.UPPER_BODY`` / ``ARMS``) from
    ``upper_world``, kept relative to the bone the mask hangs from: the upper clip's arms
    on the base clip's chest. Both are ``{humanoid bone: world rotation}``."""
    anchor = bundle.mask_anchor(mask)
    turn = base_world[anchor] @ upper_world[anchor].inverted()
    world = dict(base_world)
    for bone in bundle.mask_bones(mask):
        world[bone] = turn @ upper_world[bone]
    return world


def keyed_bases(recipe, sources, rig, own_pose):
    """``[(action frame, {target bone: matrix_basis})]`` of ``recipe`` on ``rig``."""
    base = sources[recipe.base]
    plan = bundle.sample_plan(recipe, base.times)
    upper_world = None
    if recipe.upper is not None:
        upper = sources[recipe.upper]
        upper_world = upper.world(upper.times[0])[0]  # the upper clip's pose, held
    samples = [base.world(time) for _frame, time in plan]
    frames = [frame for frame, _time in plan]
    offsets = remove_travel(frames, [offset for _world, offset in samples])
    keyed = []
    for frame, (world, _offset), offset in zip(frames, samples, offsets, strict=True):
        if upper_world is not None:
            world = layered(world, upper_world, recipe.mask)
        keyed.append((frame, rig.bases_world(world, offset, own_pose)))
    return keyed


def make_bundled_action(armature, recipe, sources, rig=None):
    """Retarget ``recipe`` (``bundle.Recipe``) onto ``armature`` as ``UAL <animation>``.

    An earlier one for this armature is rewritten in place, so a pick keeps pointing at it.
    Not assigned; fake user.
    """
    rig = rig or Rig(armature)
    own_pose = {pb.name: pb.matrix_basis.copy() for pb in armature.pose.bones}
    keyed = keyed_bases(recipe, sources, rig, own_pose)
    curves = curves_from_bases(armature.pose.bones, keyed)
    action = find_bundled_action(armature, recipe.animation)
    if action is None:
        action = bpy.data.actions.new(bundled_action_name(armature, recipe.animation))
    else:
        _clear(action)
    action.use_fake_user = True
    action[BUNDLED_KEY] = recipe.animation
    action[BUNDLED_ARMATURE] = armature.data.name
    slot = action.slots.new(id_type="OBJECT", name=armature.name)
    write_curves(action, slot, curves)
    action.use_frame_range = True
    action.frame_start, action.frame_end = keyed[0][0], keyed[-1][0]
    return action


# --- reading and writing the bundle ---------------------------------------------------------


_KINDS = ("objects", "armatures", "actions", "meshes", "materials", "images", "collections",
          "libraries")


def _ids():
    return {kind: set(getattr(bpy.data, kind)) for kind in _KINDS}


def discard(appended):
    """Remove what :func:`load_sources` appended (with the library record it leaves)."""
    bpy.data.batch_remove(appended)


def load_sources(path=None):
    """Append the bundle: ``({clip: Source}, appended IDs)``. Give the IDs to
    :func:`discard` when done (:func:`use_bundled_clips` does)."""
    path = Path(path or bundle_path())
    if not path.is_file():
        raise BundleError(f"No bundled clips in this build ({path.name} missing)")
    before = _ids()
    with bpy.data.libraries.load(str(path), link=False) as (source, target):
        target.objects = list(source.objects)
        target.actions = list(source.actions)
    appended = [i for kind in _KINDS for i in getattr(bpy.data, kind)
                if i not in before[kind]]
    try:
        armatures = [obj for obj in appended
                     if isinstance(obj, bpy.types.Object) and obj.type == "ARMATURE"]
        if len(armatures) != 1:
            raise BundleError(f"{path.name}: {len(armatures)} armatures, want 1")
        armature = armatures[0]
        actions = {a.get(BUNDLE_CLIP_KEY): a for a in appended
                   if isinstance(a, bpy.types.Action)}
        missing = [clip for clip in bundle.CLIPS if clip not in actions]
        if missing:
            raise BundleError(f"{path.name}: clips missing: {', '.join(missing)}")
        try:
            sources = {clip: Source(armature, actions[clip]) for clip in bundle.CLIPS}
        except ClipError as error:
            raise BundleError(f"{path.name}: {error}") from None
    except BaseException:
        discard(appended)
        raise
    return sources, appended


def use_bundled_clips(scene, armature, path=None):
    """Make every bundled action for ``armature`` and pick each for its animation, unless
    the user picked a clip of their own there (an imported clip or any other action).

    Returns ``(actions, kept)``: ``{animation: action}`` and the animations whose own pick
    stayed. Raises :class:`BundleError`, or :class:`.actions.PoseError` when the armature
    isn't mapped.
    """
    rig = Rig(armature)
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    sources, appended = load_sources(path)
    try:
        actions = {name: make_bundled_action(armature, recipe, sources, rig)
                   for name, recipe in bundle.RECIPES.items()}
    finally:
        discard(appended)
    picks = getattr(scene, SCENE_ACTIONS)
    kept = []
    for name, action in actions.items():
        current = getattr(picks, name)
        if current is None or is_bundled(current):
            setattr(picks, name, action)
        else:
            kept.append(name)
    return actions, tuple(kept)


def write_bundle(path, armature, actions):
    """Write the bundle: a copy of ``armature`` (an armature object, its pose and rest; no
    animation, no parent, no children) and ``actions`` (``{clip: action}``, every clip of
    ``bundle.CLIPS``), named and marked by clip. Returns the file's size in bytes."""
    missing = [clip for clip in bundle.CLIPS if clip not in actions]
    if missing:
        raise BundleError(f"clips missing: {', '.join(missing)}")
    rig = armature.copy()
    rig.data = armature.data.copy()
    rig.name = rig.data.name = "UAL_Rig"
    rig.animation_data_clear()
    rig.parent = None
    for constraint in list(rig.constraints):
        rig.constraints.remove(constraint)
    kept = []
    for clip in bundle.CLIPS:
        action = actions[clip].copy()
        action.name = clip
        action[BUNDLE_CLIP_KEY] = clip
        action.use_fake_user = True
        kept.append(action)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        bpy.data.libraries.write(str(path), {rig, *kept}, path_remap="NONE", fake_user=True,
                                 compress=True)
    finally:
        data = rig.data
        bpy.data.objects.remove(rig)
        bpy.data.armatures.remove(data)
        for action in kept:
            bpy.data.actions.remove(action)
    return path.stat().st_size
