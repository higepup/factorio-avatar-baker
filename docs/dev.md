# Development

Nothing to build yet. Planned toolchain:

- Blender 4.5 LTS and 5.1 for testing (minimum 4.5, [decision 0002](decisions/0002-blender-4-5-minimum.md)).
- Python 3.11+ with `ruff` and `pytest` for code that runs without Blender (`contract/`, `output/`).
- Checks:
  ```
  ruff check .
  python -m pytest tests
  ```
- Headless Blender tests (planned): `blender -b --factory-startup --python-exit-code 1 --python tests/blender/run.py`,
  using a small CC0 test humanoid committed under `tests/assets/`.
- Install for manual testing: `blender --command extension build`, then install the zip from
  Preferences → Get Extensions → Install from Disk. Or link the repo folder into the user
  extensions repository for live editing.
- Private test avatars and clips go in `local/` (gitignored), never in commits.
