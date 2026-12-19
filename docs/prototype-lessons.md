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

## EEVEE vs Cycles (this repo)

Measured with `scripts/bench_engines.py` ([dev.md](dev.md#benchmark)) in a cloud container:
4-core Xeon, **no GPU**. Cycles ran on the CPU. EEVEE ran through headless EGL on Mesa's
llvmpipe, which is software GL on the same 4 cores. The subject is the box test rig, not an
avatar: no textures, 54 faces or 122,904 with `--subdivide 6`. Colour is 16 samples and
shadow 4 for both engines. Seconds per render, mean of 6 frames after one warm-up
(running, direction 1):

| Blender, faces | Cycles colour / shadow | EEVEE colour / shadow |
|---|---|---|
| 5.1, 54 | 0.08 / 0.09 | 3.35 / 1.37 |
| 5.1, 122,904 | 0.10 / 0.11 | 4.23 / 1.45 |
| 4.5, 122,904 | 0.20 / 0.14 | 4.14 / 1.37 |

Worker render of `none:running:0-3` (88 frames, colour + shadow), wall time including the
children's start, on 5.1. Extrapolated to a full render (6152 frames, 11,116 renders):

| Faces | Engine | 1 worker | 2 workers | 3 workers |
|---|---|---|---|---|
| 54 | Cycles | 14.1 s (≈ 16 min full) | 11.0 s (13 min) | 11.6 s (13 min) |
| 54 | EEVEE | 411 s (≈ 8.0 h full) | 375 s (7.3 h) | 371 s (7.2 h) |
| 122,904 | Cycles | 19.1 s (≈ 22 min full) | 16.6 s (19 min) | 16.6 s (19 min) |
| 122,904 | EEVEE | 499 s (≈ 9.7 h full) | 412 s (8.0 h) | 422 s (8.2 h) |

What this does and does not show:

- Software EEVEE is about 40× slower than Cycles CPU. These numbers say nothing about EEVEE
  on a GPU. They only show that EEVEE without a GPU is unusable, so Cycles has to stay
  available as a fallback.
- Both engines' workers compete for the same 4 cores, so going past 2 workers gains nothing
  here.
- Cycles on the box rig is far below the prototype's ~1.3 s per colour frame because the rig
  has no textures, hair or alpha-blended materials. Real avatar numbers are needs-local.
- The EEVEE shadow pass (4 samples) costs about a third of its colour pass. Posing costs
  under 0.01 s on the test rig.

### On a GPU desktop (the owner's test avatar)

Same script on a Windows desktop: Ryzen 9 7950X3D (16 cores), **NVIDIA GeForce RTX 4070**
(12 GB), Blender 5.1.2. The subject is the owner's test avatar (~51,000 faces, textures,
alpha-blended hair and tail, toon look). Cycles ran on the **CPU**, because the
preferences had no Cycles compute device, as a real render would use them. EEVEE used the
GPU. Other programs kept the GPU at ~95 % load during the whole run, including a running
game renderer. So the EEVEE numbers are pessimistic.

Seconds per render (running, direction 1, mean of 6 frames after one warm-up):

| Engine | colour | shadow | pose |
|---|---|---|---|
| Cycles (CPU) | 1.09 | 0.72 | 0.20 |
| EEVEE (GPU) | 1.18 | 0.85 | 0.25 |
| Cycles (OptiX, extra run) | 1.59 | 1.03 | 0.22 |

Worker render of `none:running:0-7` (176 frames, colour + shadow), wall time including the
children's start. Extrapolated to a full render (6152 frames):

| Engine | 1 worker | 2 workers | 3 workers |
|---|---|---|---|
| Cycles (CPU) | 398 s, 2.26 s/frame (≈ 3.9 h full) | 232 s (≈ 2.3 h) | 190 s (≈ 1.8 h) |
| EEVEE (GPU) | 417 s, 2.37 s/frame (≈ 4.1 h full) | 222 s (≈ 2.2 h) | 190 s (≈ 1.8 h) |

- On this desktop the two engines are about as fast as each other. Both scale to 3
  workers (about 2.1× faster than 1 worker). The per-render cost looks like it is mostly
  fixed (scene sync, border render, PNG) rather than samples.
- GPU memory with EEVEE workers is about 0.5 GB above the Cycles run at the median. The
  peak is about 2 GB above that, at 11.3 of 12.3 GB in use with 3 workers, but other
  programs held ~9 GB. Measured with `nvidia-smi` once a second; Windows does not show
  memory per process.
- Look, judged on the same frames: EEVEE shows the textures and the alpha-blended hair and
  tail correctly, and the silhouette matches Cycles. The EEVEE colour frames are brighter
  (mean RGB ~115 vs ~86 in Cycles), and the tail looks lighter and more see-through.
- Shadow: the shape matches (IoU ≈ 0.76 at alpha > 40; Cycles' 4-sample catcher is noisy).
  But the strength differs. The EEVEE umbra has alpha 254, and the Cycles umbra 163,
  because Cycles' world light fills the shadow and the EEVEE pass leaves the world out
  ([decision 0036](decisions/0036-eevee-shadow-white-ground.md)). So switching engines
  makes the in-game shadow darker.

## Quality presets and 2× (this repo)

`scripts/bench_engines.py --engines CYCLES --workers 1 --units none:running:0-1
--subdivide 6 --quality … --resolution …` in the same 4-core cloud container (no GPU), box
rig with 122,904 faces, `bpy` 4.5. Seconds per render (mean of 6 after a warm-up), and the
1-worker render of 44 frames (colour + shadow) with its extrapolation to a full render:

| Preset, resolution | colour / shadow s | worker s per frame | full render | vs Fast 1× |
|---|---|---|---|---|
| Fast, 1× | 0.20 / 0.15 | 0.37 | ≈ 38 min | 1 |
| Best, 1× | 0.26 / 0.40 | 0.67 | ≈ 69 min | 1.8× |
| Fast, 2× | 0.53 / 0.43 | 0.97 | ≈ 100 min | 2.6× |
| Best, 2× | 0.77 / 1.42 | 2.19 | ≈ 225 min | 5.9× |

- 2× costs 2.6× here, in line with the prototype's ~3×.
- Best's extra cost is mostly the shadow pass (16 samples on a catcher with 0 bounces).
- Applied to the owner's 1.8 h for Fast 1× (Cycles CPU, 3 workers), Best would take about
  3.3 h and 2× about 5 h. On a real avatar the fixed per-render cost is larger, so Best may
  cost relatively less there; measuring it is needs-local. These numbers set the defaults
  to Fast and 1× ([decision 0037](decisions/0037-quality-presets-and-resolution.md)).
