# SPDX-License-Identifier: GPL-3.0-or-later
"""The Factorio render scene: camera, sun, shadow catcher, gun and pickaxe on the right hand.

:func:`build` adds the scene's own objects to a scene, or brings existing ones back to their
built state, so running it again leaves the same objects (idempotent). Every object, the
collection, and the data blocks it makes carry the custom property ``fab_own`` (the value is
the role, e.g. ``"camera"``), which is how they are found again and why outfit looks
(``render/look.py``) never touch them.

Camera, sun and crop values come only from ``contract/`` (``contract.camera``,
``contract.animations``). The pure framing maths here (:func:`camera_frame`,
:func:`crop_border`, ...) has no bpy; the functions that change a scene import ``bpy`` and
``mathutils`` themselves, so plain pytest can import this module.
"""

import math
from dataclasses import dataclass

from ..contract import camera as cam
from ..contract.animations import GUN, PICKAXE, PROPS, TIERS, Box
from .look import OWN_OBJECT_KEY as OWN_KEY

#: Roles (values of ``OWN_KEY``) of the objects :func:`build` makes.
CAMERA = "camera"
SUN = "sun"
SHADOW_CATCHER = "shadow_catcher"
COLLECTION = "collection"
OBJECT_ROLES = (CAMERA, SUN, SHADOW_CATCHER, GUN, PICKAXE)

#: Names given when an object is created; objects are found again by role, not by name.
NAMES = {
    COLLECTION: "Factorio Render",
    CAMERA: "Factorio Camera",
    SUN: "Factorio Sun",
    SHADOW_CATCHER: "Factorio Shadow Catcher",
    GUN: "Factorio Gun",
    PICKAXE: "Factorio Pickaxe",
}

#: Humanoid bones the props hang on and take their orientation from.
HAND_BONE = "rightHand"
THUMB_BONES = ("rightThumbProximal", "rightThumbMetacarpal")

# --- look of the render scene (not part of the contract: no effect on sizes or the Lua) ---

#: Orthographic camera distance from the anchor along its view axis, metres. Any distance
#: gives the same image; it only has to be outside the avatar and inside the clip range.
CAMERA_DISTANCE = 20.0
CAMERA_CLIP = (0.1, 100.0)
#: Sun strength (W/m²) and angular diameter (degrees; small = crisp shadows like vanilla).
SUN_STRENGTH = 4.0
SUN_ANGLE_DEG = 2.0
#: Side of the square shadow catcher on the ground, metres; covers every shadow box.
SHADOW_CATCHER_SIZE = 20.0
#: Grip point along the hand bone, as a fraction of its length from the wrist (palm centre).
GRIP_ALONG = 0.6

#: Viewport/base colours (linear RGB) of the materials, by material role.
COLOURS = {
    "gun_metal": (0.06, 0.06, 0.07),
    "pickaxe_wood": (0.30, 0.16, 0.06),
    "pickaxe_iron": (0.35, 0.36, 0.38),
    "shadow_catcher": (1.0, 1.0, 1.0),
}

#: Prop geometry: boxes ``(centre, size, material role)`` in metres, in the grip frame:
#: origin at the grip point, +X along the hand (towards the fingers), +Z towards the thumb,
#: +Y = Z × X. Sized for an avatar of ``contract.camera.AVATAR_HEIGHT``; world sizes, so the
#: armature's own scale does not change them.
PROP_BOXES = {
    GUN: (
        ((0.0, 0.0, -0.02), (0.035, 0.028, 0.10), "gun_metal"),  # grip, in the fist
        ((0.06, 0.0, 0.05), (0.20, 0.030, 0.045), "gun_metal"),  # slide and barrel
    ),
    PICKAXE: (
        ((0.0, 0.0, 0.15), (0.030, 0.030, 0.60), "pickaxe_wood"),  # handle
        ((0.0, 0.0, 0.43), (0.36, 0.035, 0.05), "pickaxe_iron"),  # head
    ),
}


# --- framing (pure) --------------------------------------------------------------------


@dataclass(frozen=True)
class CameraFrame:
    """Render size and orthographic camera values that show ``box`` pixel for pixel."""

    resolution_x: int
    resolution_y: int
    ortho_scale: float  # metres across the image width
    shift_x: float  # Blender shifts, in units of the image width (horizontal sensor fit)
    shift_y: float
    pixel_aspect_x: float
    pixel_aspect_y: float


def full_box() -> Box:
    """The union of every crop box of every tier, animation and layer."""
    boxes = [box for t in TIERS for anim in t.animations for box in anim.boxes.values()]
    return Box(
        min(b.left for b in boxes),
        min(b.top for b in boxes),
        max(b.right for b in boxes),
        max(b.bottom for b in boxes),
    )


def camera_frame(box: Box, resolution: int = cam.DEFAULT_RESOLUTION) -> CameraFrame:
    """Camera and render values whose image is exactly ``box`` (pixels around the anchor, at
    ``resolution``: a 2× box is a 1× box :meth:`~Box.scaled` by 2, framing the same metres).

    The camera axis passes through the anchor (world origin). Horizontally one pixel is
    ``1 / pixels_per_metre(resolution)`` metres; vertically the image is stretched by
    ``CAMERA_VERTICAL_STRETCH``, done with a non-square pixel aspect, so the result matches
    ``contract.camera.project``.
    """
    width, height = box.width, box.height
    cx, cy = box.center
    ppm = cam.pixels_per_metre(resolution)
    ortho_scale = width / ppm
    # Pixel aspect = world width : world height of one pixel. Blender wants both >= 1.
    stretch = cam.CAMERA_VERTICAL_STRETCH
    # Camera-plane metres of the box centre: right = cx / ppm, up = -cy / (ppm * stretch).
    shift_x = (cx / ppm) / ortho_scale
    shift_y = (-cy / (ppm * stretch)) / ortho_scale
    return CameraFrame(width, height, ortho_scale, shift_x, shift_y, stretch, 1.0)


def crop_border(frame: Box, box: Box) -> tuple[float, float, float, float]:
    """Blender render border ``(min_x, max_x, min_y, max_y)`` (0..1, y up) that renders
    only ``box`` of an image framed on ``frame``."""
    if not (frame.left <= box.left and box.right <= frame.right
            and frame.top <= box.top and box.bottom <= frame.bottom):
        raise ValueError(f"{box} is not inside {frame}")
    return (
        (box.left - frame.left) / frame.width,
        (box.right - frame.left) / frame.width,
        (frame.bottom - box.bottom) / frame.height,
        (frame.bottom - box.top) / frame.height,
    )


def camera_location() -> tuple[float, float, float]:
    """South of and above the anchor, on the view axis through it."""
    elev = math.radians(cam.CAMERA_ELEVATION_DEG)
    return (0.0, -CAMERA_DISTANCE * math.cos(elev), CAMERA_DISTANCE * math.sin(elev))


def camera_rotation() -> tuple[float, float, float]:
    """XYZ Euler (radians): looking north, tilted down by the contract's elevation."""
    return (math.radians(90.0 - cam.CAMERA_ELEVATION_DEG), 0.0, 0.0)


def sun_rotation() -> tuple[float, float, float]:
    """XYZ Euler (radians) turning a sun lamp's +Z onto ``contract.camera.SUN_DIRECTION``
    (a sun lamp shines along its -Z)."""
    x, y, z = cam.SUN_DIRECTION
    return (0.0, math.atan2(math.hypot(x, y), z), math.atan2(y, x))


# --- scene (needs Blender) -------------------------------------------------------------


def _role(id_block):
    return id_block.get(OWN_KEY)


def own_objects(scene) -> dict:
    """``{role: object}`` of the scene's own objects (first by name if a role repeats)."""
    found = {}
    for obj in sorted(scene.objects, key=lambda o: o.name):
        role = _role(obj)
        if role in OBJECT_ROLES:
            found.setdefault(role, obj)
    return found


def _own_block(collection, role, new, unused=False):
    """The data block in ``collection`` (``bpy.data.<x>``) marked ``role``, else a new one.
    With ``unused``, only a block nothing uses (left over from a deleted object) is reused."""
    for block in collection:
        if _role(block) == role and block.library is None and not (unused and block.users):
            return block
    block = new()
    block[OWN_KEY] = role
    return block


def _remove(obj):
    """Delete an own object and its data when nothing else uses it."""
    import bpy

    data = obj.data
    bpy.data.objects.remove(obj)
    if data is not None and data.users == 0:
        for collection in (bpy.data.meshes, bpy.data.cameras, bpy.data.lights):
            if data.name in collection and collection[data.name] == data:
                collection.remove(data)
                break


def _collection(scene):
    import bpy

    coll = _own_block(bpy.data.collections, COLLECTION,
                      lambda: bpy.data.collections.new(NAMES[COLLECTION]))
    if coll.name not in scene.collection.children:
        scene.collection.children.link(coll)
    return coll


def _object(scene, coll, role, data_type, make_data):
    """The scene's object for ``role`` with data of ``data_type``; duplicates are removed,
    an object whose data was swapped for another type is replaced."""
    import bpy

    obj = None
    for candidate in sorted(bpy.data.objects, key=lambda o: o.name):
        if _role(candidate) != role or candidate.library is not None:
            continue
        in_scene = candidate.name in scene.objects
        if obj is None and in_scene and candidate.type == data_type:
            obj = candidate
        elif in_scene:
            _remove(candidate)
    if obj is None:
        obj = bpy.data.objects.new(NAMES[role], make_data())
        obj[OWN_KEY] = role
    for other in list(obj.users_collection):
        if other != coll:
            other.objects.unlink(obj)
    if obj.name not in coll.objects:
        coll.objects.link(obj)
    return obj


def _mesh(role):
    import bpy

    return _own_block(bpy.data.meshes, role, lambda: bpy.data.meshes.new(NAMES[role]),
                      unused=True)


def _material(role):
    import bpy

    mat = _own_block(bpy.data.materials, role, lambda: bpy.data.materials.new(NAMES.get(
        role, "Factorio " + role.replace("_", " ").title())))
    colour = COLOURS[role]
    mat.diffuse_color = (*colour, 1.0)
    if not mat.use_nodes:
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (*colour, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.6 if role != "shadow_catcher" else 1.0
    return mat


def _set_boxes(mesh, boxes):
    """Replace ``mesh``'s geometry and materials with the given boxes."""
    import bmesh
    from mathutils import Matrix

    materials = []
    for _centre, _size, mat_role in boxes:
        if mat_role not in materials:
            materials.append(mat_role)
    bm = bmesh.new()
    for centre, size, mat_role in boxes:
        matrix = Matrix.Translation(centre) @ Matrix.Diagonal((*size, 1.0))
        made = bmesh.ops.create_cube(bm, size=1.0, matrix=matrix)
        index = materials.index(mat_role)
        for face in {f for v in made["verts"] for f in v.link_faces}:
            face.material_index = index
    mesh.clear_geometry()
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.clear()
    for mat_role in materials:
        mesh.materials.append(_material(mat_role))


def _setup_camera(scene, coll):
    import bpy

    obj = _object(scene, coll, CAMERA, "CAMERA", lambda: _own_block(
        bpy.data.cameras, CAMERA, lambda: bpy.data.cameras.new(NAMES[CAMERA]), unused=True))
    data = obj.data
    data.type = "ORTHO"
    data.sensor_fit = "HORIZONTAL"
    data.clip_start, data.clip_end = CAMERA_CLIP
    obj.parent = None
    obj.rotation_mode = "XYZ"
    obj.location = camera_location()
    obj.rotation_euler = camera_rotation()
    obj.scale = (1.0, 1.0, 1.0)
    scene.camera = obj
    frame_camera(scene, full_box())
    return obj


def frame_camera(scene, box: Box, resolution: int = cam.DEFAULT_RESOLUTION) -> CameraFrame:
    """Frame the scene's own camera and render size on ``box`` (pixels at ``resolution``),
    no border. Returns the values set. The render may instead keep the full frame and use
    :func:`set_border`."""
    frame = camera_frame(box, resolution)
    camera = own_objects(scene)[CAMERA]
    camera.data.ortho_scale = frame.ortho_scale
    camera.data.shift_x = frame.shift_x
    camera.data.shift_y = frame.shift_y
    render = scene.render
    render.resolution_x = frame.resolution_x
    render.resolution_y = frame.resolution_y
    render.resolution_percentage = 100
    render.pixel_aspect_x = frame.pixel_aspect_x
    render.pixel_aspect_y = frame.pixel_aspect_y
    render.use_border = False
    return frame


def set_border(scene, box: Box, frame: Box | None = None) -> None:
    """Render only ``box`` of the image framed on ``frame`` (default :func:`full_box`), at
    full image size (``use_crop_to_border`` off)."""
    min_x, max_x, min_y, max_y = crop_border(frame or full_box(), box)
    render = scene.render
    render.use_border = True
    render.use_crop_to_border = False
    render.border_min_x, render.border_max_x = min_x, max_x
    render.border_min_y, render.border_max_y = min_y, max_y


def _setup_sun(scene, coll):
    import bpy

    obj = _object(scene, coll, SUN, "LIGHT", lambda: _own_block(
        bpy.data.lights, SUN, lambda: bpy.data.lights.new(NAMES[SUN], type="SUN"), unused=True))
    if obj.data.type != "SUN":
        obj.data.type = "SUN"
    obj.data.energy = SUN_STRENGTH
    obj.data.angle = math.radians(SUN_ANGLE_DEG)
    obj.data.use_shadow = True
    obj.parent = None
    obj.rotation_mode = "XYZ"
    obj.location = (0.0, 0.0, 10.0)  # a sun's position doesn't matter; keep it in view
    obj.rotation_euler = sun_rotation()
    obj.scale = (1.0, 1.0, 1.0)
    return obj


def _setup_shadow_catcher(scene, coll):

    obj = _object(scene, coll, SHADOW_CATCHER, "MESH", lambda: _mesh(SHADOW_CATCHER))
    half = SHADOW_CATCHER_SIZE / 2
    mesh = obj.data
    mesh.clear_geometry()
    mesh.from_pydata([(-half, -half, 0), (half, -half, 0), (half, half, 0), (-half, half, 0)],
                     [], [(0, 1, 2, 3)])
    mesh.update()
    mesh.materials.clear()
    mesh.materials.append(_material("shadow_catcher"))
    obj.parent = None
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)
    obj.is_shadow_catcher = True  # Cycles: only the shadows it receives show
    obj.visible_shadow = False  # never shades the avatar
    return obj


def armature_of(scene):
    """The scene's armature (``Scene.factorio_avatar_baker_armature``), if set and in it."""
    from ..rig.bone_map import SCENE_ARMATURE

    armature = getattr(scene, SCENE_ARMATURE, None)
    if armature is None or armature.name not in scene.objects or armature.type != "ARMATURE":
        return None
    return armature


def grip_matrix(armature):
    """``(hand bone name, grip frame)``, the frame in armature space at rest: origin on the
    right hand bone at ``GRIP_ALONG`` of its length, +X along the bone, +Z towards the thumb
    (the mapped thumb bone; without one, armature-space up). None if the hand isn't mapped."""
    from mathutils import Matrix, Vector

    from ..rig.bone_map import valid_map

    mapping = valid_map(armature)
    hand_name = mapping.get(HAND_BONE)
    if hand_name is None:
        return None
    bones = armature.data.bones
    hand = bones[hand_name]
    along = (hand.tail_local - hand.head_local).normalized()
    thumb = next((mapping[b] for b in THUMB_BONES if b in mapping), None)
    candidates = [Vector((0.0, 0.0, 1.0)), Vector((1.0, 0.0, 0.0))]
    if thumb is not None:
        candidates.insert(0, bones[thumb].head_local - hand.head_local)
    for side in candidates:
        side = side - along * side.dot(along)
        if side.length > 1e-6:
            break
    z_axis = side.normalized()
    y_axis = z_axis.cross(along)
    matrix = Matrix.Identity(4)
    for row in range(3):
        matrix[row][0], matrix[row][1], matrix[row][2] = along[row], y_axis[row], z_axis[row]
    matrix.translation = hand.head_local + along * (GRIP_ALONG * hand.length)
    return hand_name, matrix


def _setup_prop(scene, coll, role, armature, hand_name, grip):
    from mathutils import Matrix

    obj = _object(scene, coll, role, "MESH", lambda: _mesh(role))
    _set_boxes(obj.data, PROP_BOXES[role])
    hand = armature.data.bones[hand_name]
    obj.parent = armature
    obj.parent_type = "BONE"
    obj.parent_bone = hand.name
    obj.matrix_parent_inverse = Matrix.Identity(4)
    # Child world = armature world @ pose bone @ (0, length, 0) @ basis. Solve the basis at
    # rest, so the offset holds in every pose; undo the armature's scale for world sizes.
    scale = sum(armature.matrix_world.to_scale()) / 3
    bone_tail = hand.matrix_local @ Matrix.Translation((0.0, hand.length, 0.0))
    obj.rotation_mode = "XYZ"
    obj.matrix_basis = bone_tail.inverted() @ grip @ Matrix.Scale(1.0 / scale, 4)
    return obj


def build(scene, armature=None) -> dict:
    """Build or refresh the Factorio render scene in ``scene``; returns ``{role: object}``.

    ``armature`` defaults to the scene's armature setting. The props are made only when the
    armature's right hand is mapped; otherwise any old props are removed. New props start
    hidden (:func:`show_prop`); existing props keep their visibility. Run it after the
    avatar is scaled to ``AVATAR_HEIGHT`` (props have fixed world sizes) and again whenever
    the armature's scale or the bone map changes.
    """
    from .look import set_visible

    coll = _collection(scene)
    built = {
        CAMERA: _setup_camera(scene, coll),
        SUN: _setup_sun(scene, coll),
        SHADOW_CATCHER: _setup_shadow_catcher(scene, coll),
    }
    armature = armature if armature is not None else armature_of(scene)
    if armature is not None:
        for view_layer in scene.view_layers:
            view_layer.update()  # current armature matrix_world for the props' world size
    grip = grip_matrix(armature) if armature is not None else None
    existing = own_objects(scene)
    for role in PROPS:
        if grip is None:
            if role in existing:
                _remove(existing[role])
            continue
        new = role not in existing
        built[role] = _setup_prop(scene, coll, role, armature, grip[0], grip[1])
        if new:
            set_visible(built[role], False)
    return built


def show_prop(scene, prop: str | None) -> None:
    """Show one prop (``GUN``, ``PICKAXE``) in the viewport and renders, hide the other;
    ``None`` hides both. An animation's prop is ``contract.animations.Animation.prop``."""
    from .look import set_visible

    if prop is not None and prop not in PROPS:
        raise KeyError(f"unknown prop {prop!r}")
    objects = own_objects(scene)
    for role in PROPS:
        if role in objects:
            set_visible(objects[role], role == prop)
