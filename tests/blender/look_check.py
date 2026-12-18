# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for outfits per tier (render/look.py).

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/look_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
Files go to $FAB_TEST_DIR, or a new temp folder.
"""

import importlib.util
import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "factorio_avatar_baker"


def load_package():
    spec = importlib.util.spec_from_file_location(
        PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)
    return module


def add_mesh(name, keys=()):
    bpy.ops.mesh.primitive_cube_add()
    obj = bpy.context.object
    obj.name = name
    if keys:
        obj.shape_key_add(name="Basis")
        for key in keys:
            obj.shape_key_add(name=key)
    return obj


def shown(obj):
    """Visible in the viewport and in renders."""
    return obj.visible_get() and not obj.hide_render


def state(look, scene):
    """Visibility and shape keys of every outfit object, as plain data."""
    objects = look.outfit_objects(scene)
    return {
        name: (shown(obj), {b.name: b.value for b in look._key_blocks(obj)})
        for name, obj in objects.items()
    }


def main():
    load_package()
    from factorio_avatar_baker.render import look

    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_look_"))
    folder.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    body = add_mesh("Body", ("TopOff", "Smile"))
    jacket = add_mesh("Jacket", ("Open",))
    suit = add_mesh("Suit")
    bpy.ops.object.camera_add()
    camera = bpy.context.object
    bpy.ops.object.light_add(type="SUN")
    sun = bpy.context.object
    own = add_mesh("ShadowPlane")
    own[look.OWN_OBJECT_KEY] = True

    # Nothing saved: applying changes nothing.
    assert look.apply(scene, "heavy") is None
    assert look.saved_tiers(scene) == []

    # No armor: body only, top on. Heavy: body + open jacket. Power: suit only, top off.
    jacket.hide_set(True)
    suit.hide_set(True)
    body.data.shape_keys.key_blocks["Smile"].value = 0.25
    look.save(scene, "none")
    none_state = state(look, scene)

    jacket.hide_set(False)
    jacket.data.shape_keys.key_blocks["Open"].value = 0.75
    look.save(scene, "heavy")
    heavy_state = state(look, scene)

    body.hide_set(True)
    jacket.hide_set(True)
    suit.hide_set(False)
    body.data.shape_keys.key_blocks["TopOff"].value = 1.0
    body.data.shape_keys.key_blocks["Smile"].value = 0.0
    look.save(scene, "power")
    power_state = state(look, scene)
    assert look.saved_tiers(scene) == ["none", "heavy", "power"]
    assert len({repr(s) for s in (none_state, heavy_state, power_state)}) == 3

    # Change everything, then re-apply each look: exactly what was saved.
    for obj in (body, jacket, suit):
        obj.hide_set(False)
        obj.hide_viewport = False
        for block in look._key_blocks(obj):
            block.value = 0.5
    for tier_id, expected in (("none", none_state), ("heavy", heavy_state),
                              ("power", power_state), ("heavy", heavy_state)):
        assert look.apply(scene, tier_id) == tier_id
        assert state(look, scene) == expected, (tier_id, state(look, scene), expected)

    # Unsaved tier: the No armor look.
    assert look.apply(scene, "mech") == "none"
    assert state(look, scene) == none_state

    # The extension's own objects, the camera and lights are never touched by a look.
    for obj in (own, camera, sun):
        assert shown(obj), obj.name

    # An object added after saving stays hidden in older looks until saved again.
    hat = add_mesh("Hat", ("Tilt",))
    hat.data.shape_keys.key_blocks["Tilt"].value = 0.5
    body.data.shape_keys.key_blocks["Smile"].value = 0.5
    assert shown(hat)
    for tier_id in ("none", "heavy", "power", "mech"):
        look.apply(scene, tier_id)
        assert not shown(hat), tier_id
    look.apply(scene, "none")
    assert body.data.shape_keys.key_blocks["Smile"].value == 0.25
    hat.hide_set(False)
    hat.hide_viewport = False
    hat.hide_render = False
    look.save(scene, "mech")
    look.apply(scene, "none")
    assert not shown(hat)
    assert look.apply(scene, "mech") == "mech"
    assert shown(hat)

    # A shape key added to an old object after saving is 0 in older looks.
    body.shape_key_add(name="Wink").value = 0.6
    look.apply(scene, "heavy")
    assert body.data.shape_keys.key_blocks["Wink"].value == 0.0

    # Forgetting a tier falls back to No armor again.
    look.forget(scene, "mech")
    assert look.apply(scene, "mech") == "none"
    assert not shown(hat)

    # The looks are saved in the .blend: a worker opening it applies the same look.
    path = folder / "outfits.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.read_homefile(use_empty=True)
    assert look.STORE_KEY not in bpy.context.scene
    bpy.ops.wm.open_mainfile(filepath=str(path))
    scene = bpy.context.scene
    assert look.saved_tiers(scene) == ["none", "heavy", "power"]
    look.apply(scene, "power")
    expected = dict(power_state)
    expected["Hat"] = (False, {"Basis": 0.0, "Tilt": 0.0})
    expected["Body"][1]["Wink"] = 0.0
    assert state(look, scene) == expected, state(look, scene)

    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    # os._exit: the PyPI bpy module can hang at interpreter exit.
    try:
        main()
    except BaseException:
        traceback.print_exc()
        code = 1
    else:
        code = 0
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
