# Texture finder

`rig/textures.py` links missing base-colour textures from a folder the user picks, by name.
Anything it can't match to exactly one file is reported and left as it was
([decision 0019](decisions/0019-texture-finder-by-name.md)). Design: `design/features/import-and-map.md`
step 4; `design/features/render.md` ("never fixed by guessing").

## Which materials

The materials on the scene's mesh objects (each once). For each, the base colour is the
`Base Color` input of the Principled BSDF that feeds the active Material Output (else the
first Principled BSDF):

| State | What happens |
|---|---|
| Image nodes upstream of Base Color all load (file exists, packed, or generated) | fine, untouched |
| An upstream Image Texture node's file is missing, has no file path, or the node has no image | matched by the image's file name, then the material name |
| No Image Texture node upstream of Base Color (not linked, or a colour/RGB node) | a plain colour on purpose (eye whites, solid colours): fine, untouched, not warned about, even when a file has the material's name |
| No Principled BSDF, and some image in the tree is missing | reported ("no Principled BSDF base colour"); MToon/MMD group shaders land here |
| No Principled BSDF, nothing missing | fine |

"Missing" = `image.source == "FILE"`, not packed, and `filepath` is empty or
`bpy.path.abspath(filepath)` is not a file. Only a material with such an image node counts as
missing a texture (`missing_base_colour`), so the finder never adds a node to a material.

## Matching (pure Python, `match_texture`)

The folder is scanned recursively for `IMAGE_EXTENSIONS` (`TextureIndex.scan`). Steps, first
hit wins; a step with two or more files is a tie: reported, no later step runs.

1. `file name`: the missing image's file name, case ignored. Stored paths are split on `/` and
   `\` (`file_name`), because Windows paths from FBX files keep their backslashes, and Blender's
   save on Linux remaps them to `//../../C:/...`.
2. `file stem`: same stem, another image extension (`hair_col.TGA` → `Hair_Col.png`).
3. `material name`: stem equals the material name; both compared case-folded with
   non-alphanumerics removed, and Blender's `.001` suffix dropped (`material_key`).
4. `material name + suffix`: the same, plus one of `BASE_COLOUR_SUFFIXES` (`_BaseColor`,
   `_albedo`, `_diffuse`, `_diff`, `_color`, `_MainTex`, `_texture`...). No very short
   suffixes (`d`, `col`, `tex`): with separators removed they turn other names into this
   material's (`Hea` + `d` = `Head`, `La` + `tex` = `Latex`), and `_col`/`_tex` don't say
   base colour. A file named that way is reported; step 1 or 2 still finds it when the
   missing image had that name (`hair_col.TGA` → `Hair_Col.png`).

Steps 3–4 only run when the base colour has one image node. With several
missing images (a mix), each must match by its own file name.

## Linking

- Matched by file name or stem: the existing image's `filepath` is set and the image reloaded,
  so every material sharing it is fixed.
- Matched by material name: `bpy.data.images.load(check_existing=True)` and put on that node,
  so a shared image isn't changed for other materials.
- Paths are stored relative to the open .blend (`//...`) when possible (`bpy.path.relpath`),
  absolute across Windows drives.

`find_textures(scene, folder)` returns a `TextureReport`: `linked` (material → files),
`unmatched` (material → reason), `fine`; `summary()` is the operator's one-line report.
`missing_base_colour(scene)` lists materials that still have a missing base-colour image.

## Operators and the working copy

- **Find Textures** (`factorio_avatar_baker.find_textures`, `rig/operators.py`): a folder
  picker (`directory`), then `find_textures`. Refuses unless the open file is a working copy
  (`copy_of`), so the original is never changed. Reports INFO when all matched, WARNING with
  the unmatched materials and reasons otherwise. Undoable.
- **Make Factorio Copy** warns after the copy when `missing_base_colour` lists materials, and
  points to Find Textures.

## Tests

`tests/test_textures.py` (matching, no Blender); `tests/blender/textures_check.py` writes PNGs
with `output/png.py`, builds materials with a Windows path, a relative path with another
extension, a shared image, an image with no file path, a plain colour (with a file of its exact
name in the folder: not warned about, not changed), a tie and a non-Principled shader, makes the
copy, runs the finder and the operator, saves and reopens. Passes with `bpy` 4.5 and 5.1 from PyPI.
