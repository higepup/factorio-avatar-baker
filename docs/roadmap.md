# Roadmap

Milestones and their GitHub issues (milestones "M1: one avatar end-to-end" and
"M2: any humanoid"). Issue numbers: M1-n = #n, M1-D1–D3 = #20–22, M2-n = #(22 + n),
M2-D1–D3 = #38–40, M2-tiers = #41. Each issue body names its roadmap id; "blocked by" links on GitHub show
the dependencies. The issues are the source of truth once work starts; this page is the
overview. Each has one `area:` label (see
[workflow.md](workflow.md): different areas can run in parallel). The M1 contract uses
vanilla frame counts (22, mining 26), 18 directions + flipped shadow for the ground gun run
(mech 40) and the vanilla 4 tiers (M1-D1–D3, decided). Open questions are separate
`status: needs-design` issues.

Label choices to confirm: the extension skeleton (M1-1) counts as `contract`, outfits as
`render`, "Make Factorio copy" as `rig`, and the frame-file naming sits in the contract so
render and output don't share code.

## M1: one avatar end-to-end as an extension

| # | Title | Area | Depends on | Notes |
|---|---|---|---|---|
| M1-1 | Extension skeleton: manifest, register, pytest setup | contract | – | builds and enables on 4.5 and 5.1 |
| M1-2 | Humanoid bone set (VRM 1.0, required/optional) | contract | M1-1 | |
| M1-3 | Animations, tiers, camera, crop boxes, frame-file naming | contract | M1-2 | values decided in M1-D1–D3 |
| M1-4 | Sheet layout maths (8192 px, lines_per_file) | contract | M1-3 | |
| M1-5 | "Make Factorio copy" working copy | rig | M1-1 | original never written |
| M1-6 | Armature pick, bone-map storage, known Mixamo/prototype map | rig | M1-2, M1-5 | attribute access (5.0) |
| M1-7 | Sample times for loop and once | motion | M1-3 | plain floats |
| M1-8 | Built-in procedural poses + per-animation action property | motion | M1-6, M1-7 | no `action.fcurves` |
| M1-9 | Mixamo clip import and retarget | motion | M1-8 | needs-local |
| M1-10 | Research: background worker launch on 4.5 / 5.0 / 5.1 | render | M1-1 | `--addons`, RAM per worker |
| M1-11 | Outfits per tier: save and apply | render | M1-3, M1-10 | |
| M1-12 | Factorio scene builder (camera, sun, shadow plane, props) | render | M1-11, M1-6 | idempotent |
| M1-13 | Colour and shadow passes (Cycles) | render | M1-12 | border = crop box |
| M1-14 | Background workers: lock, stamp, resume, progress, subsets | render | M1-13, M1-8 | `Popen.poll()` only |
| M1-15 | Minimal PNG read/write (zlib + numpy) | output | M1-1 | |
| M1-16 | Sheet packing, shadow mask, stand-ins, sheet checker | output | M1-4, M1-15 | |
| M1-17 | Mod writer (info.json, Lua, locale) | output | M1-16 | byte-identical Lua, snapshot test |
| M1-18 | Panel: copy, outfits, clips, preview | ui | M1-5, M1-9, M1-11, M1-12 | needs-local |
| M1-19 | Panel: render, progress, mod output | ui | M1-18, M1-14, M1-17 | needs-local; plays in Factorio |
| M1-D1 | Frame counts: 16 or vanilla 22/26? | contract | – | decided: vanilla 22/26 |
| M1-D2 | Ground gun run: 18 dirs + flipped shadow, or 40? | contract | – | decided: 18 + flipped shadow; mech 40 |
| M1-D3 | Tiers configurable, or the vanilla 4? | contract | – | decided: vanilla 4; configurable → M2 (#41) |

```
contract: M1-1 → M1-2 → M1-3 → M1-4
rig:      M1-5 (M1-1) → M1-6 (M1-2)
motion:   M1-7 (M1-3) → M1-8 (M1-6) → M1-9
render:   M1-10 (M1-1) → M1-11 (M1-3) → M1-12 (M1-6) → M1-13 → M1-14 (M1-8)
output:   M1-15 (M1-1) → M1-16 (M1-4) → M1-17
ui:       M1-18 (M1-5, M1-9, M1-11, M1-12) → M1-19 (M1-14, M1-17)
```

Parallel waves: (1) M1-1 · (2) M1-2, M1-5, M1-10, M1-15 · (3) M1-3, M1-6 ·
(4) M1-4, M1-7, M1-11 · (5) M1-16, M1-8, M1-12 · (6) M1-17, M1-9, M1-13 ·
(7) M1-14, M1-18 · (8) M1-19.

## M2: any humanoid

| # | Title | Area | Depends on | Notes |
|---|---|---|---|---|
| M2-1 | Research: VRM add-on humanoid data (0.x and 1.0) | rig | M1-6 | |
| M2-2 | Name normalisation + naming-scheme tables | rig | M2-1 | NOTICE for borrowed tables |
| M2-3 | VRM add-on map as first source | rig | M2-2 | |
| M2-4 | Topology fallback, facing detection, digitigrade warning | rig | M2-3 | |
| M2-5 | Texture finder | rig | M2-4 | reports, never guesses |
| M2-6 | Research: bundled CC0 clip set (Quaternius), mining gap | motion | – | |
| M2-7 | Retarget from any mapped source rig | motion | M2-2 | |
| M2-8 | Bundle CC0 clips | motion | M2-6, M2-7 | code and Use Bundled Clips with M2-15 (#37); the .blend is built locally from the pack (needs-local, [dev.md](dev.md#bundled-clips)) |
| M2-9 | "Clean toon" look + optional outline | render | M1 | needs-local |
| M2-10 | Research: EEVEE benchmark and shadow pass | render | M2-9 | needs-local |
| M2-11 | Engine option: EEVEE or Cycles | render | M2-10 | |
| M2-12 | Mod naming from a character name | output | M1 | portal name rules |
| M2-13 | Export zip | output | M2-12 | forward slashes, `name_version` folder |
| M2-14 | Mapping UI + find textures + add-on hints | ui | M2-4, M2-5 | needs-local |
| M2-15 | Look, engine, name, export controls | ui | M2-14, M2-8, M2-11, M2-13 | needs-local; VRM/MMD end-to-end |
| M2-D1 | EEVEE default, Cycles fallback? | render | M2-10 | decided: Cycles default, EEVEE option |
| M2-D2 | Fast/Best quality and 2× resolution? | render | – | decided: Fast and 1× default, Best and 2× options ([decision 0038](decisions/0038-quality-presets-and-resolution.md)); #39 |
| M2-D3 | Working copy: strip or only hide unseen meshes? | rig | – | decided: strip in a render copy for the workers ([render-copy.md](render-copy.md)) |
| M2-tiers | Configurable armor tiers | contract | – | needs-design; #41 |

```
rig:    M2-1 → M2-2 → M2-3 → M2-4 → M2-5
motion: M2-6;  M2-7 (M2-2) → M2-8 (M2-6)
render: M2-9 → M2-10 → M2-11
output: M2-12 → M2-13
ui:     M2-14 (M2-4, M2-5) → M2-15 (M2-8, M2-11, M2-13)
```

Parallel waves: (1) M2-1, M2-6, M2-9, M2-12 · (2) M2-2, M2-10, M2-13 · (3) M2-3, M2-7, M2-11 ·
(4) M2-4, M2-8 · (5) M2-5 · (6) M2-14 · (7) M2-15.

## Open questions (owner)

1. Bundled clip set and mining: decided (seven UAL1 clips, procedural mining; [cc0-clips.md](cc0-clips.md#decided)).
2. Mod `thumbnail.png` and a small "server copy": not in a milestone yet.
3. Do locale files count in the multiplayer checksum? Unverified; treated as fixed.
4. Configurable armor tiers (M2-tiers, #41).
