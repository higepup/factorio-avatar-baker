# Development

The repo root is the extension package: `blender_manifest.toml` and `__init__.py` sit at the
top, subpackages next to them ([architecture.md](architecture.md)).

## Toolchain

- Blender 4.5 LTS and 5.1 for testing (minimum 4.5, [decision 0002](decisions/0002-blender-4-5-minimum.md)).
- Python 3.11+ with `ruff`, `pytest` and `numpy` (Blender ships numpy) for code that runs without Blender. Config is in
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

## Build and install

- Build from the repo root: `blender --command extension build` (writes
  `factorio_avatar_baker-<version>.zip`; `--output-dir <dir>` to put it elsewhere).
  `blender --command extension validate` checks the manifest only.
- What goes into the zip is set by `[build] paths_exclude_pattern` in the manifest:
  docs, design, tests, scripts and tool config stay out. Add new non-extension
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
  `uv venv -p 3.11 <dir>` then `uv pip install "bpy==4.5.*"` (4.5 needs Python 3.11; 5.1+ is
  for 3.13). Enough for scripts such as `tests/fixtures/png/make_fixtures.py`; it can't build
  or install the extension.

## Planned

- Headless Blender tests: `blender -b --factory-startup --python-exit-code 1 --python tests/blender/run.py`,
  using a small CC0 test humanoid committed under `tests/assets/`.

Private test avatars and clips go in `local/` (gitignored), never in commits.
