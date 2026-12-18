# SPDX-License-Identifier: GPL-3.0-or-later
"""Outfits per armor tier: save a look, apply it again (design/features/outfits.md).

A look is which outfit objects are visible plus every shape key value of those objects;
nothing else. Looks are stored as one JSON string in the scene's custom property
``STORE_KEY``, so they travel with the .blend into the render workers::

    {"version": 1,
     "tiers": {"heavy": {"visible": ["Body", "Jacket"],
                         "shape_keys": {"Body": {"Basis": 0.0, "TopOff": 1.0}}}}}

Applying a look makes exactly the listed objects visible and hides every other outfit
object, so an object added after saving stays hidden in older looks. A tier with nothing
saved uses the No armor look (``FALLBACK_TIER``); with that unsaved too, nothing changes.

No bpy import: the functions take a scene and work on its objects.
"""

import json

from ..contract.animations import TIERS, tier

#: Scene custom property holding the looks as JSON.
STORE_KEY = "fab_outfits"
FORMAT_VERSION = 1
#: A tier without a saved look uses this tier's look.
FALLBACK_TIER = TIERS[0].id  # "none", No armor

#: Object types that render something, and so belong to an outfit. Cameras, lights,
#: armatures, empties and lattices are never shown or hidden by a look.
OUTFIT_TYPES = frozenset(
    {"MESH", "CURVE", "CURVES", "SURFACE", "META", "FONT", "POINTCLOUD", "VOLUME",
     "GPENCIL", "GREASEPENCIL"}
)
#: Objects with this custom property are the extension's own (render scene, props) and are
#: never part of a look.
OWN_OBJECT_KEY = "fab_own"


# --- stored data (pure) -------------------------------------------------------------------


def empty_store():
    return {"version": FORMAT_VERSION, "tiers": {}}


def decode(text):
    """Stored JSON → ``{"version", "tiers"}``. Missing or empty text gives an empty store."""
    if not text:
        return empty_store()
    data = json.loads(text)
    if data.get("version") != FORMAT_VERSION:
        raise ValueError(f"unsupported outfit data version {data.get('version')!r}")
    return {"version": FORMAT_VERSION, "tiers": dict(data.get("tiers", {}))}


def encode(store):
    return json.dumps(store, sort_keys=True, separators=(",", ":"))


def resolve(store, tier_id):
    """The look a tier renders with: its own, else the No armor look, else None."""
    tier(tier_id)  # unknown tier → KeyError
    tiers = store["tiers"]
    if tier_id in tiers:
        return tiers[tier_id]
    return tiers.get(FALLBACK_TIER)


# --- scene ------------------------------------------------------------------------------


def outfit_objects(scene):
    """The scene's objects a look shows, hides and keys, by full name."""
    return {
        obj.name_full: obj
        for obj in scene.objects
        if obj.type in OUTFIT_TYPES and OWN_OBJECT_KEY not in obj
    }


def _key_blocks(obj):
    keys = getattr(obj.data, "shape_keys", None)
    return keys.key_blocks if keys is not None else ()


def is_visible(obj):
    """What the user sees in the viewport (eye icon, monitor icon, hidden collections)."""
    return obj.visible_get()


def set_visible(obj, visible):
    """Show or hide in the viewport (eye and monitor icon) and in renders."""
    obj.hide_viewport = not visible
    obj.hide_render = not visible
    try:
        obj.hide_set(not visible)
    except RuntimeError:
        pass  # not in the active view layer (excluded collection): nothing to toggle


def capture(scene):
    """The scene's current look: visible outfit objects and all their shape key values."""
    objects = outfit_objects(scene)
    shape_keys = {}
    for name, obj in objects.items():
        blocks = _key_blocks(obj)
        if blocks:
            shape_keys[name] = {block.name: block.value for block in blocks}
    return {
        "visible": sorted(name for name, obj in objects.items() if is_visible(obj)),
        "shape_keys": shape_keys,
    }


def load(scene):
    return decode(scene.get(STORE_KEY))


def store(scene, data):
    scene[STORE_KEY] = encode(data)


def save(scene, tier_id):
    """Save the scene's current look for a tier (replaces what was saved)."""
    tier(tier_id)
    data = load(scene)
    data["tiers"][tier_id] = capture(scene)
    store(scene, data)
    return data["tiers"][tier_id]


def forget(scene, tier_id):
    """Remove a tier's saved look; it falls back to the No armor look again."""
    tier(tier_id)
    data = load(scene)
    if data["tiers"].pop(tier_id, None) is not None:
        store(scene, data)


def saved_tiers(scene):
    """Tier ids with a saved look, in tier order."""
    tiers = load(scene)["tiers"]
    return [t.id for t in TIERS if t.id in tiers]


def apply_look(scene, look):
    """Put a look (as from ``capture``) on the scene.

    Listed objects are shown, every other outfit object is hidden. Shape keys saved for an
    object get their saved value; keys added to it after saving are set to 0. Names that no
    longer exist are ignored.
    """
    visible = set(look["visible"])
    saved_keys = look["shape_keys"]
    for name, obj in outfit_objects(scene).items():
        set_visible(obj, name in visible)
        values = saved_keys.get(name, {})
        for block in _key_blocks(obj):
            block.value = values.get(block.name, 0.0)


def apply(scene, tier_id):
    """Apply the look a tier renders with. Returns the tier whose look was applied
    (``tier_id`` or ``FALLBACK_TIER``), or None when nothing is saved and nothing changed.
    """
    data = load(scene)
    look = resolve(data, tier_id)
    if look is None:
        return None
    apply_look(scene, look)
    return tier_id if tier_id in data["tiers"] else FALLBACK_TIER
