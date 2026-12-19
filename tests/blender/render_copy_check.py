# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless check of the render copy (render/render_copy.py, workers.start_render(copy=True)).

The test rig of passes_check.py gets what a real avatar file carries but no outfit shows: a
hidden LOD mesh, a duplicate armature with the mesh it deforms, a stray empty. Things the
render does need but no look lists are added too: a hat's parent empty, its mirror
modifier's target, an empty a material points at, a fill light. The body's material reads
a texture by a relative path. Looks: No armor shows the body and the hat, Mech adds armor.

Checks:
- rendering mech hover (direction 0) from the copy: the setup file's bytes and the open
  session are unchanged; the copy holds no object that nothing needs, has no orphan data,
  and its texture path still finds the file;
- every frame equals the same frame rendered from the setup file itself (copy=False);
- the source tokens are the same before and after, a second render keeps every frame and
  reuses the copy; a visible change makes a new copy.

Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender/render_copy_check.py
(or with a Python that has the ``bpy`` module). tests/test_blender.py runs it under pytest.
Files go to $FAB_TEST_DIR, or a new temp folder.
"""

import hashlib
import importlib.util
import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PACKAGE = "factorio_avatar_baker"
HOVER = "idle_with_gun_in_air"


def load(name, path, package=False):
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=[str(path.parent)] if package else None
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def box_mesh(name, size, offset=(0.0, 0.0, 0.0)):
    mesh = bpy.data.meshes.new(name)
    h = size / 2
    ox, oy, oz = offset
    verts = [(ox + x, oy + y, oz + z) for x in (-h, h) for y in (-h, h) for z in (-h, h)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    mesh.from_pydata(verts, [], faces)
    return mesh


def link(obj, collection=None):
    (collection or bpy.context.scene.collection).objects.link(obj)
    return obj


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def snapshot():
    """What the open session holds: object names and data-block counts."""
    return (sorted(o.name for o in bpy.data.objects),
            {kind: len(getattr(bpy.data, kind)) for kind in
             ("meshes", "armatures", "materials", "images", "actions", "collections")})


def add_extras(rig, folder, write_png):
    """Things a real avatar carries. Returns ``(kept names, deleted names)``."""
    scene = bpy.context.scene
    lod_coll = bpy.data.collections.new("Quest LOD")
    scene.collection.children.link(lod_coll)
    # Hidden LOD mesh with its own material, deformed by the rig.
    lod = link(bpy.data.objects.new("Body_LOD1", box_mesh("Body_LOD1", 0.5, (0, 0, 1.0))),
               lod_coll)
    lod.data.materials.append(bpy.data.materials.new("LOD only"))
    lod.modifiers.new("Armature", "ARMATURE").object = rig
    # A duplicate armature and the mesh it deforms.
    dup = link(bpy.data.objects.new("Armature.dup", bpy.data.armatures.new("Armature.dup")))
    dup_mesh = link(bpy.data.objects.new("Body.dup", box_mesh("Body.dup", 0.4, (0, 0, 1))))
    dup_mesh.modifiers.new("Armature", "ARMATURE").object = dup
    dup_mesh.parent = dup
    stray = link(bpy.data.objects.new("Stray Empty", None))
    # A hat on a holder empty, mirrored about another empty: shown, so all three stay.
    holder = link(bpy.data.objects.new("Hat Holder", None))
    holder.location = (0.05, 0.0, 1.78)
    target = link(bpy.data.objects.new("Mirror Target", None))
    hat = link(bpy.data.objects.new("Hat", box_mesh("Hat", 0.12, (0.06, 0, 0))))
    hat.parent = holder
    hat.modifiers.new("Mirror", "MIRROR").mirror_object = target
    # Armor only the mech look shows.
    armor = link(bpy.data.objects.new("Armor", box_mesh("Armor", 0.38, (0, 0, 1.2))))
    armor.parent = rig
    # A fill light (no look lists lights) and a textured body material.
    light = link(bpy.data.objects.new("Fill Light", bpy.data.lights.new("Fill", "POINT")))
    light.location = (1.0, -2.0, 2.0)
    light.data.energy = 200.0
    texture = folder / "textures" / "skin.png"
    texture.parent.mkdir(parents=True, exist_ok=True)
    import numpy as np
    pixels = np.zeros((8, 8, 4), np.uint8)
    pixels[..., 0] = 200
    pixels[::2, ::2, 1] = 180
    pixels[..., 3] = 255
    write_png(texture, pixels)
    image = bpy.data.images.load(str(texture))
    # Native separators, as Blender writes a relative path on save (Windows: "\\"); a "/"
    # typed here would come back as "\\" after reopening and change the token once.
    image.filepath = "//" + str(Path("textures") / "skin.png")
    material = bpy.data.materials.new("Skin")
    material.use_nodes = True
    nodes = material.node_tree.nodes
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = image
    coords = nodes.new("ShaderNodeTexCoord")
    coord_empty = link(bpy.data.objects.new("Texture Space", None))
    coords.object = coord_empty
    material.node_tree.links.new(coords.outputs["Object"], tex.inputs["Vector"])
    bsdf = nodes["Principled BSDF"]
    material.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    body = bpy.data.objects["Spine1"]
    body.data.materials.append(material)
    kept = {"Hat", "Hat Holder", "Mirror Target", "Armor", "Fill Light", "Texture Space"}
    deleted = {lod.name, dup.name, dup_mesh.name, stray.name}
    return kept, deleted, image


def main():
    package = load(PACKAGE, ROOT / "__init__.py", package=True)
    poses_check = load("fab_poses_check", HERE / "poses_check.py")
    passes_check = load("fab_passes_check", HERE / "passes_check.py")
    workers_check = load("fab_workers_check", HERE / "workers_check.py")
    from factorio_avatar_baker.output.png import read_png, write_png
    from factorio_avatar_baker.render import fingerprint, look, render_copy, workers
    from factorio_avatar_baker.render import scene as render_scene

    package.register()
    folder = Path(os.environ.get("FAB_TEST_DIR") or tempfile.mkdtemp(prefix="fab_copy_"))
    folder.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene
    rig = poses_check.make_rig()
    passes_check.add_body(rig)
    assert bpy.ops.factorio_avatar_baker.map_bones() == {"FINISHED"}
    render_scene.build(scene)
    body = sorted(o.name for o in scene.objects
                  if o.type == "MESH" and look.OWN_OBJECT_KEY not in o)
    kept, deleted, image = add_extras(rig, folder, write_png)
    image_name = image.name
    for name in deleted | {"Armor"}:
        look.set_visible(bpy.data.objects[name], False)
    look.save(scene, "none")
    look.set_visible(bpy.data.objects["Armor"], True)
    look.save(scene, "mech")
    look.apply(scene, "none")

    blend = str(folder / "setup.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    before_file = sha(blend)
    before_session = snapshot()
    source = fingerprint.unit_sources(scene)
    units = workers.select_units(tiers=["mech"], animations=[HOVER], directions=[0])
    tokens = [source(u) for u in workers.select_units()]
    command = workers_check.child_command(blend)

    # --- render from the copy -----------------------------------------------------------------
    from_copy = folder / "from_copy"
    job = workers.start_render(from_copy, units, 1, source, blend=blend, scene=scene.name,
                               command=command, copy=True)
    assert job.copy_process is not None
    progress = job.wait(timeout=600, interval=0.2)
    assert progress["state"] == workers.DONE, (progress, workers.worker_log_path(from_copy, 0)
                                               .read_text()[-3000:],
                                               render_copy.log_path(from_copy).read_text()[-3000:])
    removed = progress["render_copy"]["removed"]
    assert sha(blend) == before_file, "the setup file was written"
    assert snapshot() == before_session, "the open session changed"
    copy = render_copy.copy_path(from_copy)
    print(f"setup {os.path.getsize(blend)} bytes, render copy {os.path.getsize(copy)} bytes")

    # --- render from the setup file -------------------------------------------------------------
    from_setup = folder / "from_setup"
    job = workers.start_render(from_setup, units, 1, source, blend=blend, scene=scene.name,
                               command=command)
    progress = job.wait(timeout=600, interval=0.2)
    assert progress["state"] == workers.DONE, progress
    frames = sorted(p.relative_to(from_setup) for p in from_setup.glob("mech/**/*.png"))
    assert len(frames) == 2 * sum(u.frames() for u in units), frames
    for rel in frames:
        a, b = read_png(from_copy / rel), read_png(from_setup / rel)
        assert a.shape == b.shape, rel
        diff = int(abs(a.astype(int) - b.astype(int)).max())
        assert diff == 0, f"{rel}: frames differ by {diff}"
        assert a[..., 3].any(), f"{rel} is empty"
    print(f"{len(frames)} frames match")
    assert removed == len(deleted), removed

    # --- tokens stable, frames kept, copy reused --------------------------------------------
    bpy.ops.wm.open_mainfile(filepath=blend)
    scene = bpy.context.scene
    source = fingerprint.unit_sources(scene)
    assert [source(u) for u in workers.select_units()] == tokens, "tokens changed"
    made = copy.stat().st_mtime_ns
    job = workers.start_render(from_copy, units, 1, source, blend=blend, scene=scene.name,
                               command=command, copy=True)
    assert job.job["frames_done_at_start"] == sum(u.frames() for u in units)
    assert job.processes == [] and job.copy_process is None
    for unit in units:
        for path in unit.frame_files(from_copy, 4):
            path.unlink()
    job = workers.start_render(from_copy, units, 1, source, blend=blend, scene=scene.name,
                               command=command, copy=True)
    assert job.copy_process is None and job.job["render_copy"]["reused"]
    assert job.wait(timeout=600, interval=0.2)["state"] == workers.DONE
    assert copy.stat().st_mtime_ns == made, "an unchanged setup made a new copy"
    assert sha(blend) == before_file

    # --- what the copy holds ------------------------------------------------------------------
    bpy.ops.wm.open_mainfile(filepath=str(copy))
    names = {o.name for o in bpy.data.objects}
    assert not names & deleted, names & deleted
    own = {o.name for o in bpy.data.objects if look.OWN_OBJECT_KEY in o}
    assert names == kept | set(body) | {"Armature"} | own, names
    assert "Armature.dup" not in bpy.data.armatures and "Body_LOD1" not in bpy.data.meshes
    assert "LOD only" not in bpy.data.materials and "Body.dup" not in bpy.data.meshes
    assert bpy.data.orphans_purge(do_recursive=True) == 0, "orphan data left in the copy"
    copied = bpy.data.images[image_name]
    assert copied.filepath.startswith("//"), copied.filepath
    found = Path(bpy.path.abspath(copied.filepath)).resolve()
    assert found == (folder / "textures" / "skin.png").resolve(), found
    assert bpy.data.objects["Hat"].parent.name == "Hat Holder"

    # --- a visible change: a new copy and new frames ---------------------------------------------
    bpy.ops.wm.open_mainfile(filepath=blend)
    scene = bpy.context.scene
    bpy.data.objects["Hat"].data.materials.append(bpy.data.materials.new("Felt"))
    bpy.ops.wm.save_mainfile()
    source = fingerprint.unit_sources(scene)
    job = workers.start_render(from_copy, units, 1, source, blend=blend, scene=scene.name,
                               command=command, copy=True)
    assert job.job["frames_done_at_start"] == 0 and job.copy_process is not None
    job.stop(kill=True)
    job.wait(timeout=60, interval=0.2)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)
    sys.stdout.flush()
    os._exit(0)
