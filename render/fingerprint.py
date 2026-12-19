# SPDX-License-Identifier: GPL-3.0-or-later
"""Content fingerprint of what a render reads: the stamp's source token per unit.

A frame's pixels depend on the render scene and everything it reaches (objects, mesh and
shape-key data, materials, node trees, images and their files, the rig and its bone map,
constraints, drivers, world, render settings), on the tier's outfit look and on the action
that plays the animation. :func:`unit_sources` hashes exactly that, as three parts:

- **shared**: every ID reachable from the render scene through RNA pointers, walked
  generically (every property, so nothing is forgotten), plus the size and mtime of the
  files images and linked libraries read from outside the .blend, plus the material look
  (``render/toon.py``) when it isn't the default;
- **tier**: the look :func:`render.look.apply` puts on for that tier (or, with no look
  saved, the outfit objects' render visibility and shape-key values);
- **animation**: the action :func:`motion.actions.action_for` plays for (tier, animation),
  and the file's own pose (:func:`motion.actions.file_pose`) of every pose channel that
  action leaves unkeyed: the render puts those back to the file's pose before each unit.

What the render itself sets for each frame is left out of the shared part, so that Preview
Pose, a save, or a name change in the panel leaves the token alone: the armature's action
and its pose channels (hashed per animation instead), the armature's heading (the render
turns it to each direction; only its pose relative to that heading counts), the scene
frame and frame range, outfit and prop visibility, shape-key values, the extension's own
panel settings, selection, and derived values (world matrices, bounds, counts, loaded image
buffers). See decisions 0027 and 0029.

Needs bpy (imported inside functions, so plain pytest can import this module).
"""

import hashlib
import json
import math
import os
import posixpath

from . import look, toon
from . import scene as render_scene

#: Bump when the walk changes (what is hashed or how), so old stamps don't match by chance.
FINGERPRINT_VERSION = 2

#: Properties never hashed, on any struct: RNA bookkeeping, use counts, runtime state,
#: selection, previews. Names starting with ``select`` or ``users`` are skipped too.
SKIP = frozenset({
    "rna_type", "bl_rna", "id_data", "original", "session_uid", "is_evaluated", "tag",
    "is_runtime_data", "is_missing", "is_editmode", "is_editable", "is_library_indirect",
    "is_embedded_data", "use_fake_user", "use_extra_user", "preview", "override_library",
    "library_weak_reference", "asset_data", "name_full", "is_dirty", "depsgraph",
})
SKIP_PREFIXES = ("select", "users", "is_property_")

#: Scene properties of this extension left out: the panel's settings (names, folders,
#: workers, preview: not in the image) and the action per animation (hashed per animation).
#: Registered in ``ui/props.py`` and ``motion/props.py``; the scene's armature and the bone
#: map are hashed. Also matched as ID property names.
SCENE_SETTINGS = frozenset({"factorio_avatar_baker_output", "factorio_avatar_baker_preview",
                            "factorio_avatar_baker_actions"})

#: Per struct type (``bl_rna.identifier`` or a base type's): further properties not hashed.
SKIP_BY_TYPE = {
    # Derived from loc/rot/scale or from evaluated geometry (changes with the pose).
    "Object": {"matrix_world", "matrix_local", "matrix_basis", "bound_box", "dimensions",
               "mode", "children", "children_recursive"},
    # Evaluated pose results; the channels themselves are handled by the walker.
    "PoseBone": {"matrix", "matrix_basis", "matrix_channel", "head", "tail", "length"},
    # Loaded buffer state: changes once Blender loads or draws the image.
    "Image": {"pixels", "bindcode", "has_data", "depth", "size", "resolution", "channels",
              "is_float", "frame_duration", "render_slots", "packed_file", "packed_files",
              "is_dirty"},
    # Set per frame by the render, or only the viewport / UI / timeline; the panel's own
    # settings; the action per animation (hashed per animation).
    "Scene": {"objects", "frame_current", "frame_subframe", "frame_float",
              "frame_current_final", "frame_start", "frame_end", "frame_step",
              "use_preview_range", "frame_preview_start", "frame_preview_end",
              "lock_frame_selection_to_range", "show_subframe", "show_keys_from_selected_only",
              "tool_settings", "cursor", "transform_orientation_slots", "keying_sets",
              "keying_sets_all", "sync_mode", "use_audio_scrub", "safe_areas",
              *SCENE_SETTINGS},
    # Workbench / viewport shading: not Cycles' image.
    "View3DShading": {"wireframe_color_type"},
    "ViewLayer": {"objects", "active_layer_collection", "depsgraph"},
    "Collection": {"all_objects", "children_recursive"},
    "RenderSettings": {"filepath"},
    # Shape-key values: part of the tier (look); point data: hashed in bulk.
    "ShapeKey": {"value", "data", "points"},
    # Node editor layout.
    "Node": {"location", "location_absolute", "width", "height", "dimensions", "hide",
             "show_options", "show_preview", "show_texture"},
    "AnimData": {"action_suitable_slots"},
    # Geometry: hashed in bulk (attributes, weights) instead of per element.
    "Mesh": {"vertices", "edges", "loops", "polygons", "vertex_normals", "polygon_normals",
             "corner_normals", "loop_triangles", "loop_triangle_polygons", "uv_layers",
             "vertex_colors", "skin_vertices", "color_attributes", "attributes",
             "total_vert_sel", "total_edge_sel", "total_face_sel"},
    # Reached through pointers (Mesh.uv_layer_clone, active attribute...): bulk data again.
    "MeshUVLoopLayer": {"data", "uv", "vertex_selection", "edge_selection", "pin"},
    "MeshLoopColorLayer": {"data"},
    "Attribute": {"data"},
    "Curves": {"points", "curves", "position_data", "normals", "curve_offset_data",
               "attributes", "color_attributes"},
    "PointCloud": {"points", "position_data", "radius_data", "attributes",
                   "color_attributes"},
}

#: Attribute names that only the editors use (selection, hidden elements).
EDITOR_ATTRIBUTES = (".select", ".hide")

#: Transform channels of the armature's pose bones: hashed per animation, as the file's pose
#: of the channels its action leaves unkeyed (``motion.actions.POSE_CHANNELS``).
_POSE_CHANNELS = {"location", "rotation_quaternion", "rotation_euler", "rotation_axis_angle",
                  "scale"}
#: Custom property on the armature where the render remembers the file's pose
#: (``motion.actions.FILE_POSE``): hashed per animation through ``file_pose``.
_FILE_POSE = "fab_file_pose"
#: Custom properties hashed elsewhere or not at all: the outfit store (per tier), the file
#: pose (per animation) and the material look keys. The look counts through
#: :func:`look_part` (what the render applies), not as the raw keys: setting Original again
#: or the outline under Original writes them without changing a pixel.
_OWN_KEYS = frozenset({look.STORE_KEY, _FILE_POSE, toon.LOOK_KEY, toon.OUTLINE_KEY,
                       toon.APPLIED_KEY})
#: The armature's own transform: the render turns it; hashed as the heading-free matrix.
_ARMATURE_TRANSFORM = {"location", "rotation_euler", "rotation_quaternion",
                       "rotation_axis_angle", "rotation_mode"}
#: How the armature plays its action, with the defaults of animation data the render
#: creates (the armature has none until an action is first assigned, e.g. by Preview Pose).
_ARMATURE_PLAYBACK = {"action_extrapolation": "HOLD", "action_blend_type": "REPLACE",
                      "action_influence": 1.0, "use_nla": True, "use_tweak_mode": False}
#: Visibility the look (outfits) or the prop of the animation sets.
_VISIBILITY = {"hide_viewport", "hide_render"}

_MAX_DEPTH = 40
#: Decimals of the heading-free armature matrix (absorbs float noise of turning it).
_MATRIX_DECIMALS = 5

_ATTRIBUTE_FIELDS = {
    "FLOAT": ("value", 1, "f"), "INT": ("value", 1, "i"), "INT8": ("value", 1, "i"),
    "BOOLEAN": ("value", 1, "b"), "FLOAT_VECTOR": ("vector", 3, "f"),
    "FLOAT2": ("vector", 2, "f"), "FLOAT_COLOR": ("color", 4, "f"),
    "BYTE_COLOR": ("color", 4, "f"), "QUATERNION": ("value", 4, "f"),
    "INT32_2D": ("value", 2, "i"), "FLOAT4X4": ("value", 16, "f"),
}


#: String subtypes holding a file or folder path: hashed as :func:`normalise_path` gives them.
PATH_SUBTYPES = frozenset({"FILE_PATH", "DIR_PATH"})


def normalise_path(path: str, windows: bool | None = None) -> str:
    """``path`` in one spelling per file, so that rewriting it doesn't change the token.

    Blender on Windows saves ``//textures/skin.png`` as ``//textures\\skin.png``. Backslashes
    become ``/``; the blend-relative prefix ``//`` stays, with extra slashes and ``./`` after
    it dropped (``//\\textures``, ``///textures``, ``//./textures``); ``a//b``, ``a/./b`` and
    ``a/x/../b`` are collapsed. On Windows (``windows``, default: this system) paths ignore
    case, so they are lowercased."""
    if not path:
        return path
    if windows is None:
        windows = os.name == "nt"
    relative = path.startswith("//")
    body = (path[2:] if relative else path).replace("\\", "/")
    if relative:
        body = body.lstrip("/")
    body = posixpath.normpath(body) if body else body
    if relative:
        body = "//" + (body.lstrip("/") if body != "." else "")
    if windows:
        body = body.lower()
    return body


def _sha(data) -> str:
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def _type_names(struct):
    """``bl_rna`` identifiers of ``struct``'s type and its bases (``Object``, ``Node``...)."""
    names = []
    rna = struct.bl_rna
    while rna is not None:
        names.append(rna.identifier)
        rna = rna.base
    return names


def _id_key(block) -> str:
    library = normalise_path(block.library.filepath) if block.library else ""
    return f"{block.id_type}:{block.name}:{library}"


def _plain(value):
    """An RNA value as JSON-able data (arrays and matrices as nested lists)."""
    if isinstance(value, (bool, int, str)) or value is None:
        return value
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    if isinstance(value, bytes):
        return _sha(value)
    try:
        return [_plain(item) for item in value]
    except TypeError:
        return repr(value)


def _foreach(collection, prop: str, count: int, kind: str) -> bytes:
    """``collection.foreach_get(prop)`` as bytes (``count`` values per item)."""
    import numpy as np

    dtype = {"f": np.float32, "i": np.int32, "b": np.bool_}[kind]
    data = np.empty(len(collection) * count, dtype=dtype)
    try:
        collection.foreach_get(prop, data)
    except (TypeError, RuntimeError):
        values = [0] * (len(collection) * count)
        collection.foreach_get(prop, values)
        return json.dumps(values).encode()
    return data.tobytes()


class Walker:
    """Hashes IDs and everything they own, generically over RNA properties.

    A pointer to another ID adds that ID to the queue (hashed once, by itself); a pointer to
    a struct of another ID, or one seen before, is written as its path. ``skip_ids`` are
    IDs written by name only (their content is a per-unit part)."""

    def __init__(self, context):
        self.ctx = context
        self.queue = []
        self.seen_ids = {}
        self.skip_ids = set()
        self.files = set()

    # --- IDs --------------------------------------------------------------------------

    def reach(self, block):
        if block is None:
            return None
        key = _id_key(block)
        if key not in self.seen_ids and key not in self.skip_ids:
            self.seen_ids[key] = None
            self.queue.append(block)
        return key

    def run(self) -> dict:
        """Hash every queued ID (and what they reach): ``{id key: digest}``."""
        while self.queue:
            block = self.queue.pop()
            self.seen_ids[_id_key(block)] = self.hash_id(block)
        return self.seen_ids

    def hash_id(self, block) -> str:
        out = []
        self.visited = set()
        self.walk(block, block, out, 0)
        self.extra(block, out)
        return _sha(json.dumps(out, separators=(",", ":")))

    # --- structs ----------------------------------------------------------------------

    def walk(self, struct, owner, out, depth):
        if depth > _MAX_DEPTH:
            out.append("<deep>")
            return
        types = _type_names(struct)
        self.visited.add((struct.as_pointer(), types[0]))
        skip = set()
        for name in types:
            skip |= SKIP_BY_TYPE.get(name, set())
        skip |= self.ctx.skip_for(struct, types)
        for prop in struct.bl_rna.properties:
            name = prop.identifier
            if name in SKIP or name in skip or name.startswith(SKIP_PREFIXES):
                continue
            try:
                value = getattr(struct, name)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                continue
            out.append(name)
            if prop.type == "POINTER":
                self.pointer(value, owner, out, depth)
            elif prop.type == "COLLECTION" and name == "keyframe_points":
                out.append(_keyframes(value))
            elif prop.type == "COLLECTION":
                items = []
                for item in value:
                    self.pointer(item, owner, items, depth)
                out.append(items)
            elif prop.type == "STRING" and getattr(prop, "subtype", "") in PATH_SUBTYPES:
                out.append(normalise_path(value))
            else:
                out.append(_plain(value))
        self.id_properties(struct, out)

    def pointer(self, value, owner, out, depth):
        import bpy

        if value is None:
            out.append(None)
        elif isinstance(value, bpy.types.ID):
            if value.is_embedded_data and _visit_key(value) not in self.visited:
                inner = []  # owned (material / world / scene node tree): walked in place
                self.walk(value, owner, inner, depth + 1)
                out.append(inner)
            else:
                out.append(["id", self.reach(value)])
        elif not isinstance(value, bpy.types.bpy_struct):
            out.append(_plain(value))
        elif value.id_data is not None and value.id_data != owner \
                and not getattr(value.id_data, "is_embedded_data", False):
            out.append(["ref", self.reach(value.id_data), _path(value)])
        elif _visit_key(value) in self.visited:
            out.append(["ref", _path(value)])
        else:
            inner = []
            self.walk(value, owner, inner, depth + 1)
            out.append(inner)

    def id_properties(self, struct, out):
        """Custom properties (``struct["name"]``), but not the extension's panel settings
        nor ``_OWN_KEYS`` (outfit store, file pose, material look keys)."""
        try:
            keys = sorted(struct.keys())
        except (TypeError, AttributeError):
            return
        props = []
        registered = struct.bl_rna.properties
        for key in keys:
            # Registered properties (Cycles', ours) are walked above; their storage only
            # appears here once written, so it would differ between sessions.
            if key in SCENE_SETTINGS or key in _OWN_KEYS or key in registered:
                continue
            value = struct[key]
            if hasattr(value, "to_dict"):
                # A group is add-on storage (registered groups are walked above); Blender
                # adds some on load (e.g. a camera's old "cycles" group).
                continue
            if hasattr(value, "to_list"):
                value = value.to_list()
            props.append([key, _plain(value)])
        if props:
            out.append(["props", props])

    # --- bulk data and files -----------------------------------------------------------

    def extra(self, block, out):
        import bpy

        if isinstance(block, (bpy.types.Mesh, bpy.types.Curves, bpy.types.PointCloud)):
            out.append(["attributes", _attributes(block.attributes)])
        if isinstance(block, bpy.types.Mesh):
            out.append(["faces", _sha(_foreach(block.polygons, "loop_start", 1, "i"))])
            out.append(["weights", _weights(block)])
        if isinstance(block, bpy.types.Key):
            out.append(["points", [[k.name, _sha(_foreach(k.data, "co", 3, "f"))]
                                   for k in block.key_blocks
                                   if len(k.data) and hasattr(k.data[0], "co")]])
        if isinstance(block, bpy.types.Image):
            out.append(["image", self.image_data(block)])
        if isinstance(block, bpy.types.Library):
            path = bpy.path.abspath(block.filepath)
            out.append(["file", _stat(path)])
        if block == self.ctx.armature:
            out.append(["heading_free_matrix", self.ctx.heading_free_matrix()])
            out.append(["playback", self.armature_playback(block)])

    def armature_playback(self, armature):
        """The armature's animation data without the action the render assigns: playback
        settings, NLA tracks and drivers; no animation data = the defaults."""
        data = armature.animation_data
        row = [_plain(getattr(data, name) if data is not None else default)
               for name, default in _ARMATURE_PLAYBACK.items()]
        for name in ("nla_tracks", "drivers"):
            items = []
            for item in getattr(data, name, ()) if data is not None else ():
                self.pointer(item, armature, items, 1)
            row.append(items)
        return row

    def image_data(self, image):
        import bpy

        if image.packed_file is not None:
            return [_sha(packed.packed_file.data) for packed in image.packed_files] \
                if len(image.packed_files) else [_sha(image.packed_file.data)]
        if image.source in {"FILE", "SEQUENCE", "TILED"} and image.filepath:
            return _stat(bpy.path.abspath(image.filepath, library=image.library))
        return None


def _visit_key(struct):
    """Nested structs can share their owner's address (``Scene.eevee``), so the type counts."""
    return struct.as_pointer(), struct.bl_rna.identifier


def _path(struct) -> str:
    try:
        return struct.path_from_id()
    except (ValueError, TypeError, AttributeError, RuntimeError):
        return struct.bl_rna.identifier


def _stat(path) -> str:
    """Size and mtime of a file read from outside the .blend (not its path: moving the whole
    project folder keeps the frames). Missing counts too."""
    try:
        st = os.stat(path)
    except OSError:
        return "missing"
    return f"{st.st_size}|{st.st_mtime_ns}"


def _attributes(attributes):
    rows = []
    for attr in sorted(attributes, key=lambda a: a.name):
        if attr.name.startswith(EDITOR_ATTRIBUTES):
            continue
        row = [attr.name, attr.domain, attr.data_type]
        field = _ATTRIBUTE_FIELDS.get(attr.data_type)
        if field is not None:
            row.append(_sha(_foreach(attr.data, *field)))
        elif attr.data_type == "STRING":
            row.append(_sha(json.dumps([item.value for item in attr.data])))
        rows.append(row)
    return rows


#: Keyframe values hashed in bulk: (property, values per key, kind). Enums read as ints.
_KEYFRAME_FIELDS = (
    ("co", 2, "f"), ("handle_left", 2, "f"), ("handle_right", 2, "f"), ("amplitude", 1, "f"),
    ("back", 1, "f"), ("period", 1, "f"), ("interpolation", 1, "i"), ("easing", 1, "i"),
    ("handle_left_type", 1, "i"), ("handle_right_type", 1, "i"), ("type", 1, "i"),
)


def _keyframes(points) -> list:
    """An F-curve's keys, a few bulk reads instead of a walk per key."""
    rows = [len(points)]
    for name, count, kind in _KEYFRAME_FIELDS:
        try:
            rows.append(_sha(_foreach(points, name, count, kind)))
        except (TypeError, RuntimeError, AttributeError):
            rows.append(_sha(json.dumps([_plain(getattr(p, name)) for p in points])))
    return rows


def _weights(mesh):
    """Vertex-group weights (not an attribute in Blender's API)."""
    digest = hashlib.sha256()
    for vertex in mesh.vertices:
        for group in vertex.groups:
            digest.update(f"{vertex.index},{group.group},{group.weight!r};".encode())
    return digest.hexdigest()


# --- what the render sets ---------------------------------------------------------------


class Context:
    """The render scene's armature and its outfit and prop objects: what the generic walk
    leaves out."""

    def __init__(self, scene):
        self.scene = scene
        self.armature = render_scene.armature_of(scene)
        own = render_scene.own_objects(scene)
        props = {own[role] for role in render_scene.PROPS if role in own}
        self.visibility_set = {obj.as_pointer() for obj in
                               list(look.outfit_objects(scene).values()) + list(props)}

    def skip_for(self, struct, types) -> set:
        if "Object" in types:
            skip = set()
            if struct.as_pointer() in self.visibility_set:
                skip |= _VISIBILITY
            if struct == self.armature:
                skip |= _ARMATURE_TRANSFORM | {"animation_data"}
            return skip
        if "PoseBone" in types and struct.id_data == self.armature:
            return _POSE_CHANNELS
        return set()

    def heading_free_matrix(self):
        """The armature's world matrix with its heading turned back to north: the render
        turns the armature about the world Z axis to each direction, so its heading before
        the render (e.g. left by Preview Pose) doesn't change any frame."""
        from mathutils import Matrix

        from ..motion.actions import PoseError, Rig
        from .passes import PassError, heading_deg

        matrix = self.armature.matrix_world.copy()
        try:
            forward = matrix.to_3x3() @ Rig(self.armature).frame.col[1]
            heading = heading_deg(forward.x, forward.y)
        except (PoseError, PassError, KeyError, ValueError, AttributeError):
            heading = 0.0  # unmapped rig: the whole matrix counts
        matrix = Matrix.Rotation(math.radians(heading), 4, "Z") @ matrix
        return [[round(v, _MATRIX_DECIMALS) + 0.0 for v in row] for row in matrix]


# --- the parts ---------------------------------------------------------------------------


def unit_actions(scene):
    """``{(tier, animation): action or None}``: the action each animation plays (the user's
    pick, else the built-in one; ``None`` when the built-in one isn't made yet). Nothing is
    created."""
    from ..contract.animations import TIERS
    from ..motion import poses
    from ..motion.actions import chosen_action, find_builtin_action, gun_hold

    armature = render_scene.armature_of(scene)
    hold = gun_hold(scene)
    found = {}
    for t in TIERS:
        for anim in t.animations:
            action = chosen_action(scene, anim.name)
            if action is None and armature is not None:
                action = find_builtin_action(armature, poses.builtin_key(t.id, anim.name, hold))
            found[(t.id, anim.name)] = action
    return found


def pose_part(pose, keyed) -> str:
    """The file's pose (``motion.actions.file_pose``) of every pose channel not in ``keyed``
    (``{(bone, channel, index)}``, ``None``: none keyed)."""
    keyed = keyed or set()
    rows = []
    for bone, channels in sorted(pose.items()):
        for channel, values in sorted(channels.items()):
            rows.append([bone, channel, [None if (bone, channel, i) in keyed else repr(v)
                                         for i, v in enumerate(values)]])
    return _sha(json.dumps(rows))


def not_made_part(scene, tier_id, animation_name) -> str:
    """The animation part of a built-in action not made yet. Names the key when it isn't
    the plain (pistol) one, so switching the gun hold re-renders a gun animation even
    before its action is made; the plain text is kept so older stamps still match."""
    from ..motion import poses
    from ..motion.actions import gun_hold

    key = poses.builtin_key(tier_id, animation_name, gun_hold(scene))
    if key == poses.builtin_key(tier_id, animation_name):
        return "built-in, not made yet"
    return f"built-in {key}, not made yet"


def tier_part(scene, tier_id) -> str:
    """What the outfit objects look like when the render puts on ``tier_id``'s look
    (:func:`render.look.apply`): per object, shown or not and each shape-key value. With no
    look saved (nor No armor's), the objects as they are: render visibility and values."""
    try:
        resolved = look.resolve(look.load(scene), tier_id)
    except (ValueError, KeyError):
        return _sha(json.dumps(["unreadable", str(scene.get(look.STORE_KEY))]))
    rows = []
    for name, obj in sorted(look.outfit_objects(scene).items()):
        keys = getattr(obj.data, "shape_keys", None)
        blocks = keys.key_blocks if keys is not None else ()
        if resolved is None:
            shown = not obj.hide_render
            values = [[k.name, repr(k.value)] for k in blocks]
        else:
            shown = name in resolved["visible"]
            saved = resolved["shape_keys"].get(name, {})
            values = [[k.name, repr(float(saved.get(k.name, 0.0)))] for k in blocks]
        rows.append([name, shown, values])
    return _sha(json.dumps(rows))


def look_part(scene):
    """The material look the render applies (``render/toon.sync`` in ``passes.setup``), or
    None for the default (original materials), which leaves the token as it was before the
    look had a panel control."""
    want = toon.setting(scene)
    return None if want == toon.wanted(toon.DEFAULT_LOOK, False) else want


def unit_sources(scene):
    """``source(unit) -> str`` for ``workers.start_render``: shared + tier + animation part.
    Call it after saving; it reads the open file's data."""
    from ..motion.actions import file_pose, keyed_channels

    actions = unit_actions(scene)
    used = {a for a in actions.values() if a is not None}
    ctx = Context(scene)

    walker = Walker(ctx)
    for action in used:
        walker.skip_ids.add(_id_key(action))
    walker.reach(scene)
    shared = _sha(json.dumps(sorted(walker.run().items())))
    material_look = look_part(scene)
    if material_look is not None:
        shared = _sha(json.dumps([shared, material_look]))

    action_hashes = {}
    for action in used:
        part = Walker(ctx)
        part.reach(action)
        action_hashes[action] = _sha(json.dumps(sorted(part.run().items())))

    # The render puts every channel the action doesn't key back to the file's pose; a
    # built-in not made yet keys nothing known yet, so all of the pose counts.
    pose = file_pose(ctx.armature) if ctx.armature is not None else {}
    pose_hashes = {action: pose_part(pose, keyed_channels(action))
                   for action in used | {None}}

    tiers = {}

    def source(unit) -> str:
        if unit.tier not in tiers:
            tiers[unit.tier] = tier_part(scene, unit.tier)
        action = actions.get((unit.tier, unit.animation))
        if action is not None:
            anim_part = action_hashes[action]
        else:
            anim_part = not_made_part(scene, unit.tier, unit.animation)
        return _sha(json.dumps([FINGERPRINT_VERSION, shared, tiers[unit.tier], anim_part,
                                pose_hashes[action]]))[:32]

    return source
