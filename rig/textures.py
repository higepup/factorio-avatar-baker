# SPDX-License-Identifier: GPL-3.0-or-later
"""Find base-colour textures: link missing ones from a folder the user picks, by name.

Imported avatars (VRChat FBX above all) often point at texture files that aren't there, or
lose the texture entirely. Given a folder, each material whose base colour is missing gets
the one file in that folder (or below) whose name matches, in this order:

1. the missing image's own file name, ignoring case;
2. the same file name with another image extension (``Body.tga`` → ``Body.png``);
3. the material's name (``Body`` → ``Body.png``);
4. the material's name plus a base-colour suffix (``Body_BaseColor.png``, ``Body_albedo``...).

A step that finds two or more files is a tie: the material is reported, not linked, and no
later step runs. Nothing is matched by similarity, so a texture is never guessed.

The matching is pure Python; only :func:`find_textures` and :func:`missing_base_colour`
need Blender, and they import ``bpy`` themselves.
"""

import os
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

IMAGE_EXTENSIONS = frozenset(
    {".png", ".jpg", ".jpeg", ".tga", ".bmp", ".tif", ".tiff", ".exr", ".webp", ".dds", ".psd"}
)
"""Files the folder scan considers (formats Blender can load)."""

BASE_COLOUR_SUFFIXES = (
    "basecolor", "basecolour", "albedo", "diffuse", "diff", "color", "colour", "col",
    "maintex", "tex", "texture", "d",
)  # fmt: skip
"""Accepted after a material's name; compared with separators removed, case ignored."""

_DUPLICATE_SUFFIX = re.compile(r"\.\d{3}$")
_NOT_ALNUM = re.compile(r"[^0-9a-z]+")


def file_name(path: str) -> str:
    """The last part of a stored image path, with ``/`` or ``\\`` separators.

    Paths written on Windows keep their backslashes in the file, so ``os.path`` on Linux or
    macOS would not split them. Blender's relative prefix ``//`` is just a separator here.
    """
    return re.split(r"[\\/]", path)[-1]


def _squash(text: str) -> str:
    return _NOT_ALNUM.sub("", text.casefold())


def material_key(name: str) -> str:
    """A material name for comparing with file stems: no ``.001`` suffix, separators or case."""
    return _squash(_DUPLICATE_SUFFIX.sub("", name))


class TextureIndex:
    """The image files under one folder, looked up by name."""

    def __init__(self, paths: Iterable[Path]):
        self.paths = sorted({Path(path) for path in paths})
        self._by_name: dict[str, list[Path]] = {}
        self._by_stem: dict[str, list[Path]] = {}
        self._by_key: dict[str, list[Path]] = {}
        for path in self.paths:
            self._by_name.setdefault(path.name.casefold(), []).append(path)
            self._by_stem.setdefault(path.stem.casefold(), []).append(path)
            self._by_key.setdefault(_squash(path.stem), []).append(path)

    @classmethod
    def scan(cls, folder: Path) -> "TextureIndex":
        """Every image file in ``folder`` and its subfolders."""
        found = []
        for root, _dirs, files in os.walk(folder):
            for name in files:
                if Path(name).suffix.casefold() in IMAGE_EXTENSIONS:
                    found.append(Path(root) / name)
        return cls(found)

    def by_file_name(self, name: str) -> list[Path]:
        return list(self._by_name.get(name.casefold(), ()))

    def by_stem(self, stem: str) -> list[Path]:
        return list(self._by_stem.get(stem.casefold(), ()))

    def by_key(self, key: str) -> list[Path]:
        return list(self._by_key.get(key, ()))


@dataclass(frozen=True)
class Match:
    """The outcome of one lookup: a path, or the reason there is none."""

    path: Path | None
    by: str = ""
    """The step: ``file name``, ``file stem``, ``material name`` or ``material name + suffix``."""
    ties: tuple[Path, ...] = ()
    """The files of the step that found more than one."""

    @property
    def reason(self) -> str:
        if self.path is not None:
            return ""
        if self.ties:
            names = ", ".join(Path(*path.parts[-2:]).as_posix() for path in self.ties[:4])
            more = f" and {len(self.ties) - 4} more" if len(self.ties) > 4 else ""
            return f"{len(self.ties)} files match by {self.by}: {names}{more}"
        return "no file with a matching name"


def match_texture(index: TextureIndex, image_path: str | None, material_name: str) -> Match:
    """The file for one material's base colour, by the steps in the module docstring.

    ``image_path`` is the path the missing image had (``None`` when the material has no
    base-colour image at all).
    """
    steps = []
    name = file_name(image_path) if image_path else ""
    if name:
        steps.append(("file name", index.by_file_name(name)))
        stem, extension = os.path.splitext(name)
        if extension.casefold() in IMAGE_EXTENSIONS or not extension:
            other = [
                path for path in index.by_stem(stem) if path.name.casefold() != name.casefold()
            ]
            steps.append(("file stem", other))
    key = material_key(material_name)
    if key:
        steps.append(("material name", index.by_key(key)))
        suffixed = [path for suffix in BASE_COLOUR_SUFFIXES for path in index.by_key(key + suffix)]
        steps.append(("material name + suffix", suffixed))
    for by, paths in steps:
        if len(paths) == 1:
            return Match(paths[0], by)
        if len(paths) > 1:
            return Match(None, by, tuple(paths))
    return Match(None)


@dataclass
class TextureReport:
    """What :func:`find_textures` did, per material name."""

    linked: dict[str, list[Path]] = field(default_factory=dict)
    """Material → the files now used for its base colour."""
    unmatched: dict[str, str] = field(default_factory=dict)
    """Material → why it was left as it was."""
    fine: list[str] = field(default_factory=list)
    """Materials whose base colour was already there."""

    def summary(self) -> str:
        """One line for the operator's report."""
        text = f"Linked {len(self.linked)} texture(s)"
        if self.unmatched:
            listed = "; ".join(f"{name}: {why}" for name, why in sorted(self.unmatched.items()))
            text += f"; not linked: {listed}"
        return text


# ---------------------------------------------------------------- Blender side (needs bpy)

_BASE_COLOUR_INPUTS = ("Base Color", "Color")


def _scene_materials(scene):
    """The materials on the scene's meshes, each once, in object order."""
    seen = {}
    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        for slot in obj.material_slots:
            material = slot.material
            if material is not None and material.name not in seen:
                seen[material.name] = material
    return list(seen.values())


def _is_missing(image) -> bool:
    import bpy

    if image.packed_file is not None or image.source != "FILE":
        return False
    if not image.filepath:
        return True
    return not os.path.isfile(bpy.path.abspath(image.filepath, library=image.library))


def _tree(material):
    """The material's node tree, or None when it doesn't use nodes.

    ``use_nodes`` is deprecated in 5.0 (always on there), so it's read only if present.
    """
    if not getattr(material, "use_nodes", True):
        return None
    return material.node_tree


def _base_colour_socket(material):
    """The Principled BSDF's Base Color input feeding the active output, else any one."""
    tree = _tree(material)
    if tree is None:
        return None
    nodes = tree.nodes
    principled = [node for node in nodes if node.type == "BSDF_PRINCIPLED"]
    if not principled:
        return None
    output = next(
        (node for node in nodes if node.type == "OUTPUT_MATERIAL" and node.is_active_output),
        None,
    )
    upstream = _upstream(output) if output is not None else set()
    node = next((node for node in principled if node in upstream), principled[0])
    return next((node.inputs[name] for name in _BASE_COLOUR_INPUTS if name in node.inputs), None)


def _upstream(node):
    """All nodes that feed ``node``, directly or not."""
    found, todo = set(), [node]
    while todo:
        current = todo.pop()
        for socket in current.inputs:
            for link in socket.links:
                source = link.from_node
                if source not in found:
                    found.add(source)
                    todo.append(source)
    return found


def _image_nodes(socket):
    """Image Texture nodes feeding ``socket`` (through reroutes, mixes, groups' inputs...)."""
    nodes = set()
    for link in socket.links:
        source = link.from_node
        nodes |= {source} | _upstream(source)
    return sorted((node for node in nodes if node.type == "TEX_IMAGE"), key=lambda node: node.name)


@dataclass
class _Need:
    """Where a material's base-colour file goes."""

    socket: object | None
    """Base Color input to link a new image node to (no image node there yet)."""
    nodes: list
    """Image nodes on the base colour with a missing (or no) image."""


def _needs(material):
    """A :class:`_Need` for ``material``, ``None`` if its base colour is fine, or a reason."""
    socket = _base_colour_socket(material)
    if socket is None:
        tree = _tree(material)
        images = [node for node in tree.nodes if node.type == "TEX_IMAGE"] if tree else []
        if any(node.image is not None and _is_missing(node.image) for node in images):
            return "missing image, but no Principled BSDF base colour to link it to"
        return None
    if not socket.is_linked:
        return _Need(socket, [])
    nodes = _image_nodes(socket)
    missing = [node for node in nodes if node.image is None or _is_missing(node.image)]
    return _Need(None, missing) if missing else None


def missing_base_colour(scene) -> list[str]:
    """Names of the scene's materials whose base-colour texture is missing or not set."""
    return [material.name for material in _scene_materials(scene) if _needs(material) is not None]


def _stored_path(path: Path) -> str:
    """``path`` relative to the open .blend (``//...``) when it can be, else absolute."""
    import bpy

    if bpy.data.filepath:
        try:
            return bpy.path.relpath(str(path))
        except ValueError:  # another drive on Windows
            pass
    return str(path)


def _load(path: Path):
    import bpy

    image = bpy.data.images.load(str(path), check_existing=True)
    image.filepath = _stored_path(path)
    return image


def _link_new_node(material, socket, image):
    tree = material.node_tree
    node = tree.nodes.new("ShaderNodeTexImage")
    node.name = node.label = "Base Color (found)"
    node.image = image
    target = socket.node
    node.location = (target.location.x - 320, target.location.y)
    tree.links.new(node.outputs["Color"], socket)


def find_textures(scene, folder: Path, index: TextureIndex | None = None) -> TextureReport:
    """Link the missing base-colour textures of ``scene``'s materials from ``folder``.

    A missing image matched by its own file name is relinked in place, which fixes every
    material that shares it. A match by material name gets its own image, so a shared
    image is not changed for the other materials. The material name is only used when the
    base colour has one image (or none): with several, each needs its own file name.
    Unmatched materials and images are left as they are.
    """
    index = index if index is not None else TextureIndex.scan(Path(folder))
    report = TextureReport()
    for material in _scene_materials(scene):
        need = _needs(material)
        if need is None:
            report.fine.append(material.name)
            continue
        if isinstance(need, str):
            report.unmatched[material.name] = need
            continue
        if need.socket is not None:
            match = match_texture(index, None, material.name)
            if match.path is None:
                report.unmatched[material.name] = match.reason
            else:
                _link_new_node(material, need.socket, _load(match.path))
                report.linked[material.name] = [match.path]
            continue
        by_material = material.name if len(need.nodes) == 1 else ""
        for node in need.nodes:
            image = node.image
            if image is not None and not _is_missing(image):
                continue  # an earlier material relinked this shared image
            image_path = (image.filepath or image.name) if image is not None else None
            match = match_texture(index, image_path, by_material)
            if match.path is None:
                label = file_name(image_path) if image_path else node.name
                reasons = [report.unmatched.get(material.name), f"{label}: {match.reason}"]
                report.unmatched[material.name] = "; ".join(filter(None, reasons))
                continue
            if image is not None and match.by in ("file name", "file stem"):
                image.filepath = _stored_path(match.path)
                image.reload()
            else:
                node.image = _load(match.path)
            report.linked.setdefault(material.name, []).append(match.path)
        if not report.linked.get(material.name) and material.name not in report.unmatched:
            report.fine.append(material.name)
    return report
