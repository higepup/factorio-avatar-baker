# SPDX-License-Identifier: GPL-3.0-or-later
"""Sprite sheet layout: columns, rows and files per animation layer. No bpy.

Factorio numbers the frames of a directional animation ``direction * frames + frame`` and
lays them out left to right, ``line_length`` per line (row). With several files
(``filenames``), each file holds ``lines_per_file`` lines and the next file continues where
the last one stopped. No sheet may be wider or taller than ``MAX_SHEET_PX``
(docs/factorio.md).

Rules used here, so ``output/`` can place frames without thinking about Factorio:

- One direction is one line (``line_length = frames``), unless ``frames × width`` would pass
  the limit: then it wraps onto several lines, ``line_length`` a divisor of ``frames``, so
  every direction starts at the beginning of a line.
- A direction never spans two files: ``lines_per_file`` is a whole number of directions.
- When an animation needs several files, directions are spread evenly: the fewest files
  that fit, every file but the last holding the same number of directions.
"""

from dataclasses import dataclass

from .animations import animation
from .camera import DEFAULT_RESOLUTION

#: Largest sheet side Factorio accepts, in pixels.
MAX_SHEET_PX = 8192


@dataclass(frozen=True)
class SheetLayout:
    """Where every frame of one animation layer goes, and the Lua fields that describe it."""

    frame_width: int
    frame_height: int
    frames: int  # frames per direction
    directions: int
    line_length: int  # columns: frames per line
    lines_per_direction: int
    lines_per_file: int  # rows per file (whole directions); the last file may have fewer

    @property
    def directions_per_file(self) -> int:
        return self.lines_per_file // self.lines_per_direction

    @property
    def file_count(self) -> int:
        return -(-self.directions // self.directions_per_file)

    @property
    def split(self) -> bool:
        """True if the layer needs ``filenames`` + ``lines_per_file`` instead of ``filename``."""
        return self.file_count > 1

    def file_directions(self, index: int) -> range:
        """Directions (0-based) stored in file ``index``, in order."""
        self._check_file(index)
        start = index * self.directions_per_file
        return range(start, min(start + self.directions_per_file, self.directions))

    def file_lines(self, index: int) -> int:
        """Rows in file ``index``."""
        return len(self.file_directions(index)) * self.lines_per_direction

    def file_size(self, index: int) -> tuple[int, int]:
        """``(width, height)`` in pixels of file ``index``."""
        return self.line_length * self.frame_width, self.file_lines(index) * self.frame_height

    def position(self, direction: int, frame: int) -> tuple[int, int, int]:
        """``(file index, x, y)``: top-left pixel of a frame in its sheet."""
        if not 0 <= direction < self.directions:
            raise IndexError(f"direction {direction} out of range 0..{self.directions - 1}")
        if not 0 <= frame < self.frames:
            raise IndexError(f"frame {frame} out of range 0..{self.frames - 1}")
        file_index, slot = divmod(direction, self.directions_per_file)
        line = slot * self.lines_per_direction + frame // self.line_length
        column = frame % self.line_length
        return file_index, column * self.frame_width, line * self.frame_height

    def _check_file(self, index: int) -> None:
        if not 0 <= index < self.file_count:
            raise IndexError(f"file {index} out of range 0..{self.file_count - 1}")


def sheet_layout(
    frame_width: int, frame_height: int, frames: int, directions: int, max_px: int = MAX_SHEET_PX
) -> SheetLayout:
    """Layout of ``directions`` × ``frames`` frames of ``frame_width`` × ``frame_height`` px."""
    if min(frame_width, frame_height, frames, directions) < 1:
        raise ValueError("frame size, frames and directions must be positive")
    if frame_width > max_px or frame_height > max_px:
        raise ValueError(f"frame {frame_width}x{frame_height} is larger than {max_px} px")

    # Longest divisor of `frames` whose line fits; 1 always does.
    line_length = next(
        n for n in range(frames, 0, -1) if frames % n == 0 and n * frame_width <= max_px
    )
    lines_per_direction = frames // line_length
    direction_height = lines_per_direction * frame_height
    max_directions = max_px // direction_height
    if max_directions < 1:
        raise ValueError(
            f"one direction ({frames} frames of {frame_width}x{frame_height}) does not fit "
            f"in {max_px} px"
        )
    files = -(-directions // max_directions)
    directions_per_file = -(-directions // files)
    return SheetLayout(
        frame_width=frame_width,
        frame_height=frame_height,
        frames=frames,
        directions=directions,
        line_length=line_length,
        lines_per_direction=lines_per_direction,
        lines_per_file=directions_per_file * lines_per_direction,
    )


def layer_layout(tier_id: str, animation_name: str, layer: str,
                 resolution: int = DEFAULT_RESOLUTION) -> SheetLayout:
    """Layout of one layer of a contract animation, sized by its crop box at ``resolution``
    (``contract.camera.RESOLUTIONS``)."""
    anim = animation(tier_id, animation_name)
    if layer not in anim.layers:
        raise KeyError(f"{tier_id}/{animation_name} has no {layer!r} layer")
    box = anim.box(layer, resolution)
    return sheet_layout(box.width, box.height, anim.frames, anim.directions)
