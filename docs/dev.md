# Development

The repo root is the extension package: `blender_manifest.toml` and `__init__.py` sit at the
top, subpackages next to them ([architecture.md](architecture.md)).

## Toolchain

- Blender 4.5 LTS and 5.1 for testing (minimum 4.5, [decision 0002](decisions/0002-blender-4-5-minimum.md)).
- Python 3.11+ with `ruff`, `pytest` and `numpy` (Blender ships numpy) for code that runs without Blender. Optional: `lupa` (Lua in Python) lets `tests/test_mod.py` run the generated Lua; without it those tests skip. Config is in
  `pyproject.toml` (tool config only; the extension is described by the manifest).

## Checks (no Blender needed)

```
ruff check .
python -m pytest tests
```

`tests/conftest.py` loads the repo root as the package `factorio_avatar_baker` (the
manifest id), so relative imports between subpackages work as they do in Blender. Only
`ui/` may import `bpy` at import time; elsewhere import it inside functions or modules
that only Blender loads. `tests/test_smoke.py` fails if a non-ui package pulls in `bpy`.
Modules that define Blender classes (e.g. `rig/operators.py`) import `bpy` at the top and
are imported only by the root `register()`.

## Headless Blender checks

`tests/blender/*_check.py` are scripts that run inside Blender and print `ALL CHECKS PASSED`.
`tests/test_blender.py` runs each one and is skipped when no Blender is found:

- `BLENDER=<path to blender>` (or `blender` on PATH): runs
  `blender -b --factory-startup --python-exit-code 1 --python <script>`.
- `BPY_PYTHON=<python>`: a Python 3.11 venv with the PyPI `bpy` module
  (`pip install bpy==4.5.*`, ~370 MB, the same Blender build as a module); handy where
  download.blender.org isn't reachable. The scripts end with `os._exit`, because the
  module can hang at interpreter exit.

Each script gets its own `HOME` and `FAB_TEST_DIR` (temp folders) from the pytest wrapper.
A script that needs something else prints `SKIPPED: <reason>` and exits 0; the wrapper skips it.
Helpers that aren't checks themselves (e.g. `workers_child.py`, the child process of
`workers_check.py`) don't end in `_check.py`.

- `VRM_ADDON_DIR=<clone of https://github.com/saturday06/VRM-Addon-for-Blender>` (or its
  `src/io_scene_vrm`) for `vrm_map_check.py`: it links the add-on into `$HOME`'s user add-ons,
  enables it, imports the add-on's own `tests/resources/vrm/<version>/out/basic_armature*.vrm`
  when the clone has them, builds maps through its API, then reopens the file with the add-on
  disabled. A shallow clone of a release tag is enough (`git clone --depth 1 --branch v4.10.6`).
  Tested with `bpy` 4.5 and 5.1 from PyPI.

## Benchmark

`scripts/bench_engines.py` times each engine's colour and shadow render (one warm-up frame,
then `--frames`) and a worker render of `--units` with `--workers 1,2,3`, then prints Markdown
tables and a `BENCH {json}` line. Without a .blend it uses the box test rig
(`--subdivide 6` ≈ 120k faces); with a working copy it renders that file's scene.
`--quality FAST|BEST` and `--resolution 1|2` time a preset and resolution
([passes.md](passes.md#quality-presets)):

```
blender -b <working copy.blend> --python scripts/bench_engines.py -- --units none:running:0-7
```

EEVEE on Linux needs `libEGL.so.1` (see [blender-platform.md](blender-platform.md#eevee-vs-cycles)).

## Bundled clips

The extension ships `motion/bundled/ual_clips.blend` ([motion.md](motion.md#bundled-clips-bundlepy-bundledpy)),
made from Quaternius's Universal Animation Library, free Standard tier (CC0; download from
https://quaternius.com/packs/universalanimationlibrary.html, which links to itch.io):

```
blender -b --factory-startup --python scripts/build_bundled_clips.py -- "<unzipped pack>/Unity/UAL1_Standard.fbx"
```

Give it the pack's `Unity/UAL1_Standard.fbx` (a folder also works, but then every FBX and
glTF in it is imported, root-motion twins included). It takes the seven clips by name, refuses
with the names it found when one is missing, and prints the file size (about 2.3 MB, see
[cc0-clips.md](cc0-clips.md#size)). Commit the .blend; `.gitignore` doesn't exclude it and the manifest ships it.
Cloud sessions can't reach itch.io, so this is a local step.

## Build and install

- Build from the repo root: `blender --command extension build` (writes
  `factorio_avatar_baker-<version>.zip`; `--output-dir <dir>` to put it elsewhere).
  `blender --command extension validate` checks the manifest only.
- What goes into the zip is set by `[build] paths_exclude_pattern` in the manifest:
  docs, design, tests, scripts, top-level `*.md` files and tool config stay out. Add new non-extension
  top-level folders there.
- Install for manual testing: Preferences → Get Extensions → Install from Disk, or link
  the repo folder into the user extensions repository for live editing.
- Headless install + enable (as used to check a build):
  ```
  blender -b --factory-startup --python-exit-code 1 --python-expr "import bpy, addon_utils; bpy.ops.extensions.package_install_files(filepath='<zip>', repo='user_default', enable_on_install=True); assert addon_utils.check('bl_ext.user_default.factorio_avatar_baker')[1]"
  ```
  Set `HOME` to a temp folder to keep it out of your real Blender config.
- Linux release tarballs: https://download.blender.org/release/ (cloud sessions need that host allowed).
- Without that host, the `bpy` module from PyPI is headless Blender as a Python module:
  `uv venv -p 3.11 <dir>` then `uv pip install "bpy==4.5.*"` (4.5 and 5.0 need Python 3.11; 5.1+ is
  for 3.13). Enough for scripts such as `tests/fixtures/png/make_fixtures.py`; it can't build
  or install the extension.

## Planned

- A small CC0 test humanoid under `tests/assets/` for the rig and render checks.

Private test avatars and clips go in `local/` (gitignored), never in commits.
