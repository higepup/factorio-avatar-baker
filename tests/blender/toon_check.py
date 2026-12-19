# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check for the material look (render/toon.py).

Builds outfit objects with the material set-ups the look must handle (a textured Principled
material with alpha, a plain colour, a mesh shared by two objects, an object-linked slot,
an empty slot, a mesh without materials, a non-Principled tree, one of the extension's own
objects), switches to clean toon with and without the outline and back, and checks every
material, slot and modifier is exactly as before, also across a save and reload. Then
renders one frame of the passes_check rig in each look: the outline widens the sprite and
adds dark edge pixels.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/toon_check.py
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
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PACKAGE = "factorio_avatar_baker"


def load(name, path, package=False):
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=[str(path.parent)] if package else None
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def cube(name, mesh=None):
    if mesh is None:
        bpy.ops.mesh.primitive_cube_add()
        obj = bpy.context.object
        obj.name = name
        return obj
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def principled(name, colour=(0.8, 0.2, 0.1, 1.0), image=None, alpha=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    bsdf = tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = colour
    if image is not None:
        tex = tree.nodes.new("ShaderNodeTexImage")
        tex.image = image
        tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        if alpha:
            tree.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    return mat


def emission_only(name, image):
    """No Principled BSDF: an emission shader with a named base texture and a normal map."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.remove(tree.nodes["Principled BSDF"])
    normal = tree.nodes.new("ShaderNodeTexImage")
    normal.name = "NormalMap"
    normal.image = bpy.data.images.new("body_normal", 4, 4)
    base = tree.nodes.new("ShaderNodeTexImage")
    base.name = "MainTex"
    base.image = image
    emit = tree.nodes.new("ShaderNodeEmission")
    tree.links.new(base.outputs["Color"], emit.inputs["Color"])
    tree.links.new(emit.outputs[0], tree.nodes["Material Output"].inputs["Surface"])
    return mat


def tree_state(tree):
    if tree is None:
        return None
    nodes = []
    for node in tree.nodes:
        inputs = []
        for sock in node.inputs:
            value = getattr(sock, "default_value", None)
            try:
                value = tuple(round(v, 6) for v in value)
            except TypeError:
                value = round(value, 6) if isinstance(value, float) else value
            inputs.append((sock.identifier, value, sock.is_linked))
        image = getattr(node, "image", None)
        nodes.append((node.name, node.bl_idname, image.name if image else None, inputs))
    links = sorted((link.from_node.name, link.from_socket.identifier, link.to_node.name,
                    link.to_socket.identifier) for link in tree.links)
    return sorted(nodes), links


def state():
    """Everything the look may touch, as plain data."""
    materials = {
        mat.name: (mat.use_backface_culling, tuple(round(c, 6) for c in mat.diffuse_color),
                   mat.blend_method, mat.use_nodes, tree_state(mat.node_tree),
                   sorted(mat.keys()))
        for mat in bpy.data.materials
    }
    objects = {
        obj.name: ([(s.link, s.material.name if s.material else None)
                    for s in obj.material_slots],
                   [(m.name, m.type) for m in obj.modifiers], sorted(obj.keys()),
                   sorted(obj.data.keys()) if obj.data is not None else None,
                   [m.name if m else None for m in obj.data.materials]
                   if hasattr(obj.data, "materials") else None)
        for obj in bpy.data.objects
    }
    groups = sorted(g.name for g in bpy.data.node_groups)
    return materials, objects, groups


def check_switching(toon, folder):
    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    skin = bpy.data.images.new("Body_BaseColor", 4, 4, alpha=True)
    hair_img = bpy.data.images.new("Hair_Color", 4, 4, alpha=True)

    body = cube("Body")
    body.data.materials.append(principled("Skin", image=skin))
    body.data.materials.append(principled("Cloth", colour=(0.1, 0.3, 0.9, 1.0)))
    body.data.materials.append(None)  # an empty slot stays empty
    hair = cube("Hair")
    hair.data.materials.append(principled("HairMat", image=hair_img, alpha=True))
    twin = cube("HairTwin", hair.data)  # shares the hair mesh (data-linked slot)
    twin.material_slots[0].link = "OBJECT"
    twin.material_slots[0].material = principled("TwinMat", colour=(0.2, 0.9, 0.2, 1.0))
    bare = cube("Bare")  # no materials at all
    shaded = cube("Shaded")
    shaded.data.materials.append(emission_only("MToonLike", skin))
    vrm = cube("VrmOutlined")  # the VRM add-on's own outline material on its own hull
    vrm_outline = principled("MToon Outline (Body)", colour=(0.9, 0.9, 0.2, 1.0))
    vrm_outline["vrm_addon_extension"] = {"mtoon1": {"is_outline_material": 1}}
    vrm.data.materials.append(vrm_outline)
    own = cube("FactorioThing")
    own[toon.OWN_OBJECT_KEY] = "gun"
    own.data.materials.append(principled("OwnMat"))
    body.scale = (2.0, 2.0, 2.0)
    bpy.context.view_layer.update()

    before = state()
    assert toon.applied(scene) == {"look": "original", "outline": False}
    assert not toon.sync(scene), "nothing to do while the setting is the default"

    # Clean toon without outline.
    assert toon.set_look(scene, toon.CLEAN_TOON, outline=False)
    assert not toon.sync(scene), "sync is idempotent"
    for obj in (body, hair, twin, shaded):
        for slot in obj.material_slots:
            if slot.material is not None:
                assert slot.material.get(toon.OWN_OBJECT_KEY) == toon.TOON_ROLE, (obj, slot)
                group = next(n for n in slot.material.node_tree.nodes if n.type == "GROUP")
                assert group.node_tree.get(toon.OWN_OBJECT_KEY) == toon.TOON_GROUP_ROLE
                assert not slot.material.use_backface_culling
    assert body.material_slots[2].material is None
    assert own.material_slots[0].material.name == "OwnMat", "own objects are left alone"
    assert len(bare.material_slots) == 1 and bare.material_slots[0].material is not None
    groups = [g for g in bpy.data.node_groups
              if g.get(toon.OWN_OBJECT_KEY) == toon.TOON_GROUP_ROLE]
    assert len(groups) == 1, "one shared node group"
    # What the toon copies read from their originals.
    skin_toon = body.material_slots[0].material
    tex = next(n for n in skin_toon.node_tree.nodes if n.type == "TEX_IMAGE")
    assert tex.image == skin and not tex.outputs["Alpha"].is_linked
    hair_toon = hair.data.materials[0]
    tex = next(n for n in hair_toon.node_tree.nodes if n.type == "TEX_IMAGE")
    assert tex.image == hair_img and tex.outputs["Alpha"].is_linked
    cloth = next(n for n in body.material_slots[1].material.node_tree.nodes
                 if n.type == "GROUP")
    assert tuple(round(c, 4) for c in cloth.inputs["Color"].default_value) == (
        0.1, 0.3, 0.9, 1.0)
    mtoon = shaded.material_slots[0].material
    tex = next(n for n in mtoon.node_tree.nodes if n.type == "TEX_IMAGE")
    assert tex.image == skin, "named base texture chosen over the normal map"
    assert twin.material_slots[0].material.name.startswith("FAB Toon TwinMat")
    assert vrm.material_slots[0].material.get(toon.OWN_OBJECT_KEY) == toon.OUTLINE_ROLE

    # Outline on: slots and a Solidify hull per mesh, about 1 px thick at sprite scale.
    assert toon.set_look(scene, toon.CLEAN_TOON, outline=True)
    for obj in (body, hair, twin, bare, shaded):
        mods = [m for m in obj.modifiers if m.name == toon.OUTLINE_MODIFIER]
        assert len(mods) == 1 and mods[0].type == "SOLIDIFY", obj
        base = obj.data[toon.OUTLINE_SLOTS_KEY]
        assert mods[0].material_offset == base
        assert len(obj.material_slots) == 2 * base, obj
        for slot in list(obj.material_slots)[base:]:
            assert slot.material.get(toon.OWN_OBJECT_KEY) == toon.OUTLINE_ROLE, obj
    assert abs(body.modifiers[toon.OUTLINE_MODIFIER].thickness - 1 / 64 / 2) < 1e-6
    assert twin.material_slots[1].link == "OBJECT"
    assert twin.material_slots[1].material.get(toon.SOURCE_KEY).name == "TwinMat"
    assert not own.modifiers

    # Saved and reopened while toon: the originals survive (held by the records).
    path = folder / "toon.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.open_mainfile(filepath=str(path))
    scene = bpy.context.scene
    assert toon.applied(scene) == {"look": "clean_toon", "outline": True}
    assert toon.set_look(scene, toon.CLEAN_TOON, outline=False)
    assert toon.set_look(scene, toon.ORIGINAL)
    after = state()
    assert after == before, diff(before, after)
    assert not [m for m in bpy.data.materials if m.get(toon.OWN_OBJECT_KEY)]

    # And in the same session, straight from toon + outline back to the originals.
    assert toon.set_look(scene, toon.CLEAN_TOON, outline=True)
    assert toon.set_look(scene, toon.ORIGINAL, outline=False)
    assert state() == before, diff(before, state())
    print("switching ok")


def diff(a, b):
    for part, (x, y) in enumerate(zip(a, b, strict=True)):
        if x != y:
            if isinstance(x, dict):
                keys = sorted(set(x) | set(y))
                return part, [(k, x.get(k), y.get(k)) for k in keys if x.get(k) != y.get(k)]
            return part, x, y
    return None


def check_render(toon, folder):
    from factorio_avatar_baker.contract.animations import MAIN
    from factorio_avatar_baker.output.png import read_png
    from factorio_avatar_baker.render import passes
    from factorio_avatar_baker.render import scene as render_scene

    passes_check = load("fab_passes_check", HERE / "passes_check.py")
    poses_check = load("fab_poses_check", HERE / "poses_check.py")
    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    rig = poses_check.make_rig()
    passes_check.add_body(rig)
    red = principled("Red", colour=(0.8, 0.05, 0.05, 1.0))
    for obj in scene.objects:
        if obj.type == "MESH":
            obj.data.materials.append(red)
    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    render_scene.build(scene)

    results = {}
    for look_id, outline in ((toon.ORIGINAL, False), (toon.CLEAN_TOON, False),
                             (toon.CLEAN_TOON, True)):
        scene[toon.LOOK_KEY] = look_id
        scene[toon.OUTLINE_KEY] = outline
        out = folder / f"frames_{look_id}_{int(outline)}"
        written = passes.render_frame(scene, out, "none", "idle", 0, 0)
        assert toon.applied(scene) == toon.setting(scene), "render_frame syncs the look"
        rgba = read_png(written[MAIN])
        opaque = rgba[:, :, 3] > 128
        results[(look_id, outline)] = rgba
        print("rendered", look_id, outline, int(opaque.sum()), "opaque pixels")

    plain = results[(toon.CLEAN_TOON, False)]
    lined = results[(toon.CLEAN_TOON, True)]
    plain_opaque = plain[:, :, 3] > 128
    lined_opaque = lined[:, :, 3] > 128
    # Toon colours: red channel dominant, banded (few distinct interior colours).
    inner = plain[plain_opaque & (plain[:, :, 3] == 255)][:, :3].astype(int)
    assert (inner[:, 0] > inner[:, 1] + 40).mean() > 0.9, "toon keeps the base colour"
    # The outline adds pixels around the sprite, and they are dark.
    grown = lined_opaque & ~plain_opaque
    assert grown.sum() > 50, grown.sum()
    edge = lined[grown][:, :3].astype(int).sum(axis=1)
    body_lum = inner.sum(axis=1)
    assert np.median(edge) < 0.5 * np.median(body_lum), (np.median(edge), np.median(body_lum))
    # The hull does not cover the body: the body's own colour stays where it was.
    both = plain_opaque & lined_opaque & (plain[:, :, 3] == 255)
    same = np.abs(plain[both][:, :3].astype(int) - lined[both][:, :3].astype(int)).max(axis=1)
    assert (same < 40).mean() > 0.8, (same < 40).mean()
    # Back to the originals.
    scene[toon.LOOK_KEY] = toon.ORIGINAL
    assert toon.sync(scene)
    assert all(s.material == red for o in scene.objects if o.type == "MESH"
               and toon.OWN_OBJECT_KEY not in o for s in o.material_slots)
    print("render ok")


def main():
    package = load(PACKAGE, ROOT / "__init__.py", package=True)
    from factorio_avatar_baker.render import toon

    package.register()
    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_toon_"))
    folder.mkdir(parents=True, exist_ok=True)
    check_switching(toon, folder)
    check_render(toon, folder)
    package.unregister()
    print("ALL CHECKS PASSED", bpy.app.version_string)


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
