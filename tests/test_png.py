# SPDX-License-Identifier: GPL-3.0-or-later
"""PNG reader/writer: round trips, Blender-saved fixtures, every filter type, errors."""

import importlib
import struct
import zlib
from pathlib import Path

import numpy as np
import pytest
from conftest import PACKAGE

png = importlib.import_module(f"{PACKAGE}.output.png")

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "png"
RNG = np.random.default_rng(15)


def _sprite(height=37, width=53):
    """RGBA with transparent background, gradients and noise: exercises every filter."""
    y, x = np.mgrid[:height, :width]
    img = np.zeros((height, width, 4), np.uint8)
    img[..., 0] = (x * 5) % 256
    img[..., 1] = (y * 7) % 256
    img[..., 2] = RNG.integers(0, 256, (height, width))
    img[..., 3] = np.where((x - width / 2) ** 2 + (y - height / 2) ** 2 < 150, 255, 0)
    img[::3, ::4, 3] = 128
    return img


def _chunks(data):
    return [kind for kind, _ in png._chunks(data)]


@pytest.mark.parametrize("row_filter", ["adaptive", "none", "sub", "up", "average", "paeth"])
def test_round_trip_rgba(row_filter):
    img = _sprite()
    data = png.encode_png(img, row_filter=row_filter)
    assert data.startswith(png.SIGNATURE)
    assert _chunks(data) == [b"IHDR", b"IDAT", b"IEND"]
    np.testing.assert_array_equal(png.decode_png(data), img)


def test_round_trip_file(tmp_path):
    img = _sprite(1, 1)
    path = tmp_path / "one.png"
    png.write_png(path, img)
    np.testing.assert_array_equal(png.read_png(path), img)


def test_round_trip_wide_rows():
    """Sub reconstruction of a long row must not overflow."""
    img = np.full((2, 4000, 4), 255, np.uint8)
    np.testing.assert_array_equal(png.decode_png(png.encode_png(img, row_filter="sub")), img)


@pytest.mark.parametrize("channels", [1, 2, 3])
def test_fewer_channels_expand_to_rgba(channels):
    img = _sprite()[..., :channels]
    got = png.decode_png(png.encode_png(img))
    grey = channels <= 2
    np.testing.assert_array_equal(got[..., :3], np.repeat(img[..., :1], 3, 2) if grey else img)
    expected_alpha = img[..., -1] if channels == 2 else 255
    np.testing.assert_array_equal(got[..., 3], expected_alpha)


def test_grey_2d_array():
    img = _sprite()[..., 0]
    data = png.encode_png(img)
    assert data[25] == 0  # colour type: grey
    np.testing.assert_array_equal(png.decode_png(data)[..., 0], img)


def test_round_trip_16bit():
    img = RNG.integers(0, 65536, (9, 11, 4), dtype=np.uint16)
    data = png.encode_png(img)
    assert data[24] == 16  # bit depth
    np.testing.assert_array_equal(png.decode_png(data, keep_16bit=True), img)
    expected8 = ((img.astype(np.uint32) * 255 + 32767) // 65535).astype(np.uint8)
    np.testing.assert_array_equal(png.decode_png(data), expected8)


def test_8bit_as_16bit():
    img = _sprite()
    np.testing.assert_array_equal(
        png.decode_png(png.encode_png(img), keep_16bit=True), img.astype(np.uint16) * 257
    )


# --- independent checks: hand-built files, not our own writer ------------------------------


def _chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def _reference_filter(raw, kinds, bpp):
    """PNG spec filtering, one byte at a time, written separately from the module."""
    out = bytearray()
    prev = bytes(len(raw[0]))
    for row, kind in zip(raw, kinds, strict=True):
        out.append(kind)
        for i, value in enumerate(row):
            a = row[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if kind == 0:
                pred = 0
            elif kind == 1:
                pred = a
            elif kind == 2:
                pred = b
            elif kind == 3:
                pred = (a + b) // 2
            else:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else b if pb <= pc else c
            out.append((value - pred) % 256)
        prev = row
    return bytes(out)


def _hand_built(img, kinds, *, color_type=6, depth=8, extra=(), idat_parts=1):
    height, width = img.shape[:2]
    channels = img.shape[2]
    raw_img = img.astype(">u2") if depth == 16 else img
    bpp = channels * depth // 8
    rows = [bytes(r) for r in np.ascontiguousarray(raw_img).view(np.uint8).reshape(height, -1)]
    stream = zlib.compress(_reference_filter(rows, kinds, bpp))
    step = -(-len(stream) // idat_parts)
    idats = [_chunk(b"IDAT", stream[i : i + step]) for i in range(0, len(stream), step)]
    ihdr = struct.pack(">IIBBBBB", width, height, depth, color_type, 0, 0, 0)
    return b"".join([png.SIGNATURE, _chunk(b"IHDR", ihdr), *extra, *idats, _chunk(b"IEND", b"")])


def test_every_filter_type_mixed_rows_hand_built():
    img = _sprite(height=20)
    kinds = [i % 5 for i in range(20)]
    data = _hand_built(img, kinds, extra=[_chunk(b"tEXt", b"Comment\x00fixture")], idat_parts=4)
    assert _chunks(data).count(b"IDAT") == 4
    np.testing.assert_array_equal(png.decode_png(data), img)


@pytest.mark.parametrize("kind", range(5))
def test_each_filter_type_rgb_hand_built(kind):
    img = _sprite()[..., :3]
    data = _hand_built(img, [kind] * img.shape[0], color_type=2)
    np.testing.assert_array_equal(png.decode_png(data)[..., :3], img)


def test_16bit_rgb_hand_built_paeth():
    img = RNG.integers(0, 65536, (6, 7, 3), dtype=np.uint16)
    data = _hand_built(img, [4, 3, 1, 2, 0, 4], color_type=2, depth=16)
    got = png.decode_png(data, keep_16bit=True)
    np.testing.assert_array_equal(got[..., :3], img)
    assert np.all(got[..., 3] == 65535)


def test_palette_with_trns():
    palette = np.array([[255, 0, 0], [0, 255, 0], [0, 0, 255]], np.uint8)
    index = np.array([[0, 1, 2], [2, 1, 0]], np.uint8)[..., None]
    extra = [_chunk(b"PLTE", palette.tobytes()), _chunk(b"tRNS", bytes([0, 128]))]
    got = png.decode_png(_hand_built(index, [0, 1], color_type=3, extra=extra))
    np.testing.assert_array_equal(got[..., :3], palette[index[..., 0]])
    np.testing.assert_array_equal(got[..., 3], [[0, 128, 255], [255, 128, 0]])


def test_rgb_trns_colour_key():
    img = np.array([[[1, 2, 3], [4, 5, 6]]], np.uint8)
    extra = [_chunk(b"tRNS", struct.pack(">3H", 4, 5, 6))]
    got = png.decode_png(_hand_built(img, [0], color_type=2, extra=extra))
    np.testing.assert_array_equal(got[0, :, 3], [255, 0])


# --- files saved by Blender (see fixtures/png/make_fixtures.py) ----------------------------


@pytest.mark.parametrize("stem", ["blender_rgba8", "blender_rgb8", "blender_rgba16"])
def test_reads_blender_saved_png(stem):
    expected = np.load(FIXTURES / "expected.npz")[stem]
    got = png.read_png(FIXTURES / f"{stem}.png", keep_16bit=stem.endswith("16"))
    assert got.shape == (16, 24, 4)
    np.testing.assert_array_equal(got[..., : expected.shape[2]], expected)
    if expected.shape[2] == 3:
        assert np.all(got[..., 3] == 255)


def test_blender_fixtures_use_every_filter_type():
    """Keeps the fixtures meaningful: between them, Blender's files use all five filters."""
    seen = set()
    for path in FIXTURES.glob("blender_*.png"):
        data = path.read_bytes()
        chunks = dict(png._chunks(data))
        (height,) = struct.unpack(">I", chunks[b"IHDR"][4:8])
        raw = zlib.decompress(chunks[b"IDAT"])
        stride = len(raw) // height
        seen |= {raw[y * stride] for y in range(height)}
    assert seen == {0, 1, 2, 3, 4}


# --- errors --------------------------------------------------------------------------------


def test_rejects_bad_signature():
    with pytest.raises(png.PngError, match="signature"):
        png.decode_png(b"GIF89a" + bytes(20))


def test_rejects_bad_crc():
    data = bytearray(png.encode_png(_sprite(2, 2)))
    data[30] ^= 0xFF  # inside IHDR body
    with pytest.raises(png.PngError, match="CRC"):
        png.decode_png(bytes(data))


def test_rejects_truncated():
    data = png.encode_png(_sprite(4, 4))
    with pytest.raises(png.PngError):
        png.decode_png(data[:-20])


def test_rejects_interlaced():
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 1)
    idat = zlib.compress(bytes(5))
    data = png.SIGNATURE + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")
    with pytest.raises(png.PngError, match="interlaced"):
        png.decode_png(data)


@pytest.mark.parametrize(
    "pixels",
    [
        np.zeros((2, 2, 5), np.uint8),
        np.zeros((2, 2, 4), np.float32),
        np.zeros((0, 2, 4), np.uint8),
        np.zeros(4, np.uint8),
    ],
)
def test_writer_rejects_bad_arrays(pixels):
    with pytest.raises(png.PngError):
        png.encode_png(pixels)


def test_writer_rejects_unknown_filter():
    with pytest.raises(png.PngError, match="filter"):
        png.encode_png(_sprite(2, 2), row_filter="best")


def test_blank_png():
    data = png.blank_png(300, 7)
    assert png.png_size(data) == (300, 7)
    assert (png.decode_png(data) == 0).all()
    assert png.decode_png(data).shape == (7, 300, 4)
    assert len(png.blank_png(3520, 7680)) < 100_000  # streamed zeros compress to little
    with pytest.raises(png.PngError):
        png.blank_png(0, 5)


def test_png_size(tmp_path):
    path = tmp_path / "a.png"
    png.write_png(path, _sprite(37, 53))
    assert png.read_png_size(path) == (53, 37)
    with pytest.raises(png.PngError, match="signature"):
        png.png_size(b"GIF89a" + bytes(30))
