# SPDX-License-Identifier: GPL-3.0-or-later
"""Minimal PNG reader and writer: zlib + numpy only (no Pillow, no bpy).

Arrays are ``(height, width, channels)``, row 0 at the top (PNG order; Blender's
``Image.pixels`` is bottom-up, flip with ``[::-1]``).

Writer: 1-4 channels (grey, grey+alpha, RGB, RGBA), ``uint8`` or ``uint16``.
Reader: non-interlaced PNGs at bit depth 8 or 16, any colour type (palette at 8 only),
all five filter types, any number of IDAT chunks. It returns RGBA.
"""

import struct
import zlib

import numpy as np

__all__ = [
    "PngError",
    "blank_png",
    "decode_png",
    "encode_png",
    "png_size",
    "read_png",
    "read_png_size",
    "write_png",
]

SIGNATURE = b"\x89PNG\r\n\x1a\n"

# Colour type → channels per pixel.
_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
_COLOR_TYPE = {1: 0, 2: 4, 3: 2, 4: 6}

FILTERS = {"none": 0, "sub": 1, "up": 2, "average": 3, "paeth": 4}


class PngError(ValueError):
    """The data is not a PNG this module can read, or the pixels cannot be written."""


# --- writing -----------------------------------------------------------------------------


def _chunk(kind: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(data, zlib.crc32(kind))
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)


def _filter_rows(raw: np.ndarray, bpp: int) -> list[np.ndarray]:
    """All five filtered versions of ``raw`` (rows × bytes, uint8), as uint8 arrays.

    Encoding filters from the unfiltered bytes only, so every row and filter vectorises.
    """
    x = raw.astype(np.int16)
    a = np.zeros_like(x)
    a[:, bpp:] = x[:, :-bpp]
    b = np.zeros_like(x)
    b[1:] = x[:-1]
    c = np.zeros_like(x)
    c[1:, bpp:] = x[:-1, :-bpp]
    p = a + b - c
    pa, pb, pc = np.abs(p - a), np.abs(p - b), np.abs(p - c)
    paeth = np.where((pa <= pb) & (pa <= pc), a, np.where(pb <= pc, b, c))
    preds = [None, a, b, (a + b) >> 1, paeth]
    return [raw if pred is None else ((x - pred) & 0xFF).astype(np.uint8) for pred in preds]


def encode_png(pixels, *, row_filter: str | int = "adaptive", level: int = 6) -> bytes:
    """Encode ``pixels`` as PNG bytes.

    ``pixels``: ``(h, w)`` or ``(h, w, c)`` with c in 1-4, dtype uint8 or uint16.
    ``row_filter``: ``"adaptive"`` (per row, smallest sum of absolute signed bytes, as
    libpng does), a name from ``FILTERS``, or 0-4. ``level``: zlib level 0-9.
    """
    arr = np.asarray(pixels)
    if arr.ndim == 2:
        arr = arr[:, :, None]
    if arr.ndim != 3 or not 1 <= arr.shape[2] <= 4:
        raise PngError(f"expected (h, w) or (h, w, 1-4) pixels, got shape {arr.shape}")
    height, width, channels = arr.shape
    if height == 0 or width == 0:
        raise PngError("PNG images need at least one pixel")
    if arr.dtype == np.uint8:
        depth = 8
    elif arr.dtype == np.uint16:
        depth = 16
        arr = arr.astype(">u2")
    else:
        raise PngError(f"expected uint8 or uint16 pixels, got {arr.dtype}")

    bpp = channels * depth // 8
    raw = np.ascontiguousarray(arr).view(np.uint8).reshape(height, width * bpp)
    candidates = _filter_rows(raw, bpp)
    if row_filter == "adaptive":
        scores = [np.abs(c.view(np.int8).astype(np.int16)).sum(axis=1) for c in candidates]
        choice = np.argmin(np.stack(scores), axis=0).astype(np.uint8)
        rows = np.empty_like(raw)
        for kind, candidate in enumerate(candidates):
            rows[choice == kind] = candidate[choice == kind]
    else:
        kind = FILTERS.get(row_filter, row_filter)
        if kind not in range(5):
            raise PngError(f"unknown filter {row_filter!r}")
        choice = np.full(height, kind, np.uint8)
        rows = candidates[kind]
    body = np.concatenate([choice[:, None], rows], axis=1).tobytes()

    ihdr = struct.pack(">IIBBBBB", width, height, depth, _COLOR_TYPE[channels], 0, 0, 0)
    return b"".join(
        [
            SIGNATURE,
            _chunk(b"IHDR", ihdr),
            _chunk(b"IDAT", zlib.compress(body, level)),
            _chunk(b"IEND", b""),
        ]
    )


def write_png(path, pixels, **options) -> None:
    """Write ``pixels`` to ``path``; options as for :func:`encode_png`."""
    with open(path, "wb") as f:
        f.write(encode_png(pixels, **options))


def blank_png(width: int, height: int, *, level: int = 9) -> bytes:
    """A fully transparent ``width`` × ``height`` PNG (grey + alpha, 8-bit, filter None).

    Streams zero rows through zlib, so even an 8192 × 8192 image needs no full-size array.
    """
    if width < 1 or height < 1:
        raise PngError("PNG images need at least one pixel")
    row = bytes(1 + width * 2)  # filter byte 0 + (grey, alpha) zeros
    compressor = zlib.compressobj(level)
    rows_per_step = max(1, (1 << 20) // len(row))
    parts = []
    for start in range(0, height, rows_per_step):
        parts.append(compressor.compress(row * min(rows_per_step, height - start)))
    parts.append(compressor.flush())
    ihdr = struct.pack(">IIBBBBB", width, height, 8, _COLOR_TYPE[2], 0, 0, 0)
    return b"".join(
        [SIGNATURE, _chunk(b"IHDR", ihdr), _chunk(b"IDAT", b"".join(parts)), _chunk(b"IEND", b"")]
    )


# --- reading -----------------------------------------------------------------------------


def _chunks(data: bytes):
    if data[:8] != SIGNATURE:
        raise PngError("not a PNG file (bad signature)")
    pos = 8
    while pos + 12 <= len(data):
        (length,) = struct.unpack_from(">I", data, pos)
        kind = data[pos + 4 : pos + 8]
        body = data[pos + 8 : pos + 8 + length]
        if len(body) != length or pos + 12 + length > len(data):
            raise PngError(f"truncated {kind!r} chunk")
        (crc,) = struct.unpack_from(">I", data, pos + 8 + length)
        if zlib.crc32(body, zlib.crc32(kind)) != crc:
            raise PngError(f"CRC mismatch in {kind!r} chunk")
        yield kind, body
        if kind == b"IEND":
            return
        pos += 12 + length
    raise PngError("missing IEND chunk")


def _unfilter(filtered: np.ndarray, kinds: np.ndarray, bpp: int) -> np.ndarray:
    """Undo PNG filtering. ``filtered``: (h, w, bpp) uint8; ``kinds``: (h,) filter types."""
    height, width, _ = filtered.shape
    if np.all(kinds == 0):
        return filtered
    x = filtered.astype(np.int16)
    if np.all(kinds <= 2):
        # None/Sub/Up: one vectorised step per row.
        out = np.empty_like(x)
        prev = np.zeros_like(x[0])
        for y in range(height):
            row = x[y]
            if kinds[y] == 1:
                row = np.cumsum(row, axis=0, dtype=np.int64)
            elif kinds[y] == 2:
                row = row + prev
            prev = out[y] = row & 0xFF  # int16 again: below 256
        return out.astype(np.uint8)

    # Average/Paeth depend on the reconstructed left, up and up-left pixels. Pixels on one
    # anti-diagonal (x + y = d) only depend on earlier diagonals, so each diagonal is one
    # vectorised step for every row's filter at once.
    out = np.zeros((height + 1, width + 1, bpp), np.int16)  # zero row/column of padding
    kinds = kinds.astype(np.int16)
    for d in range(height + width - 1):
        ys = np.arange(max(0, d - width + 1), min(height - 1, d) + 1)
        xs = d - ys
        a = out[ys + 1, xs]
        b = out[ys, xs + 1]
        c = out[ys, xs]
        p = a + b - c
        pa, pb, pc = np.abs(p - a), np.abs(p - b), np.abs(p - c)
        paeth = np.where((pa <= pb) & (pa <= pc), a, np.where(pb <= pc, b, c))
        k = kinds[ys][:, None]
        pred = np.where(
            k == 1,
            a,
            np.where(k == 2, b, np.where(k == 3, (a + b) >> 1, np.where(k == 4, paeth, 0))),
        )
        out[ys + 1, xs + 1] = (x[ys, xs] + pred) & 0xFF
    return out[1:, 1:].astype(np.uint8)


def decode_png(data: bytes, *, keep_16bit: bool = False) -> np.ndarray:
    """Decode PNG bytes to an ``(h, w, 4)`` RGBA array.

    Grey, RGB and palette images are expanded to RGBA; missing alpha is opaque unless a
    tRNS chunk says otherwise. 16-bit images are rounded to uint8 unless ``keep_16bit``,
    which returns uint16 (8-bit images are then scaled by 257).
    """
    header = None
    palette = None
    trns = None
    idat = []
    for kind, body in _chunks(data):
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            palette = np.frombuffer(body, np.uint8).reshape(-1, 3)
        elif kind == b"tRNS":
            trns = body
        elif kind == b"IDAT":
            idat.append(body)
        elif not kind[0] & 0x20:  # uppercase first letter: critical chunk
            if kind != b"IEND":
                raise PngError(f"unsupported critical chunk {kind!r}")
    if header is None or not idat:
        raise PngError("missing IHDR or IDAT chunk")
    width, height, depth, color_type, compression, filter_method, interlace = header
    if color_type not in _CHANNELS or compression or filter_method:
        raise PngError(f"invalid PNG header {header}")
    if interlace:
        raise PngError("interlaced (Adam7) PNGs are not supported")
    if depth not in (8, 16) or (color_type == 3 and depth != 8):
        raise PngError(f"unsupported bit depth {depth} for colour type {color_type}")

    channels = _CHANNELS[color_type]
    bpp = channels * depth // 8
    stride = 1 + width * bpp
    try:
        raw = zlib.decompress(b"".join(idat))
    except zlib.error as exc:
        raise PngError(f"bad image data: {exc}") from exc
    if len(raw) < stride * height:
        raise PngError("image data is shorter than the header says")
    rows = np.frombuffer(raw, np.uint8, stride * height).reshape(height, stride)
    kinds = rows[:, 0]
    if np.any(kinds > 4):
        raise PngError(f"unknown filter type {int(kinds.max())}")
    pixels = _unfilter(rows[:, 1:].reshape(height, width, bpp), kinds, bpp)
    if depth == 16:
        samples = pixels.reshape(height, width * bpp).view(">u2").astype(np.uint16)
        samples = samples.reshape(height, width, channels)
        maximum = 65535
    else:
        samples = pixels.reshape(height, width, channels).astype(np.uint16)
        maximum = 255

    if color_type == 3:
        if palette is None:
            raise PngError("palette image without PLTE chunk")
        index = samples[:, :, 0]
        if index.max() >= len(palette):
            raise PngError("palette index out of range")
        alpha = np.full(len(palette), 255, np.uint16)
        if trns is not None:
            alpha[: len(trns)] = np.frombuffer(trns, np.uint8)[: len(palette)]
        rgba = np.concatenate([palette.astype(np.uint16)[index], alpha[index][:, :, None]], 2)
    else:
        if color_type in (0, 4):
            colour = np.repeat(samples[:, :, :1], 3, axis=2)
        else:
            colour = samples[:, :, :3]
        if color_type in (4, 6):
            alpha = samples[:, :, -1:]
        else:
            alpha = np.full((height, width, 1), maximum, np.uint16)
            if trns is not None:
                key = np.array(struct.unpack(f">{len(trns) // 2}H", trns), np.uint16)
                hidden = np.all(samples == key[: samples.shape[2]], axis=2)
                alpha[hidden] = 0
        rgba = np.concatenate([colour, alpha], axis=2)

    if keep_16bit:
        return rgba.astype(np.uint16) * (257 if maximum == 255 else 1)
    if maximum == 65535:
        return ((rgba.astype(np.uint32) * 255 + 32767) // 65535).astype(np.uint8)
    return rgba.astype(np.uint8)


def png_size(data: bytes) -> tuple[int, int]:
    """``(width, height)`` from the IHDR chunk; reads nothing past the header."""
    if len(data) < 24 or data[:8] != SIGNATURE:
        raise PngError("not a PNG file (bad signature)")
    if data[12:16] != b"IHDR":
        raise PngError("first chunk is not IHDR")
    width, height = struct.unpack_from(">II", data, 16)
    return width, height


def read_png_size(path) -> tuple[int, int]:
    """``(width, height)`` of the PNG at ``path``, reading only its first 24 bytes."""
    with open(path, "rb") as f:
        return png_size(f.read(24))


def read_png(path, **options) -> np.ndarray:
    """Read the PNG at ``path``; options as for :func:`decode_png`."""
    with open(path, "rb") as f:
        return decode_png(f.read(), **options)
