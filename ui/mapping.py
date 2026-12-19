# SPDX-License-Identifier: GPL-3.0-or-later
"""What the panel's bone list shows and how a fix changes the stored map. No bpy.

- :func:`bone_rows`: one row per humanoid bone with its state: found (green), missing and
  required (red), not mapped and optional (plain). A stored name the armature no longer has
  counts as missing; the name is still shown.
- :func:`assign`: the stored map after the user picks an armature bone for a humanoid bone.
  One armature bone maps to one humanoid bone, so a bone taken from another entry is
  cleared there.
- :func:`importer_hints`: the import add-ons (VRM, PMX) the user may still need.
"""

from dataclasses import dataclass

from ..contract import humanoid

FOUND = "found"
MISSING = "missing"  # required, unmapped or mapped to a bone the armature lacks
UNMAPPED = "unmapped"  # optional, unmapped or mapped to a bone the armature lacks


@dataclass(frozen=True)
class BoneRow:
    bone: str  # humanoid bone, e.g. "leftUpperArm"
    label: str  # "Left upper arm"
    stored: str  # armature bone name stored for it ("" = none)
    state: str  # FOUND, MISSING or UNMAPPED
    required: bool

    @property
    def stale(self) -> bool:
        """A name is stored but the armature has no such bone."""
        return bool(self.stored) and self.state != FOUND


def bone_label(bone: str) -> str:
    """``"leftUpperArm"`` → ``"Left upper arm"``."""
    words = []
    for char in bone:
        if char.isupper() and words:
            words.append(" ")
        words.append(char.lower())
    return "".join(words).capitalize()


def bone_rows(stored, armature_bones, bones=humanoid.BONES) -> list[BoneRow]:
    """Rows for ``bones`` (default: every humanoid bone, in ``BONES`` order) from the stored
    map ``{humanoid bone: armature bone}`` and the armature's bone names."""
    present = set(armature_bones)
    rows = []
    for bone in bones:
        name = stored.get(bone, "")
        required = bone in humanoid.REQUIRED
        if name and name in present:
            state = FOUND
        else:
            state = MISSING if required else UNMAPPED
        rows.append(BoneRow(bone, bone_label(bone), name, state, required))
    return rows


def required_rows(stored, armature_bones) -> list[BoneRow]:
    return bone_rows(stored, armature_bones, humanoid.REQUIRED)


def optional_rows(stored, armature_bones) -> list[BoneRow]:
    return bone_rows(stored, armature_bones, humanoid.OPTIONAL)


def assign(stored, bone: str, armature_bone: str) -> tuple[dict[str, str], str | None]:
    """``(new map, humanoid bone it was taken from or None)``. ``armature_bone`` "" clears
    ``bone``. Other entries, stale ones included, are kept."""
    if bone not in humanoid.PARENT:
        raise KeyError(f"not a humanoid bone: {bone}")
    mapping = {key: value for key, value in stored.items() if value}
    taken_from = None
    if armature_bone:
        for other, value in list(mapping.items()):
            if other != bone and value == armature_bone:
                del mapping[other]
                taken_from = other
        mapping[bone] = armature_bone
    else:
        mapping.pop(bone, None)
    return {key: mapping[key] for key in humanoid.BONES if key in mapping}, taken_from


@dataclass(frozen=True)
class Importer:
    files: str  # "VRM"
    operator: str  # "import_scene.vrm": exists when the add-on is enabled
    addon: str  # "VRM Add-on"
    url: str


IMPORTERS = (
    Importer("VRM", "import_scene.vrm", "VRM Add-on",
             "https://extensions.blender.org/add-ons/vrm/"),
    Importer("PMX", "mmd_tools.import_model", "MMD Tools",
             "https://extensions.blender.org/add-ons/mmd-tools/"),
)


def importer_hints(operator_exists) -> list[Importer]:
    """The importers whose operator doesn't exist (``operator_exists(idname) -> bool``)."""
    return [importer for importer in IMPORTERS if not operator_exists(importer.operator)]
