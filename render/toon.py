# SPDX-License-Identifier: GPL-3.0-or-later
"""Material look: "Original materials" or "Clean toon" (design/features/render.md).

Clean toon swaps every material of every outfit object (``render/look.outfit_objects``)
for a toon copy that shares one node group: base colour (texture × tint), alpha clip,
three-band shading against the fixed sun, backface culling off. With the outline on, each
outfit mesh also gets an inverted hull (a Solidify modifier, about 1 px at sprite scale)
drawn with a dark outline material.

Switching back restores the original materials exactly: they are never edited, only
taken out of their slots. Where a slot was swapped, the original is kept in an ID custom
property (``RECORD_KEY``) on the slot's owner (the object for an object-linked slot, else
its data), which also keeps it in a saved .blend. Slots added for the outline are counted
in ``ADDED_KEY`` on the mesh and popped again; the toon and outline materials and node
groups (``fab_own``) are deleted once unused.

The wanted look is a scene setting (``LOOK_KEY``, ``OUTLINE_KEY``); what is applied now
is ``APPLIED_KEY``. :func:`sync` makes the scene match the setting and does nothing when it
already does, so ``render/passes.setup`` calls it before every frame.

Pure helpers (setting, band table, texture choice, outline thickness) have no bpy; the
rest imports ``bpy`` inside functions so plain pytest can import this module.
"""

import json
import re

from ..contract.camera import PIXELS_PER_METRE, SUN_DIRECTION
from .look import OWN_OBJECT_KEY, outfit_objects

ORIGINAL = "original"
CLEAN_TOON = "clean_toon"
#: Look ids in UI order, with their labels.
LOOKS = {ORIGINAL: "Original materials", CLEAN_TOON: "Clean toon"}
DEFAULT_LOOK = ORIGINAL

#: Scene custom properties: the wanted look, the outline toggle, the look applied now.
LOOK_KEY = "fab_material_look"
OUTLINE_KEY = "fab_outline"
APPLIED_KEY = "fab_material_applied"
#: On a slot owner (object or data): ``{slot index: original material}``.
RECORD_KEY = "fab_toon_slots"
#: On a mesh: how many material slots the toon look appended (popped on restore).
ADDED_KEY = "fab_toon_added"
#: On a mesh with an outline: the slot count before the outline slots (the material offset).
OUTLINE_SLOTS_KEY = "fab_toon_outline"

#: ``fab_own`` roles of the extension's material blocks.
TOON_ROLE = "toon"
OUTLINE_ROLE = "outline"
TOON_GROUP_ROLE = "toon_group"
OUTLINE_GROUP_ROLE = "outline_group"
#: Toon/outline materials point at their original here (None: the stand-in for no material).
SOURCE_KEY = "fab_toon_of"
NAMES = {
    TOON_GROUP_ROLE: "FAB Clean Toon",
    OUTLINE_GROUP_ROLE: "FAB Toon Outline",
    TOON_ROLE: "FAB Toon",
    OUTLINE_ROLE: "FAB Outline",
}
#: Where the VRM add-on stores its material settings (custom property, see is_source_outline).
VRM_EXTENSION_KEY = "vrm_addon_extension"
#: Name of the Solidify modifier that makes the outline hull.
OUTLINE_MODIFIER = "FAB Outline"

#: Shading bands: (start of the band on the half-Lambert scale 0..1, brightness).
#: Half-Lambert = dot(normal, towards sun) / 2 + 1/2; the sun is ``SUN_DIRECTION``.
BANDS = ((0.0, 0.62), (0.42, 0.82), (0.62, 1.0))
#: Alpha below this is cut (clip), at or above it is opaque.
ALPHA_CLIP = 0.5
#: Outline width in sprite pixels and its colour as a fraction of the base colour.
OUTLINE_PX = 1.0
OUTLINE_SHADE = 0.1
#: Colour of a slot with no material (Blender's default surface) and when nothing is known.
DEFAULT_COLOUR = (0.8, 0.8, 0.8, 1.0)

#: Words in an image node's name/label or image name that mark the base colour texture,
#: and words that mark another map (normal, emission, matcap, ...). Matched as whole words
#: (see :func:`words`).
BASE_WORDS = ("base", "main", "diffuse", "albedo", "lit", "color", "colour", "col",
              "basecolor", "maintex", "d")
OTHER_WORDS = ("normal", "nrm", "bump", "height", "emission", "emissive", "emit", "shade",
               "shadow", "rim", "matcap", "sphere", "toon", "mask", "spec", "specular",
               "rough", "roughness", "metal", "metallic", "ao", "occlusion", "outline", "n")


class ToonError(ValueError):
    """An unknown look id."""


# --- pure helpers --------------------------------------------------------------------------


def check_look(look_id):
    if look_id not in LOOKS:
        raise ToonError(f"unknown look {look_id!r}; known: {', '.join(LOOKS)}")
    return look_id


def wanted(look_id, outline):
    """The applied-state value for a setting. The outline only exists with clean toon."""
    check_look(look_id)
    return {"look": look_id, "outline": bool(outline) and look_id == CLEAN_TOON}


def encode_state(state):
    return json.dumps(state, sort_keys=True, separators=(",", ":"))


def decode_state(text):
    """Stored applied state; missing or unreadable text means the original materials."""
    try:
        data = json.loads(text) if text else None
        return wanted(data["look"], data["outline"])
    except (ValueError, TypeError, KeyError):
        return wanted(ORIGINAL, False)


def band(half_lambert):
    """Brightness of the band ``half_lambert`` (0..1) falls in."""
    value = BANDS[0][1]
    for start, brightness in BANDS:
        if half_lambert >= start:
            value = brightness
    return value


def outline_thickness(object_scale):
    """Solidify thickness (object units) for an ``OUTLINE_PX`` outline at sprite scale.
    ``object_scale`` is the object's world scale (mean of its axes)."""
    scale = abs(object_scale) or 1.0
    return OUTLINE_PX / PIXELS_PER_METRE / scale


def words(*texts):
    """Lower-case words of names, split on non-letters, with and without splitting on
    lower→upper case changes too ("MatCap" gives "matcap", "mat" and "cap")."""
    out = set()
    for text in texts:
        if not text:
            continue
        out.update(w for w in re.split(r"[^a-z]+", text.lower()) if w)
        text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
        out.update(w for w in re.split(r"[^a-z]+", text.lower()) if w)
    return out


def texture_score(*texts):
    """How much an image node looks like the base colour texture: < 0 another map, 0 no
    hint, > 0 base colour words."""
    found = words(*texts)
    if found & set(OTHER_WORDS):
        return -1
    return len(found & set(BASE_WORDS))


# --- reading an original material (needs Blender) -----------------------------------------


def _upstream(socket, accept, limit=64):
    """First node upstream of ``socket`` (breadth first) for which ``accept(node)``."""
    seen = set()
    queue = [link.from_node for link in socket.links]
    while queue and len(seen) < limit:
        node = queue.pop(0)
        if node.name in seen:
            continue
        seen.add(node.name)
        if accept(node):
            return node
        for sock in node.inputs:
            queue.extend(link.from_node for link in sock.links)
    return None


def _is_image(node):
    return node.type == "TEX_IMAGE" and node.image is not None


def _output_node(tree):
    outputs = [n for n in tree.nodes if n.type == "OUTPUT_MATERIAL"]
    for node in outputs:
        if node.is_active_output:
            return node
    return outputs[0] if outputs else None


def _principled(tree):
    output = _output_node(tree)
    if output is not None:
        node = _upstream(output.inputs["Surface"], lambda n: n.type == "BSDF_PRINCIPLED")
        if node is not None:
            return node
    return next((n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def _best_image(tree):
    """The image node that looks most like a base colour texture, or None."""
    best, best_score = None, -1
    for node in tree.nodes:
        if not _is_image(node) or node.image.colorspace_settings.is_data:
            continue
        score = texture_score(node.name, node.label, node.image.name)
        if score > best_score:
            best, best_score = node, score
    return best


def base_colour(material):
    """What the toon copy draws: ``{"image", "uv_map", "interpolation", "tint", "alpha",
    "alpha_from_image"}`` read from ``material`` (never changed).

    Principled BSDF first: the image upstream of Base Color (tint white), else its colour;
    Alpha its value. Otherwise the image node that looks most like a base colour texture by
    name. The image's alpha is used only where the original links that image's Alpha output;
    an unlinked Principled Alpha scales it.
    """
    info = {"image": None, "uv_map": "", "interpolation": "Linear",
            "tint": tuple(material.diffuse_color), "alpha": 1.0, "alpha_from_image": False}
    # use_nodes is deprecated in 5.0 (always on there): read only if present.
    tree = material.node_tree if getattr(material, "use_nodes", True) else None
    if tree is None:
        return info
    image_node = None
    principled = _principled(tree)
    if principled is not None:
        base = principled.inputs["Base Color"]
        alpha = principled.inputs["Alpha"]
        if not alpha.is_linked:  # a linked socket's own value is unused
            info["alpha"] = float(alpha.default_value)
        if base.is_linked:
            image_node = _upstream(base, _is_image)
            if image_node is not None:
                info["tint"] = (1.0, 1.0, 1.0, 1.0)
        else:
            info["tint"] = tuple(base.default_value)
    else:
        image_node = _best_image(tree)
        if image_node is not None:
            info["tint"] = (1.0, 1.0, 1.0, 1.0)
    if image_node is not None:
        info["image"] = image_node.image
        info["interpolation"] = image_node.interpolation
        info["alpha_from_image"] = image_node.outputs["Alpha"].is_linked
        uv = _upstream(image_node.inputs["Vector"], lambda n: n.type == "UVMAP")
        info["uv_map"] = uv.uv_map if uv is not None else ""
    return info


# --- building the materials (needs Blender) ------------------------------------------------


def _own_blocks(collection, role):
    return [block for block in collection if block.get(OWN_OBJECT_KEY) == role]


def _socket(node, identifier):
    return next(s for s in node.inputs if s.identifier == identifier)


def _new_group(role, inputs):
    """A fresh node group (an old one of the role is rebuilt in place, keeping its name)."""
    import bpy

    old = _own_blocks(bpy.data.node_groups, role)
    group = old[0] if old else bpy.data.node_groups.new(NAMES[role], "ShaderNodeTree")
    group[OWN_OBJECT_KEY] = role
    group.nodes.clear()
    group.interface.clear()
    for name, socket_type, default in inputs:
        sock = group.interface.new_socket(name, in_out="INPUT", socket_type=socket_type)
        sock.default_value = default
    group.interface.new_socket("Shader", in_out="OUTPUT", socket_type="NodeSocketShader")
    return group


def _math(nodes, operation, a=None, b=None):
    node = nodes.new("ShaderNodeMath")
    node.operation = operation
    for index, value in ((0, a), (1, b)):
        if isinstance(value, (int, float)):
            node.inputs[index].default_value = value
    return node


def toon_group():
    """The shared node group: Color × Tint, banded against the sun, alpha clip, shown to
    camera rays only (emission off for other rays: it lights nothing, still casts shadows)."""
    group = _new_group(TOON_GROUP_ROLE, (
        ("Color", "NodeSocketColor", DEFAULT_COLOUR),
        ("Alpha", "NodeSocketFloat", 1.0),
        ("Tint", "NodeSocketColor", (1.0, 1.0, 1.0, 1.0)),
    ))
    nodes, links = group.nodes, group.links
    inp = nodes.new("NodeGroupInput")
    out = nodes.new("NodeGroupOutput")
    geometry = nodes.new("ShaderNodeNewGeometry")
    dot = nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = SUN_DIRECTION
    links.new(geometry.outputs["Normal"], dot.inputs[0])
    half = _math(nodes, "MULTIPLY_ADD", None, 0.5)
    half.inputs[2].default_value = 0.5
    links.new(dot.outputs["Value"], half.inputs[0])
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    elements = ramp.color_ramp.elements
    while len(elements) < len(BANDS):
        elements.new(1.0)
    for element, (start, value) in zip(elements, BANDS, strict=True):
        element.position = start
        element.color = (value, value, value, 1.0)
    links.new(half.outputs[0], ramp.inputs["Fac"])
    tinted = nodes.new("ShaderNodeVectorMath")
    tinted.operation = "MULTIPLY"
    links.new(inp.outputs["Color"], tinted.inputs[0])
    links.new(inp.outputs["Tint"], tinted.inputs[1])
    shaded = nodes.new("ShaderNodeVectorMath")
    shaded.operation = "MULTIPLY"
    links.new(tinted.outputs[0], shaded.inputs[0])
    links.new(ramp.outputs["Color"], shaded.inputs[1])
    path = nodes.new("ShaderNodeLightPath")
    emission = nodes.new("ShaderNodeEmission")
    links.new(shaded.outputs[0], emission.inputs["Color"])
    links.new(path.outputs["Is Camera Ray"], emission.inputs["Strength"])
    clip = _math(nodes, "GREATER_THAN", None, ALPHA_CLIP - 1e-4)
    links.new(inp.outputs["Alpha"], clip.inputs[0])
    transparent = nodes.new("ShaderNodeBsdfTransparent")
    mix = nodes.new("ShaderNodeMixShader")
    links.new(clip.outputs[0], mix.inputs["Fac"])
    links.new(transparent.outputs[0], mix.inputs[1])
    links.new(emission.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], out.inputs["Shader"])
    return group


def outline_group():
    """The outline: dark base colour on the hull's inner side, seen by camera rays only;
    clear where the hull faces the camera (it covers the body there) and where alpha clips."""
    group = _new_group(OUTLINE_GROUP_ROLE, (
        ("Color", "NodeSocketColor", DEFAULT_COLOUR),
        ("Alpha", "NodeSocketFloat", 1.0),
    ))
    nodes, links = group.nodes, group.links
    inp = nodes.new("NodeGroupInput")
    out = nodes.new("NodeGroupOutput")
    dark = nodes.new("ShaderNodeVectorMath")
    dark.operation = "SCALE"
    dark.inputs["Scale"].default_value = OUTLINE_SHADE
    links.new(inp.outputs["Color"], dark.inputs[0])
    emission = nodes.new("ShaderNodeEmission")
    links.new(dark.outputs[0], emission.inputs["Color"])
    geometry = nodes.new("ShaderNodeNewGeometry")
    path = nodes.new("ShaderNodeLightPath")
    front = _math(nodes, "SUBTRACT", 1.0)
    links.new(geometry.outputs["Backfacing"], front.inputs[1])
    shown = _math(nodes, "MULTIPLY")
    links.new(front.outputs[0], shown.inputs[0])
    links.new(path.outputs["Is Camera Ray"], shown.inputs[1])
    clip = _math(nodes, "GREATER_THAN", None, ALPHA_CLIP - 1e-4)
    links.new(inp.outputs["Alpha"], clip.inputs[0])
    visible = _math(nodes, "MULTIPLY")
    links.new(shown.outputs[0], visible.inputs[0])
    links.new(clip.outputs[0], visible.inputs[1])
    transparent = nodes.new("ShaderNodeBsdfTransparent")
    mix = nodes.new("ShaderNodeMixShader")
    links.new(visible.outputs[0], mix.inputs["Fac"])
    links.new(transparent.outputs[0], mix.inputs[1])
    links.new(emission.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], out.inputs["Shader"])
    return group


def _material(role, source, group):
    """A toon or outline material for ``source`` (an original material, or None for an
    empty slot / a mesh without materials), drawing through ``group``."""
    import bpy

    info = base_colour(source) if source is not None else {
        "image": None, "uv_map": "", "interpolation": "Linear", "tint": DEFAULT_COLOUR,
        "alpha": 1.0, "alpha_from_image": False}
    label = source.name if source is not None else "Default"
    mat = bpy.data.materials.new(f"{NAMES[role]} {label}"[:63])
    mat[OWN_OBJECT_KEY] = role
    if source is not None:
        mat[SOURCE_KEY] = source
    mat.use_nodes = True
    mat.use_backface_culling = False
    if hasattr(mat, "use_backface_culling_shadow"):
        mat.use_backface_culling_shadow = False
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "DITHERED"  # EEVEE: clipped alpha from the shader
    try:
        mat.cycles.emission_sampling = "NONE"  # the emission is for camera rays only
    except (AttributeError, TypeError):
        pass
    tint = info["tint"]
    shade = 1.0 if role == TOON_ROLE else OUTLINE_SHADE
    mat.diffuse_color = tuple(c * shade for c in tint[:3]) + (1.0,)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    node = nodes.new("ShaderNodeGroup")
    node.node_tree = group
    links.new(node.outputs["Shader"], out.inputs["Surface"])
    alpha = info["alpha"]
    node.inputs["Alpha"].default_value = alpha
    if info["image"] is None:
        node.inputs["Color"].default_value = tuple(tint[:3]) + (1.0,)
        if "Tint" in node.inputs:
            node.inputs["Tint"].default_value = (1.0, 1.0, 1.0, 1.0)
        return mat
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = info["image"]
    tex.interpolation = info["interpolation"]
    if info["uv_map"]:
        uv = nodes.new("ShaderNodeUVMap")
        uv.uv_map = info["uv_map"]
        links.new(uv.outputs["UV"], tex.inputs["Vector"])
    links.new(tex.outputs["Color"], node.inputs["Color"])
    if "Tint" in node.inputs:
        node.inputs["Tint"].default_value = tuple(tint[:3]) + (1.0,)
    if info["alpha_from_image"]:
        scale = _math(nodes, "MULTIPLY", None, alpha)
        links.new(tex.outputs["Alpha"], scale.inputs[0])
        links.new(scale.outputs[0], node.inputs["Alpha"])
    return mat


class _Builder:
    """Toon and outline materials made during one switch, one per original material."""

    def __init__(self):
        self.groups = {}
        self.made = {}

    def get(self, role, source):
        key = (role, None if source is None else source.as_pointer())
        if key not in self.made:
            group_role = TOON_GROUP_ROLE if role == TOON_ROLE else OUTLINE_GROUP_ROLE
            if group_role not in self.groups:
                self.groups[group_role] = (toon_group() if role == TOON_ROLE
                                           else outline_group())
            self.made[key] = _material(role, source, self.groups[group_role])
        return self.made[key]


# --- switching (needs Blender) -------------------------------------------------------------


def _editable(block):
    return block is not None and block.library is None


def _owner(obj, slot):
    return obj if slot.link == "OBJECT" else obj.data


def _record(owner, create=False):
    if RECORD_KEY not in owner:
        if not create:
            return None
        owner[RECORD_KEY] = {}
    return owner[RECORD_KEY]


def is_source_outline(material):
    """A material the VRM add-on made for its own outline hull (read from its stored data,
    so with or without the add-on). Clean toon draws it like the toon outline."""
    ext = material.get(VRM_EXTENSION_KEY)
    try:
        return bool(ext["mtoon1"]["is_outline_material"])
    except (KeyError, TypeError):
        return False


def _is_own(material):
    return material is not None and OWN_OBJECT_KEY in material


def _world_scale(obj):
    scale = obj.matrix_world.to_scale()
    return sum(abs(s) for s in scale) / 3.0


def _to_toon(scene, outline):
    builder = _Builder()
    objects = [obj for obj in outfit_objects(scene).values()
               if _editable(obj) and _editable(obj.data) and hasattr(obj.data, "materials")]
    meshes_done = set()
    for obj in objects:
        mesh = obj.data
        if obj.type == "MESH" and mesh.as_pointer() not in meshes_done:
            meshes_done.add(mesh.as_pointer())
            if ADDED_KEY not in mesh and len(mesh.materials) == 0:
                # No material: Blender's default surface. Give it a toon slot too.
                mesh.materials.append(builder.get(TOON_ROLE, None))
                mesh[ADDED_KEY] = 1
        for index, slot in enumerate(obj.material_slots):
            owner = _owner(obj, slot)
            record = _record(owner, create=True)
            key = str(index)
            if key in record or _is_own(slot.material) or slot.material is None:
                continue
            record[key] = slot.material
            role = OUTLINE_ROLE if is_source_outline(slot.material) else TOON_ROLE
            slot.material = builder.get(role, slot.material)
        if outline and obj.type == "MESH":
            _add_outline(obj, builder)


def _original(obj, index):
    slot = obj.material_slots[index]
    record = _record(_owner(obj, slot))
    if record is not None and str(index) in record:
        return record[str(index)]
    material = slot.material
    if _is_own(material):
        return material.get(SOURCE_KEY)
    return material


def _add_outline(obj, builder):
    """Inverted hull: slots base..2·base-1 hold the outline variants, the Solidify
    modifier's material offset puts the hull on them."""
    mesh = obj.data
    if OUTLINE_SLOTS_KEY not in mesh:
        base = len(mesh.materials)
        for _ in range(base):
            mesh.materials.append(None)
        mesh[ADDED_KEY] = mesh.get(ADDED_KEY, 0) + base
        mesh[OUTLINE_SLOTS_KEY] = base
    base = mesh[OUTLINE_SLOTS_KEY]
    for index in range(base):
        src = obj.material_slots[index]
        dst = obj.material_slots[base + index]
        dst.link = src.link
        dst.material = builder.get(OUTLINE_ROLE, _original(obj, index))
    mod = obj.modifiers.new(OUTLINE_MODIFIER, "SOLIDIFY")
    mod.thickness = outline_thickness(_world_scale(obj))
    mod.offset = 1.0
    mod.use_even_offset = True
    mod.use_flip_normals = True
    mod.use_rim = False
    mod.material_offset = base
    mod.show_in_editmode = False


def _restore(scene):
    import bpy

    objects = [obj for obj in outfit_objects(scene).values()
               if _editable(obj) and _editable(obj.data) and hasattr(obj.data, "materials")]
    owners = {}
    for obj in objects:
        for mod in [m for m in obj.modifiers
                    if m.name == OUTLINE_MODIFIER and m.type == "SOLIDIFY"]:
            obj.modifiers.remove(mod)
        base = obj.data.get(OUTLINE_SLOTS_KEY)
        if base is not None:
            # Outline slots linked to the object: clear them before the mesh drops them,
            # else the object keeps a user of the outline material.
            for slot in list(obj.material_slots)[base:]:
                if slot.link == "OBJECT":
                    slot.material = None
                    slot.link = "DATA"
        for index, slot in enumerate(obj.material_slots):
            owner = _owner(obj, slot)
            record = _record(owner)
            if record is not None and str(index) in record:
                slot.material = record[str(index)]
                owners[owner.as_pointer()] = owner
        owners[obj.as_pointer()] = obj
        owners[obj.data.as_pointer()] = obj.data
    for owner in owners.values():
        if RECORD_KEY in owner:
            del owner[RECORD_KEY]
        added = int(owner.pop(ADDED_KEY, 0))
        owner.pop(OUTLINE_SLOTS_KEY, None)
        if added and added >= len(owner.materials):
            owner.materials.clear()  # pop() leaves objects one empty slot when none remain
        else:
            for _ in range(added):
                owner.materials.pop()
    for role in (TOON_ROLE, OUTLINE_ROLE):
        for mat in _own_blocks(bpy.data.materials, role):
            if mat.users == 0:
                bpy.data.materials.remove(mat)
    for role in (TOON_GROUP_ROLE, OUTLINE_GROUP_ROLE):
        for group in _own_blocks(bpy.data.node_groups, role):
            if group.users == 0:
                bpy.data.node_groups.remove(group)


# --- scene setting -------------------------------------------------------------------------


def setting(scene):
    """The scene's wanted look: ``{"look", "outline"}``."""
    look_id = scene.get(LOOK_KEY, DEFAULT_LOOK)
    if look_id not in LOOKS:
        look_id = DEFAULT_LOOK
    return wanted(look_id, scene.get(OUTLINE_KEY, False))


def applied(scene):
    """The look on the scene's materials now."""
    return decode_state(scene.get(APPLIED_KEY))


def sync(scene):
    """Make the materials match the scene's setting. Returns True when something changed.
    A switch first restores the originals, then builds the toon materials afresh (so a
    texture linked meanwhile is picked up)."""
    want = setting(scene)
    if applied(scene) == want:
        return False
    _restore(scene)
    if want["look"] == CLEAN_TOON:
        _to_toon(scene, want["outline"])
    scene[APPLIED_KEY] = encode_state(want)
    return True


def set_look(scene, look_id, outline=None):
    """Store the wanted look (and outline, when given) on the scene and apply it."""
    scene[LOOK_KEY] = check_look(look_id)
    if outline is not None:
        scene[OUTLINE_KEY] = bool(outline)
    return sync(scene)
