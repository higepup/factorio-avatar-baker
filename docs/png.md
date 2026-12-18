# PNG reader and writer (`output/png.py`)

Own PNG code with zlib + numpy only ([decision 0004](decisions/0004-pure-python-no-wheels.md)):
no Pillow and no bpy, so it runs in tests and in the parent Blender without loading images
into `bpy.data`.

## API

- `encode_png(pixels, *, row_filter="adaptive", level=6) -> bytes`, `write_png(path, pixels, ...)`
- `decode_png(data, *, keep_16bit=False) -> ndarray`, `read_png(path, ...)`
- `blank_png(width, height) -> bytes`: fully transparent image (grey + alpha), streamed
  through zlib without a full-size array; used for stand-in sheets.
- `png_size(data)`, `read_png_size(path) -> (width, height)`: from the IHDR header only.
- `PngError` (a `ValueError`) for anything it can't read or write.

Arrays are `(height, width, channels)` with row 0 at the **top** (PNG order). Blender's
`Image.pixels` is bottom-up floats: flip with `[::-1]`.

## What it handles

| | Writer | Reader |
|---|---|---|
| Channels | 1–4 (grey, grey+alpha, RGB, RGBA); `(h, w)` = grey | grey, grey+alpha, RGB, RGBA, palette; always returns RGBA |
| Depth | `uint8` → 8-bit, `uint16` → 16-bit | 8 and 16 (palette: 8 only); 16-bit rounded to `uint8` unless `keep_16bit` |
| Filters | adaptive per row (libpng's min-sum-of-abs heuristic) or one fixed filter | all five, mixed per row |
| Chunks | IHDR, one IDAT, IEND | any number of IDATs; PLTE and tRNS used; other ancillary chunks ignored; CRCs checked |
| Not supported | – | Adam7 interlacing, bit depths 1/2/4 (Blender writes neither) |

## How decoding is vectorised

None/Sub/Up rows are one numpy step per row. Average and Paeth need the reconstructed left,
up and up-left pixels, so when any row uses them the image is walked by anti-diagonals
(`x + y = d`): every pixel on one diagonal depends only on earlier diagonals, so each
diagonal is one numpy step for all rows and filters at once (`h + w` steps).
Encoding filters from the original bytes, so it vectorises over the whole image.

Rough speed (one core, noisy RGBA): 256×256 decodes in ~0.03 s; a 2048×8192 sheet encodes in
~10 s (mostly zlib on noise) and decodes in ~4 s with Paeth rows.

## What Blender writes

Blender 4.5 `save_render` to PNG: one IDAT, filters chosen per row (all five occur), plus
ancillary chunks (`eXIf`, `oFFs`, `pHYs`, `tEXt` render metadata). 8-bit RGBA/RGB and 16-bit
RGBA are covered by fixtures in `tests/fixtures/png/` with Blender's own decoded pixels in
`expected.npz`; regenerate with `make_fixtures.py` (see its docstring). Blender also reads our
writer's output exactly (checked once with the `bpy` 4.5 wheel for every filter, RGB and 16-bit).
