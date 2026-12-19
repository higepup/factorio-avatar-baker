# SPDX-License-Identifier: GPL-3.0-or-later
"""The bundled CC0 clips as plain data: which clip plays which Factorio animation. No bpy.

The extension ships a few clips of Quaternius's Universal Animation Library (CC0,
https://quaternius.com/packs/universalanimationlibrary.html) as source actions in one
small .blend (``motion/bundled/``, built by ``scripts/build_bundled_clips.py``). Per
Factorio animation in ``poses.ACTION_ANIMATIONS`` a :class:`Recipe` says how its action is
made from them (docs/cc0-clips.md, "Decided"):

- a **base** clip, retargeted as Import Clips does;
- optionally an **upper** clip whose pose (held at its first key) replaces the base's on the
  bones of a **mask**: the upper body for running with a gun, the arms for the mech jumps
  and the hover. The masked bones keep the upper clip's rotations relative to the bone the
  mask hangs from, so the arms stay on the body as it crouches or leans;
- optionally a **slice**: only the first frames of the base, played forward and back, so a
  slice of a longer loop still loops (the 5-frame hover).

Mining has no recipe: it stays the built-in procedural swing.
"""

from dataclasses import dataclass

from ..contract import humanoid
from .poses import ACTION_ANIMATIONS

#: The clips the bundle holds, by their canonical (UAL1) names.
IDLE = "Idle_Loop"
PISTOL_IDLE = "Pistol_Idle_Loop"
PISTOL_AIM = "Pistol_Aim_Neutral"
JOG = "Jog_Fwd_Loop"
JUMP_START = "Jump_Start"
JUMP_LAND = "Jump_Land"
JUMP_LOOP = "Jump_Loop"
CLIPS: tuple[str, ...] = (IDLE, PISTOL_IDLE, PISTOL_AIM, JOG, JUMP_START, JUMP_LAND, JUMP_LOOP)

#: Masks: the humanoid bone a mask starts at (it and every spec descendant are taken from
#: the upper clip). ``UPPER_BODY``: spine and up (head, arms, fingers); ``ARMS``: both arms
#: from the shoulders.
UPPER_BODY = "upper_body"
ARMS = "arms"
MASK_ROOTS = {
    UPPER_BODY: ("spine",),
    ARMS: ("leftShoulder", "rightShoulder"),
}

#: The hover's slice: this many clip frames forward, then back (a loop of twice as many).
HOVER_SLICE = 6

#: Where the credit lives, shown in the panel and written next to the bundle.
CREDIT = "Bundled clips: Universal Animation Library by Quaternius (CC0)"
CREDIT_URL = "https://quaternius.com/packs/universalanimationlibrary.html"


@dataclass(frozen=True)
class Recipe:
    """How one Factorio animation's bundled action is made."""

    animation: str
    base: str
    upper: str | None = None
    mask: str | None = None
    slice: int | None = None

    def clips(self) -> tuple[str, ...]:
        return (self.base,) if self.upper is None else (self.base, self.upper)


RECIPES: dict[str, Recipe] = {
    r.animation: r
    for r in (
        Recipe("idle", IDLE),
        Recipe("idle_with_gun", PISTOL_IDLE),
        Recipe("running", JOG),
        Recipe("running_with_gun", JOG, PISTOL_AIM, UPPER_BODY),
        Recipe("take_off", JUMP_START, PISTOL_AIM, ARMS),
        Recipe("landing", JUMP_LAND, PISTOL_AIM, ARMS),
        Recipe("idle_with_gun_in_air", JUMP_LOOP, PISTOL_AIM, ARMS, slice=HOVER_SLICE),
    )
}


def mask_bones(mask: str) -> frozenset[str]:
    """The humanoid bones a mask covers: its roots and every spec descendant."""
    roots = MASK_ROOTS[mask]
    covered = set()
    for bone in humanoid.BONES:  # parents come before children
        if bone in roots or humanoid.PARENT[bone] in covered:
            covered.add(bone)
    return frozenset(covered)


def mask_anchor(mask: str) -> str:
    """The bone the mask hangs from (the spec parent of its roots)."""
    parents = {humanoid.PARENT[root] for root in MASK_ROOTS[mask]}
    if len(parents) != 1:
        raise ValueError(f"mask {mask!r} hangs from several bones: {sorted(parents)}")
    return parents.pop()


def sample_plan(recipe: Recipe, times) -> list[tuple[float, float]]:
    """``[(action frame, base clip time)]`` for the base clip's key ``times``.

    Without a slice: every key time as it is. With a slice of ``n`` frames: the key times
    within ``n`` frames of the first, then the same times back down to the first, the
    action's frames running on from the first key, so the action ends on its first pose.
    """
    times = [float(t) for t in times]
    if not times:
        raise ValueError(f"{recipe.base}: no keys")
    if recipe.slice is None:
        return [(t, t) for t in times]
    first = times[0]
    forward = [t for t in times if t <= first + recipe.slice]
    if len(forward) < 2:
        raise ValueError(f"{recipe.base}: too short for a {recipe.slice}-frame slice")
    top = forward[-1]
    back = [2 * top - t for t in reversed(forward[:-1])]
    return [(t, t) for t in forward] + [(t, 2 * top - t) for t in back]


def normalise_clip_name(name: str) -> str:
    """A clip name as packs and importers spell it, reduced for matching: the part after the
    last ``|`` (glTF/FBX ``Armature|Idle_Loop``), lower case, without ``_``, ``-``, spaces
    and dots."""
    name = name.rsplit("|", 1)[-1]
    return "".join(ch for ch in name.lower() if ch.isalnum())


def match_clips(names) -> tuple[dict[str, str], tuple[str, ...]]:
    """Find each of :data:`CLIPS` among ``names`` (action names of an imported pack).

    Returns ``({clip: name}, missing clips)``. A name matches when it normalises to the clip
    (:func:`normalise_clip_name`); a root-motion twin (``..._RM``) never matches. Several
    matches: the shortest name, then the first in sorted order.
    """
    found, missing = {}, []
    for clip in CLIPS:
        wanted = normalise_clip_name(clip)
        hits = sorted((n for n in names if normalise_clip_name(n) == wanted),
                      key=lambda n: (len(n), n))
        if hits:
            found[clip] = hits[0]
        else:
            missing.append(clip)
    return found, tuple(missing)


def _check():
    unknown = set(RECIPES) - set(ACTION_ANIMATIONS)
    if unknown:
        raise ValueError(f"recipes for animations that take no action: {sorted(unknown)}")
    for recipe in RECIPES.values():
        for clip in recipe.clips():
            if clip not in CLIPS:
                raise ValueError(f"{recipe.animation}: {clip} is not bundled")
        if (recipe.upper is None) != (recipe.mask is None):
            raise ValueError(f"{recipe.animation}: an upper clip needs a mask and back")


_check()
