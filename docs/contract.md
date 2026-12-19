# Animation contract

`contract/animations.py`, `contract/camera.py` and `contract/layout.py`: what gets rendered and what the Lua says.
Pure data, no bpy. Only `animations.py` reaches the Lua (frames, directions, speed, crop
box sizes and shifts); changing it changes the mod version ([decision 0003](decisions/0003-fixed-lua-contract.md)).
`camera.py` doesn't reach the Lua, but must stay fixed between renders. Why these values:
[decision 0008](decisions/0008-sprite-camera-and-crop-boxes.md).

## Tiers and animations

| Tier id | Armors | Animations (frames × directions, speed) |
|---|---|---|
| `none` | – | idle 22×8 0.15, idle_with_gun 22×8 0.15, running 22×8 0.6, running_with_gun 22×18 0.6, flipped_shadow_running_with_gun 22×18 0.6 (shadow only), mining_with_tool 26×8 0.9 |
| `heavy` | heavy-armor, modular-armor | same as `none` |
| `power` | power-armor, power-armor-mk2 | same as `none` |
| `mech` (needs `space-age`) | mech-armor | idle_with_gun 22×8 0.16, running_with_gun 22×40 0.37, mining_with_tool 27×8 0.45, take_off 16×8 0.6, landing 16×8 0.6, idle_with_gun_in_air 5×8 0.2 |

- Loop vs once: take_off and landing play once; everything else loops.
- Sampling (`motion/sample.py`, `animation_sample_times(action.frame_range, anim)`): N =
  `frames` evenly spaced times, plain floats. A loop's action ends on its start pose, so the
  end frame is left out (step = length / N); once-only includes both ends (step = length / (N−1)).
- Prop: `pickaxe` for mining, `gun` for every `*_with_gun*` animation and mech take-off/landing, none otherwise.
- Particle frames (Lua, 1-based): ground mining `{19}`, mech mining `{10, 25}`.
- Not produced: vanilla `_mask` (runtime tint) and mech `-light` layers, mech idle `frame_sequence`.
- Directions start at north and go clockwise, evenly spaced: `direction_angle(i, n) = 360·i/n`.
  *Unverified:* that vanilla's 18 gun-run rows cover the full circle in 20° steps, and which
  directions use the flipped shadow (rendered as the shadow of the left-right mirrored pose).
  `render/passes.py` renders the flipped shadow mirrored in world X; checking it in Factorio is `needs-local`.

## Crop boxes

`Box(left, top, right, bottom)` in image pixels relative to the anchor (entity position),
y down; edges even, so `shift = centre / 64` tiles is exact. Each animation has a `main`
and a `shadow` box (flipped shadow: shadow only). Boxes are larger than vanilla's (hair,
ears, tails) and every row of frames (`frames × width`) fits in 8192 px. Tests check that a
standing avatar of `AVATAR_HEIGHT` and its shadow fit every box.

## Camera, sun, scale

- `SPRITE_SCALE = 0.5`, so 64 px per tile; 1 tile = 1 m; avatars scaled to `AVATAR_HEIGHT = 1.6` m.
- Resolution (`RESOLUTIONS = (1, 2)`, default 1): a factor on every pixel size. Crop boxes,
  shifts and `project()` stay in 1× pixels; `Box.scaled(r)` / `Animation.box(layer, r)` give
  a box in pixels of a render at `r`, `layer_layout(..., r)` its sheet layout,
  `sprite_scale(r)` = 0.5 / r the Lua `scale` and `pixels_per_metre(r)` the camera's. So a
  2× sprite covers the same tiles with twice the pixels; it changes the Lua, so the mod
  version ([decision 0037](decisions/0037-quality-presets-and-resolution.md)).
- Orthographic camera from the south at 45° elevation; image stretched vertically by
  `1/sin(elevation)` so ground tiles are square and heights are 64 px/m. `camera.project()`
  is the reference projection. *Unverified* against vanilla; doesn't affect the Lua.
- Sun from the west at 35° elevation: shadows fall east, as in vanilla (shadow layers shifted ~1 tile right).
- `render/scene.py` builds this camera and sun and frames crop boxes ([render-scene.md](render-scene.md)).

## Frame files

`frame_path(tier, animation, direction, frame, layer="main")` →
`<tier>/<animation>/<layer>/dDD_fFF.png` (0-based, two digits), relative to the render's
frame folder. Render writes it, output reads it; nothing else builds frame names.
`iter_frames(tier=None)` lists every frame to render in a stable order (11 116 for all four tiers).

## Sheet layout

`contract/layout.py` places frames in sheets; output packs by it ([sheets.md](sheets.md)) and writes the Lua fields
from it. `layer_layout(tier, animation, layer)` sizes frames by the layer's crop box;
`sheet_layout(width, height, frames, directions)` is the general form. Both return a
`SheetLayout`: `line_length` (columns), `lines_per_file` (rows per file), `file_count`,
`split` (→ `filenames` + `lines_per_file` instead of `filename`), `file_directions(i)`,
`file_size(i)` and `position(direction, frame) → (file, x, y)`.

- No sheet side over `MAX_SHEET_PX = 8192`.
- One direction per line (`line_length = frames`); if that line is too wide, it wraps with
  `line_length` the largest divisor of `frames` that fits, so each direction starts a line.
- A direction never spans two files. Several files: the fewest that fit, directions spread
  evenly, only the last file may be shorter.
- With the current crop boxes every layer fits one file at 1× (largest: mech
  running_with_gun main, 3520 × 7680). At 2× most shadow layers wrap, and the gun-run
  layers (18 and 40 directions) and the mech mining layers split into 2–3 files. Larger boxes split automatically; tests cover a 40-direction split
  and a vanilla-mech-shaped wrap (11 per line, 5 files, `lines_per_file` 16).
