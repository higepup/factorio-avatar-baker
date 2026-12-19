# SPDX-License-Identifier: GPL-3.0-or-later
"""Sprite sheets: pack frame files, clean shadows, stand-ins, size checker. No bpy.

Frames come from the render's frame folder under ``contract.animations.frame_path`` names,
each exactly its layer's crop-box size. Sheets go to a sheet folder under
:func:`sheet_paths` names, placed by ``contract.layout.layer_layout``. Nothing here decides
a size or a position: the contract does (docs/decisions/0003-fixed-lua-contract.md).

Every function takes the render ``resolution`` (``contract.camera.RESOLUTIONS``, default
1×): it sizes frames and sheets (a 2× frame is its crop box scaled by 2), so frames
rendered at one resolution only pack at that resolution.

A tier is *rendered* when every one of its frame files exists. Unrendered tiers still get
every sheet the Lua names: a byte copy of the source tier's sheets when the two tiers have
the same layouts (heavy and power borrow from ``none``), else transparent stand-ins.
"""

import os
from pathlib import Path, PurePosixPath

import numpy as np

from ..contract.animations import SHADOW, TIERS, frame_path, iter_frames, tier
from ..contract.camera import DEFAULT_RESOLUTION, RESOLUTIONS
from ..contract.layout import MAX_SHEET_PX, SheetLayout, layer_layout
from .png import blank_png, encode_png, read_png, read_png_size

__all__ = [
    "DEFAULT_SOURCE_TIER",
    "RENDERED",
    "COPIED",
    "STAND_IN",
    "SheetError",
    "build_sheets",
    "check_sheets",
    "clean_shadow",
    "fill_tier",
    "missing_frames",
    "pack_frames",
    "pack_layer",
    "pack_tier",
    "remove_other_resolutions",
    "sheet_paths",
    "verify_sheets",
]

#: Tier whose sheets unrendered tiers copy when their layouts match.
DEFAULT_SOURCE_TIER = "none"

# What build_sheets did per tier.
RENDERED = "rendered"
COPIED = "copied"
STAND_IN = "stand-in"

#: Shadow alpha at or below this (of 255) is noise from few render samples: dropped.
SHADOW_ALPHA_FLOOR = 8
#: A shadow pixel with fewer lit neighbours (of 8) than this is a speck: dropped.
SHADOW_MIN_NEIGHBOURS = 2


class SheetError(ValueError):
    """Frames or sheets don't match the layout, or frames are missing."""


# --- names -------------------------------------------------------------------------------


def sheet_paths(tier_id: str, animation_name: str, layer: str,
                resolution: int = DEFAULT_RESOLUTION) -> tuple[PurePosixPath, ...]:
    """Relative paths of a layer's sheet files, in ``filenames`` order.

    ``<tier>/<animation>-<layer>.png``; a split layer numbers its files from 1:
    ``<tier>/<animation>-<layer>-1.png``, ``-2.png``, ... Join to the mod's sheet folder.
    """
    lay = layer_layout(tier_id, animation_name, layer, resolution)
    stem = f"{animation_name}-{layer}"
    if not lay.split:
        return (PurePosixPath(tier_id, f"{stem}.png"),)
    return tuple(PurePosixPath(tier_id, f"{stem}-{i + 1}.png") for i in range(lay.file_count))


def _layers(tier_id: str):
    for anim in tier(tier_id).animations:
        for layer in anim.layers:
            yield anim.name, layer


# --- shadows -----------------------------------------------------------------------------


def clean_shadow(rgba: np.ndarray) -> np.ndarray:
    """Clean one shadow frame: black colour, faint alpha and isolated specks removed.

    Input: ``(h, w, 4)`` uint8 RGBA whose alpha is the shadow's strength (colour ignored).
    Returns a new array; ``draw_as_shadow`` only uses alpha, so colour is set to 0 for
    smaller files.
    """
    alpha = rgba[:, :, 3].copy()
    alpha[alpha <= SHADOW_ALPHA_FLOOR] = 0
    lit = np.pad(alpha > 0, 1)
    h, w = alpha.shape
    neighbours = sum(
        lit[1 + dy : 1 + dy + h, 1 + dx : 1 + dx + w].astype(np.uint8)
        for dy in (-1, 0, 1)
        for dx in (-1, 0, 1)
        if dy or dx
    )
    alpha[neighbours < SHADOW_MIN_NEIGHBOURS] = 0
    out = np.zeros_like(rgba)
    out[:, :, 3] = alpha
    return out


# --- packing -----------------------------------------------------------------------------


def missing_frames(frame_dir, tier_id: str) -> list[PurePosixPath]:
    """Frame files of ``tier_id`` not in ``frame_dir``."""
    root = Path(frame_dir)
    missing = []
    for anim_name, layer in _layers(tier_id):
        anim = tier(tier_id).animation(anim_name)
        for direction in range(anim.directions):
            for frame in range(anim.frames):
                rel = frame_path(tier_id, anim_name, direction, frame, layer)
                if not (root / rel).is_file():
                    missing.append(rel)
    return missing


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def pack_frames(lay: SheetLayout, read_frame, clean=None) -> list[np.ndarray]:
    """Place frames into ``lay.file_count`` RGBA arrays, one per sheet file.

    ``read_frame(direction, frame)`` returns ``(h, w, 4)`` uint8 RGBA of exactly the
    layout's frame size; ``clean``, if given, maps each frame before it is placed.
    """
    sheets = [
        np.zeros((h, w, 4), np.uint8) for w, h in (lay.file_size(i) for i in range(lay.file_count))
    ]
    for direction in range(lay.directions):
        for frame in range(lay.frames):
            pixels = read_frame(direction, frame)
            if pixels.shape != (lay.frame_height, lay.frame_width, 4):
                raise SheetError(
                    f"direction {direction} frame {frame} is {pixels.shape[1]}x"
                    f"{pixels.shape[0]}, expected {lay.frame_width}x{lay.frame_height}"
                )
            if clean is not None:
                pixels = clean(pixels)
            index, x, y = lay.position(direction, frame)
            sheets[index][y : y + lay.frame_height, x : x + lay.frame_width] = pixels
    return sheets


def pack_layer(frame_dir, sheet_dir, tier_id: str, animation_name: str, layer: str,
               resolution: int = DEFAULT_RESOLUTION) -> list[Path]:
    """Pack one layer's frame files into its sheet files; returns the files written.

    Every frame must exist and be exactly the layer's crop-box size. Shadow frames are
    cleaned with :func:`clean_shadow`.
    """

    def read_frame(direction, frame):
        rel = frame_path(tier_id, animation_name, direction, frame, layer)
        path = Path(frame_dir) / rel
        if not path.is_file():
            raise SheetError(f"missing frame {rel}")
        try:
            return read_png(path)
        except ValueError as exc:
            raise SheetError(f"frame {rel}: {exc}") from exc

    lay = layer_layout(tier_id, animation_name, layer, resolution)
    try:
        sheets = pack_frames(lay, read_frame, clean_shadow if layer == SHADOW else None)
    except SheetError as exc:
        raise SheetError(f"{tier_id}/{animation_name}/{layer}: {exc}") from exc
    written = []
    for rel, pixels in zip(sheet_paths(tier_id, animation_name, layer, resolution), sheets,
                           strict=True):
        path = Path(sheet_dir) / rel
        _write_atomic(path, encode_png(pixels))
        written.append(path)
    return written


def pack_tier(frame_dir, sheet_dir, tier_id: str, progress=None,
              resolution: int = DEFAULT_RESOLUTION) -> list[Path]:
    """Pack every layer of a rendered tier. ``progress(path)`` is called per sheet written."""
    missing = missing_frames(frame_dir, tier_id)
    if missing:
        raise SheetError(f"tier {tier_id!r} misses {len(missing)} frames, first {missing[0]}")
    written = []
    for anim_name, layer in _layers(tier_id):
        for path in pack_layer(frame_dir, sheet_dir, tier_id, anim_name, layer, resolution):
            written.append(path)
            if progress:
                progress(path)
    return written


# --- unrendered tiers --------------------------------------------------------------------


def _same_layouts(tier_id: str, source_id: str, resolution: int = DEFAULT_RESOLUTION) -> bool:
    """True if ``source_id`` has every layer of ``tier_id`` with an identical layout."""
    source_layers = set(_layers(source_id))
    return all(
        (anim, layer) in source_layers
        and layer_layout(tier_id, anim, layer, resolution)
        == layer_layout(source_id, anim, layer, resolution)
        for anim, layer in _layers(tier_id)
    )


def fill_tier(sheet_dir, tier_id: str, source_id: str | None = DEFAULT_SOURCE_TIER,
              resolution: int = DEFAULT_RESOLUTION) -> str:
    """Give an unrendered tier every sheet: copies of ``source_id``'s or transparent ones.

    Copies only when the source tier has the same layouts for all of this tier's layers
    (otherwise a mix of borrowed and empty animations would look broken) and its sheets
    exist. Returns :data:`COPIED` or :data:`STAND_IN`.
    """
    root = Path(sheet_dir)
    copy = (
        source_id is not None
        and source_id != tier_id
        and _same_layouts(tier_id, source_id, resolution)
        and all(
            (root / rel).is_file()
            for anim, layer in _layers(tier_id)
            for rel in sheet_paths(source_id, anim, layer, resolution)
        )
    )
    blanks: dict[tuple[int, int], bytes] = {}
    for anim, layer in _layers(tier_id):
        lay = layer_layout(tier_id, anim, layer, resolution)
        targets = sheet_paths(tier_id, anim, layer, resolution)
        if copy:
            for src, dst in zip(sheet_paths(source_id, anim, layer, resolution), targets,
                                strict=True):
                _write_atomic(root / dst, (root / src).read_bytes())
        else:
            for index, dst in enumerate(targets):
                size = lay.file_size(index)
                if size not in blanks:
                    blanks[size] = blank_png(*size)
                _write_atomic(root / dst, blanks[size])
    return COPIED if copy else STAND_IN


def build_sheets(
    frame_dir, sheet_dir, source_id: str | None = DEFAULT_SOURCE_TIER, progress=None,
    resolution: int = DEFAULT_RESOLUTION,
) -> dict[str, str]:
    """Sheets for all tiers: pack rendered ones, then fill the rest; then check sizes.

    A tier with no frames at all is unrendered; one with some but not all frames is an
    error (an interrupted render), raised before anything is written. Returns
    ``{tier id: RENDERED | COPIED | STAND_IN}``.
    """
    rendered, unrendered = [], []
    for t in TIERS:
        missing = missing_frames(frame_dir, t.id)
        total = sum(1 for _ in iter_frames(t.id))
        if not missing:
            rendered.append(t.id)
        elif len(missing) == total:
            unrendered.append(t.id)
        else:
            raise SheetError(
                f"tier {t.id!r} is partly rendered: {len(missing)} of {total} frames "
                f"missing, first {missing[0]}"
            )
    status = {}
    for tier_id in rendered:
        pack_tier(frame_dir, sheet_dir, tier_id, progress, resolution)
        status[tier_id] = RENDERED
    for tier_id in unrendered:
        source = source_id if status.get(source_id) == RENDERED else None
        status[tier_id] = fill_tier(sheet_dir, tier_id, source, resolution)
    remove_other_resolutions(sheet_dir, resolution)
    verify_sheets(sheet_dir, resolution=resolution)
    return status


def remove_other_resolutions(sheet_dir, resolution: int = DEFAULT_RESOLUTION) -> list[Path]:
    """Delete the sheets another resolution names but ``resolution`` does not (a split layer
    has ``-1.png``, ``-2.png`` at 2× where 1× has one unnumbered file), so a mod written at
    one resolution and then the other passes :func:`check_sheets`. Other stray files are
    left for the checker to report. Returns the files deleted."""
    root = Path(sheet_dir)
    removed = []
    for t in TIERS:
        for anim, layer in _layers(t.id):
            keep = set(sheet_paths(t.id, anim, layer, resolution))
            for other in RESOLUTIONS:
                if other == resolution:
                    continue
                for rel in sheet_paths(t.id, anim, layer, other):
                    path = root / rel
                    if rel not in keep and path.is_file():
                        path.unlink()
                        removed.append(path)
    return removed


# --- checker -----------------------------------------------------------------------------


def check_sheets(sheet_dir, tier_ids=None, resolution: int = DEFAULT_RESOLUTION) -> list[str]:
    """Compare every sheet's size with the layout. Returns problems; empty means all good.

    Reports missing sheets, wrong sizes, sides over ``MAX_SHEET_PX``, unreadable files and
    stray ``.png`` files in the tier folders (e.g. ``-2.png`` left from a larger layout).
    Reads only PNG headers.
    """
    root = Path(sheet_dir)
    ids = [t.id for t in TIERS] if tier_ids is None else list(tier_ids)
    problems = []
    for tier_id in ids:
        expected = set()
        for anim, layer in _layers(tier_id):
            lay = layer_layout(tier_id, anim, layer, resolution)
            for index, rel in enumerate(sheet_paths(tier_id, anim, layer, resolution)):
                expected.add(rel.name)
                path = root / rel
                if not path.is_file():
                    problems.append(f"{rel}: missing")
                    continue
                try:
                    size = read_png_size(path)
                except (OSError, ValueError) as exc:
                    problems.append(f"{rel}: unreadable ({exc})")
                    continue
                want = lay.file_size(index)
                if size != want:
                    problems.append(f"{rel}: {size[0]}x{size[1]}, layout says {want[0]}x{want[1]}")
                if max(size) > MAX_SHEET_PX:
                    problems.append(f"{rel}: larger than {MAX_SHEET_PX} px")
        folder = root / tier_id
        if folder.is_dir():
            for path in sorted(folder.glob("*.png")):
                if path.name not in expected:
                    problems.append(f"{tier_id}/{path.name}: not in the layout")
    return problems


def verify_sheets(sheet_dir, tier_ids=None, resolution: int = DEFAULT_RESOLUTION) -> None:
    """Raise :class:`SheetError` listing every problem :func:`check_sheets` finds."""
    problems = check_sheets(sheet_dir, tier_ids, resolution)
    if problems:
        raise SheetError("sheet check failed:\n  " + "\n  ".join(problems))
