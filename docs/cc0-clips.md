# CC0 clips to bundle

Which freely licensed clips cover each Factorio animation, what's missing, and how to fill the gaps.
Bundling rules are in [avatar-sources.md](avatar-sources.md#animation-clip-licences); frame counts are in
[factorio.md](factorio.md#vanilla-values).

## Sources

| Pack | Licence (source page) | Tiers | Formats | Rig |
|---|---|---|---|---|
| Universal Animation Library (UAL1), Mar 2025, 120+ clips | CC0: https://quaternius.com/packs/universalanimationlibrary.html | Standard free (44 clips, zip 13 MB on itch.io); Pro (all clips, 33 MB) and Source (+ .blend, 47 MB) paid | FBX, GLB; .blend only in Source | Shared humanoid rig, 54 animated bones incl. fingers and a `Root` above the hips |
| Universal Animation Library 2 (UAL2), Jan 2026, 130+ clips | CC0: https://quaternius.com/packs/universalanimationlibrary2.html | Standard free (42 clips, zip 9.7 MB); Source (all clips + .blend) paid | FBX, GLB; .blend only in Source | Same rig as UAL1, plus finger-tip `*_04_leaf_*` bones |

- Clip lists and the free/paid split come from the pack pages' tier images and from the data in
  Quaternius's animation viewer (https://quaternius.com/animviewer.html). Clip lengths and loop flags below are
  from that viewer's data (30 fps). The packs' own file names may differ slightly: check them on download.
- Both packs ship each clip twice in the engine exports, with and without root motion (`_RM`). For
  clips that have no `_RM` twin, the plain version is in place.
- The page says CC0 for the whole kit, paid tiers included. CC0 lets us bundle a paid-tier clip,
  but that hands out something the author sells, so no paid clip is bundled.
- Skeleton: the viewer retargets everything onto Godot's humanoid profile (`Hips`, `Spine`, `Chest`,
  `UpperChest`, `LeftUpperArm`, ...), which is our VRM target set one to one. The original rig is
  Unreal-style; a public project built on the pack lists its bones as `root`, `pelvis`, `spine_01`-`03`,
  `neck_01`, `Head`, `clavicle`/`upperarm`/`lowerarm`/`hand_l`, `thigh`/`calf`/`foot`/`ball_l`,
  `thumb`/`index`/`middle`/`ring`/`pinky_01`-`03_l` with `*_04_leaf_l` tips and `ball_leaf_l`
  (https://github.com/OuroborosCollective/Echoes_of_Aurion/blob/HEAD/shared/sharedHumanoidRigContract.ts).
  Those names map fully with the `unreal` scheme (52 bones; `root` and leaf bones unmapped), and a synthetic
  rig with them retargets in `tests/blender/retarget_sources_check.py`. *Unverified against the pack's own
  FBX until one is opened.*

Other Quaternius packs with animated humans, all marked CC0 on their pages (Ultimate Modular Men/Women,
24 clips each; Toon Shooter Game Kit, 17 clips; Ultimate Animated Character Pack; Animated Men/Women), have
gun clips. Each uses its own rig and proportions (toon or chibi), and the clip lists aren't on the
pages. *Unverified:* which gun clips they have and how well they retarget.

## Clip → Factorio animation

Vanilla loop length = frames / animation_speed ticks at 60 UPS (running is scaled by walking speed).

| Factorio animation | Vanilla | Best CC0 clip | Tier | Clip length, loop | Gap / note |
|---|---|---|---|---|---|
| idle | 22 fr, ~2.4 s | UAL1 `Idle_Loop` | free | 2.50 s, loops | Close to the vanilla length |
| idle_with_gun | 22 fr, ~2.4 s | UAL1 `Pistol_Idle_Loop` | free | 1.67 s, loops | Pistol pose, one hand. No rifle idle in UAL1/2 |
| running | 22 fr, speed-scaled | UAL1 `Jog_Fwd_Loop` (or `Sprint_Loop`) | free | 0.93 s (0.67 s), loops | Two steps per loop. In place |
| running_with_gun | 22 fr, speed-scaled | none | | | **Gap.** Blend: legs from `Jog_Fwd_Loop`, upper body from `Pistol_Aim_Neutral` (single pose, 0.17 s) or `Pistol_Idle_Loop` |
| mining_with_tool | 26 fr, ~0.48 s | UAL2 `Mining_Loop` (pickaxe) | **paid** (Source) | 0.90 s, loops | Free fallback: UAL2 `TreeChopping_Loop` (axe, sideways swing at a tree, 0.97 s, loops). No free downward pickaxe swing |
| mech mining_with_tool | 27 fr, 1.0 s | same as mining | | | Mech hits at frames 10 and 25: two hits per loop |
| mech idle_with_gun | 22 fr, ~2.3 s | UAL1 `Pistol_Idle_Loop` | free | 1.67 s, loops | |
| mech running_with_gun | 22 fr, speed-scaled | none | | | Same gap and blend as running_with_gun |
| mech take_off | 16 fr, ~0.44 s, once | UAL1 `Jump_Start` or UAL2 `NinjaJump_Start` | free | 1.33 s / 0.97 s, once | No gun. Blend pistol arms on top. Squeezing 1 s into 16 frames is fine for a one-shot |
| mech landing | 16 fr, ~0.44 s, once | UAL1 `Jump_Land` or UAL2 `NinjaJump_Land` | free | 1.27 s / 1.27 s, once | Same as take-off |
| mech idle_with_gun_in_air | 5 fr, ~0.42 s | UAL2 `NinjaJump_Idle_Loop` or UAL1 `Jump_Loop` | free | 2.00 s / 2.50 s, loops | Only 5 frames: use a short slice or a hover sway. Blend pistol arms. UAL2 `LiftAir_Idle_Loop` (paid) is a "grabbed" pose, not a hover |

Shooting itself isn't a Factorio character animation (the gun is drawn by the engine), so
`Pistol_Shoot` isn't needed.

## Decided

What gets bundled (owner decision, #30). Only these clips ship, as actions in one small .blend:
UAL1 `Idle_Loop`, `Pistol_Idle_Loop`, `Pistol_Aim_Neutral`, `Jog_Fwd_Loop`, `Jump_Start`, `Jump_Land`, `Jump_Loop`.

- **Base run:** UAL1 `Jog_Fwd_Loop`.
- **Gun hold:** one-handed pistol (`Pistol_Idle_Loop`, `Pistol_Aim_Neutral`). A two-handed rifle hold is a
  built-in pose choice (`gun_hold`, [motion.md](motion.md#gun-hold)), not a bundled clip (UAL1/2 have no rifle
  idle); Mixamo rifle clips go through Import Clips.
- **Running with a gun** (both tiers): layered blend. Lower body and hips from `Jog_Fwd_Loop`, spine-up and arms
  from the pistol pose, via a bone-mask blend in the retarget step. The same pistol arms are layered onto
  mech take-off, landing and hover.
- **Mech take-off / landing:** UAL1 `Jump_Start` / `Jump_Land`, squeezed to 16 frames, pistol arms on top.
- **Hover** (`idle_with_gun_in_air`, 5 frames): a short slice of the jump idle loop (`Jump_Loop`), pistol arms on top.
- **Mining** (both tiers): no bundled clip and nothing bought. A procedural clip generated in code: wind-up
  overhead, strike down, hit at a fixed phase (frame 19 of 26), so it works on any avatar and the hit phase is
  exact by construction. Users can still import their own mining clip.
- **Credit:** a CC0 notice crediting Quaternius with a link to the pack page
  (https://quaternius.com/packs/universalanimationlibrary.html) sits next to the bundled .blend
  (`motion/bundled/CREDITS.txt`); the panel shows a credit line and a link.

Status: the code is in (`motion/bundle.py`, `bundled.py`, Use Bundled Clips,
[motion.md](motion.md#bundled-clips-bundlepy-bundledpy)); the .blend itself is built from the
free Standard download with `scripts/build_bundled_clips.py` ([dev.md](dev.md#bundled-clips)),
from `Unity/UAL1_Standard.fbx` (not the `_RM` root-motion file). Rifle: the built-in rifle hold applies to built-in gun animations
only; a bundled gun clip keeps its pistol arms.

No other CC0 source found with a pickaxe or gun-run clip on a humanoid rig: CMU mocap (free incl.
redistribution) is raw BVH and noisy; commercial mining sets on Fab aren't CC0.

## Size

- Whole-kit zips: UAL1 Standard 13 MB, UAL2 Standard 9.7 MB (itch.io); most of that is clips we don't need.
- The viewer stores all 126 UAL1 clips in 3.9 MB of Godot binary data (~30 KB per clip).
- Measured: `motion/bundled/ual_clips.blend` (rig + the 7 chosen clips, compressed) is about 2.3 MB.
  The clips are baked with a key on every frame for every bone (~210k keys). Accepted: the extension
  zip is about 2.5 MB. Thinning the keys in the build script could shrink it if size ever matters.
