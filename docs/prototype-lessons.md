# Lessons from the prototype

A single-file prototype (one Blender script for one VRChat avatar, not in this repo) produced
a working skins-factored mod in multiplayer. What it proved and measured:

## What worked

- Separate working copy of the avatar .blend; scene, camera, sun, shadow catcher and props
  built by code, idempotently.
- Outfit presets per tier stored as JSON on the scene (visible objects + shape key values).
- Scripted poses written as world-axis rotations, converted to bone basis:
  `basis = R⁻¹ · Qparent⁻¹ · (E · Qparent) · R`. Base pose (tail, ears) layered on top.
- Mixamo import: retarget onto the avatar as `mx_<file>` actions; ~20 s per clip.
- Fixed crop boxes → identical Lua every render → mod stays 1.0.0 (checksum test confirmed).
- Background render: ~10 parallel Blender workers, lock file, resume of existing frames,
  stamp file that discards stale frames, progress JSON shown in the panel.
- Per-tier render buttons; unrendered tiers get copies of the default sheets or transparent stand-ins.
- A checker script validating every sheet's size against the layout.

## Numbers (Ryzen 9 7950X3D, RTX 4070, Blender 5.1, ~200×220 px frames)

| Setting | Time |
|---|---|
| GPU OptiX / CUDA / CPU per frame (single process) | 2.3 / 2.2 / 1.7 s |
| Render border = crop box | colour 2.2 → 1.5 s |
| Samples 48 / 16 / 8 with denoise | 1.5 / 1.3 / 1.25 s (16 looks the same as 48) |
| Shadow: 4 samples, 0 bounces, border | 1.09 s |
| 8 → 10 workers, full render (9296 renders, 4 tiers) | 34 min rendering, 40 min total |
| 2× resolution | colour 4.0 s, shadow 5.9 s per frame |

- Hidden clothes cost nothing. Posing costs ~0.4 s, an empty scene ~0.6 s of overhead per render.
- GPU loses for tiny frames because of per-render overhead.
- 12 workers was ~13% faster but tight on RAM (~1.4 GB per worker).

## Mistakes not to repeat

- Two renders sharing a temp folder: one deleted the other's frames. → a lock with a live-process check.
- Code stored inside the .blend went stale and crashed. → the extension is the only code.
- Blender 5 registered properties read with `scene["x"]` returned nothing. → attribute access.
- Timeline left at 1–250 made clip previews freeze after the clip ended. → preview sets the frame range.
- numpy int64 in JSON crashed the save. → cast to int.
- Zips built with PowerShell 5.1 had backslash paths, which Factorio rejects. → forward slashes.
- Missing textures in the avatar file were inherited by the copy; report them, don't guess.
