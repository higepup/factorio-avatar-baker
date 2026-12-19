# SPDX-License-Identifier: GPL-3.0-or-later
"""Factorio character animations, armor tiers, crop boxes and frame files. No bpy.

Everything the generated Lua says about sprites (frame counts, directions, speeds, sizes,
shifts) comes from here (docs/decisions/0003-fixed-lua-contract.md).
Values follow vanilla Factorio 2.x (docs/factorio.md) and issue #3's decisions: 22 frames
(mining 26), the mech tier's vanilla values, 18 gun-run directions plus a flipped shadow on
the ground tiers and 40 on the mech tier, the vanilla 4 tiers.

Indices are 0-based everywhere in Python (Lua-facing lists such as particle frames are
1-based and say so).
"""

from dataclasses import dataclass
from pathlib import PurePosixPath
from types import MappingProxyType

from .camera import DEFAULT_RESOLUTION, PIXELS_PER_TILE, check_resolution

#: Sprite layers rendered per frame. Vanilla's runtime-tint ``_mask`` and the mech ``-light``
#: layers are not produced.
MAIN = "main"
SHADOW = "shadow"
LAYERS = (MAIN, SHADOW)

#: Props held in the right hand.
GUN = "gun"
PICKAXE = "pickaxe"
PROPS = (GUN, PICKAXE)


@dataclass(frozen=True)
class Box:
    """Fixed crop box in image pixels relative to the anchor (entity position), y down.

    Edges are even so the centre, and with it the Lua ``shift``, is a whole pixel.
    """

    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def center(self) -> tuple[int, int]:
        """Box centre in image pixels."""
        return (self.left + self.right) // 2, (self.top + self.bottom) // 2

    @property
    def shift(self) -> tuple[float, float]:
        """Lua ``shift`` in tiles (exact binary fractions: whole pixels / 64)."""
        cx, cy = self.center
        return cx / PIXELS_PER_TILE, cy / PIXELS_PER_TILE

    def contains(self, x: float, y: float) -> bool:
        return self.left <= x <= self.right and self.top <= y <= self.bottom

    def scaled(self, factor: int) -> "Box":
        """The box in pixels of a render at resolution ``factor`` (every edge times it).
        Its :attr:`shift` is not the Lua shift: that comes from the 1× box."""
        return Box(self.left * factor, self.top * factor, self.right * factor,
                   self.bottom * factor)


@dataclass(frozen=True)
class Animation:
    """One CharacterArmorAnimation entry as rendered for one tier."""

    name: str  # CharacterArmorAnimation key
    frames: int
    directions: int
    speed: float  # animation_speed
    loop: bool  # False: plays once (sampled from first to last pose)
    prop: str | None  # GUN, PICKAXE or None
    boxes: MappingProxyType  # layer -> Box; only the layers this animation has
    #: mining_with_tool_particles_animation_positions, 1-based Lua frame numbers.
    particle_frames: tuple[int, ...] = ()

    @property
    def layers(self) -> tuple[str, ...]:
        return tuple(layer for layer in LAYERS if layer in self.boxes)

    def box(self, layer: str, resolution: int = DEFAULT_RESOLUTION) -> Box:
        """The crop box of ``layer`` in pixels of a render at ``resolution``."""
        return self.boxes[layer].scaled(check_resolution(resolution))


@dataclass(frozen=True)
class Tier:
    """An armor tier: one CharacterArmorAnimation with its own outfit and sheets."""

    id: str  # used in file paths and outfit presets
    label: str
    armors: tuple[str, ...]  # vanilla armor item names; empty = no armor
    required_mod: str | None  # the tier only exists with this mod
    animations: tuple[Animation, ...]

    def animation(self, name: str) -> Animation:
        for anim in self.animations:
            if anim.name == name:
                return anim
        raise KeyError(f"tier {self.id!r} has no animation {name!r}")

    @property
    def animation_names(self) -> tuple[str, ...]:
        return tuple(a.name for a in self.animations)


#: Animations CharacterArmorAnimation requires.
REQUIRED_ANIMATIONS = ("idle_with_gun", "running_with_gun", "mining_with_tool")

FLIPPED_SHADOW = "flipped_shadow_running_with_gun"

# Crop boxes. Vanilla level-1 boxes are 92-196 px wide; ours are larger for hair, ears,
# tails and skirts. Shadows fall east (sun from the west, contract.camera).
_IDLE = Box(-64, -144, 64, 32)
_GUN = Box(-80, -144, 80, 48)
_RUN = Box(-72, -144, 72, 48)
_MINE = Box(-112, -176, 112, 64)
_AIR = Box(-80, -208, 80, 48)  # take-off, landing, hover: lifted body
_SHADOW = Box(-64, -64, 224, 64)
_GUN_SHADOW = Box(-64, -64, 240, 64)
_MINE_SHADOW = Box(-60, -96, 240, 96)  # 27 frames x 300 px fits one 8192 px row
_AIR_SHADOW = Box(-64, -64, 288, 64)


def _boxes(main, shadow):
    return MappingProxyType({MAIN: main, SHADOW: shadow})


def _ground_animations():
    return (
        Animation("idle", 22, 8, 0.15, True, None, _boxes(_IDLE, _SHADOW)),
        Animation("idle_with_gun", 22, 8, 0.15, True, GUN, _boxes(_GUN, _GUN_SHADOW)),
        Animation("running", 22, 8, 0.6, True, None, _boxes(_RUN, _SHADOW)),
        Animation("running_with_gun", 22, 18, 0.6, True, GUN, _boxes(_GUN, _GUN_SHADOW)),
        # Shadow of the left-right mirrored pose, for the directions Factorio draws by
        # flipping running_with_gun. Shadow layer only.
        Animation(FLIPPED_SHADOW, 22, 18, 0.6, True, GUN, MappingProxyType({SHADOW: _GUN_SHADOW})),
        Animation(
            "mining_with_tool", 26, 8, 0.9, True, PICKAXE, _boxes(_MINE, _MINE_SHADOW), (19,)
        ),
    )


def _mech_animations():
    # Vanilla Space Age mech values. No idle/running; no frame_sequence (our idle is a
    # plain 22-frame loop) and no light layer.
    return (
        Animation("idle_with_gun", 22, 8, 0.16, True, GUN, _boxes(_GUN, _GUN_SHADOW)),
        Animation("running_with_gun", 22, 40, 0.37, True, GUN, _boxes(_GUN, _GUN_SHADOW)),
        Animation(
            "mining_with_tool", 27, 8, 0.45, True, PICKAXE, _boxes(_MINE, _MINE_SHADOW), (10, 25)
        ),
        Animation("take_off", 16, 8, 0.6, False, GUN, _boxes(_AIR, _AIR_SHADOW)),
        Animation("landing", 16, 8, 0.6, False, GUN, _boxes(_AIR, _AIR_SHADOW)),
        Animation("idle_with_gun_in_air", 5, 8, 0.2, True, GUN, _boxes(_AIR, _AIR_SHADOW)),
    )


#: The vanilla 4 tiers, lowest first. Armors not listed fall to the highest tier.
TIERS: tuple[Tier, ...] = (
    Tier("none", "No armor", (), None, _ground_animations()),
    Tier("heavy", "Heavy / Modular", ("heavy-armor", "modular-armor"), None, _ground_animations()),
    Tier("power", "Power", ("power-armor", "power-armor-mk2"), None, _ground_animations()),
    Tier("mech", "Mech", ("mech-armor",), "space-age", _mech_animations()),
)

TIER_IDS: tuple[str, ...] = tuple(t.id for t in TIERS)

_TIERS = {t.id: t for t in TIERS}


def tier(tier_id: str) -> Tier:
    try:
        return _TIERS[tier_id]
    except KeyError:
        raise KeyError(f"unknown tier {tier_id!r}") from None


def animation(tier_id: str, name: str) -> Animation:
    return tier(tier_id).animation(name)


def direction_angle(direction: int, directions: int) -> float:
    """Heading in degrees, clockwise from north, the avatar faces in ``direction``.

    Factorio directions start at north and go clockwise, evenly spaced.
    """
    if not 0 <= direction < directions:
        raise IndexError(f"direction {direction} out of range 0..{directions - 1}")
    return 360.0 * direction / directions


def frame_path(
    tier_id: str, animation_name: str, direction: int, frame: int, layer: str = MAIN
) -> PurePosixPath:
    """Relative path of one rendered frame, the one name render writes and output reads.

    ``<tier>/<animation>/<layer>/d<direction>_f<frame>.png``, indices 0-based and
    zero-padded to two digits. Join it to the render's frame folder.
    """
    anim = animation(tier_id, animation_name)
    if layer not in anim.layers:
        raise KeyError(f"{tier_id}/{animation_name} has no {layer!r} layer")
    if not 0 <= direction < anim.directions:
        raise IndexError(f"direction {direction} out of range 0..{anim.directions - 1}")
    if not 0 <= frame < anim.frames:
        raise IndexError(f"frame {frame} out of range 0..{anim.frames - 1}")
    return PurePosixPath(tier_id, animation_name, layer, f"d{direction:02d}_f{frame:02d}.png")


def iter_frames(tier_id: str | None = None):
    """Every ``(tier, animation, layer, direction, frame)`` to render, in a stable order."""
    tiers = TIERS if tier_id is None else (tier(tier_id),)
    for t in tiers:
        for anim in t.animations:
            for layer in anim.layers:
                for direction in range(anim.directions):
                    for frame in range(anim.frames):
                        yield t.id, anim.name, layer, direction, frame
