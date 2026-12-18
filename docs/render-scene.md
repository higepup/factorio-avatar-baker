# Render scene

`render/scene.py`: the camera, sun, shadow catcher and the gun and pickaxe on the right
hand. Values come from `contract/camera.py` and the crop boxes in `contract/animations.py`
([contract.md](contract.md)); how and why: [decision 0012](decisions/0012-render-scene-objects.md).
Pure maths at module level (no bpy); the scene functions import `bpy`/`mathutils` inside.

## API

| Function | Does |
|---|---|
| `build(scene, armature=None)` | Make or reset the scene's own objects; returns `{role: object}`. Idempotent |
| `show_prop(scene, prop)` | Show `"gun"` or `"pickaxe"` (an animation's `prop`), hide the other; `None` hides both |
| `frame_camera(scene, box)` | Camera shift/ortho scale and render size so the image is exactly `box`; border off |
| `set_border(scene, box, frame=None)` | Keep the image framed on `frame` (default `full_box()`) and render only `box` |
| `own_objects(scene)` | `{role: object}` of the scene's own objects |
| `grip_matrix(armature)` | `(hand bone, grip frame)` in armature space at rest, or None |
| `camera_frame(box)`, `crop_border(frame, box)`, `full_box()`, `camera_location()`, `camera_rotation()`, `sun_rotation()` | Pure helpers, tested without Blender |

## What `build` does

- **Own objects:** in the collection "Factorio Render", each with the custom property
  `fab_own` = its role (`camera`, `sun`, `shadow_catcher`, `gun`, `pickaxe`). Found again by
  role, not name; a second object with the same role is deleted; an object moved to another
  collection is moved back; transforms and settings are written again every time. Their data
  blocks and materials carry `fab_own` too and are reused (no `.001` pile-up).
  Outfit looks skip anything with `fab_own` ([outfits.md](outfits.md)).
- **Camera:** orthographic, 20 m south and up on the 45° view axis through the anchor
  (world origin); `scene.camera` is set. Framed on `full_box()` (union of all crop boxes,
  currently 400 × 304 px). The vertical stretch `1/sin(elevation)` is a render pixel aspect
  (`pixel_aspect_x = stretch`, y = 1) with horizontal sensor fit; `ortho_scale = width / 64`.
  Shifts put the anchor at the box's anchor pixel. Checked against `contract.camera.project`
  with Blender's `world_to_camera_view`.
- **Sun:** sun lamp, +Z rotated onto `SUN_DIRECTION` (from the west, 35° up), strength 4,
  angle 2° (look values in `scene.py`, not contract).
- **Shadow catcher:** 20 m white plane at z = 0, `is_shadow_catcher` (Cycles) and no shadow
  casting. For EEVEE's shadow pass ([blender-platform.md](blender-platform.md#eevee-vs-cycles))
  it is the white ground.
- **Props:** simple box meshes (own geometry), bone-parented to the mapped `rightHand`.
  Grip frame at rest: on the hand bone at 0.6 of its length, +X along the bone, +Z towards
  the mapped thumb (`rightThumbProximal`, else `rightThumbMetacarpal`, else armature up).
  The offset is solved against the rest bone, so it holds in any pose and building while
  posed changes nothing. Sizes are world metres for a 1.6 m avatar: the armature's scale is
  divided out, so run `build` after the avatar is scaled to `AVATAR_HEIGHT` (and again if the
  scale or bone map changes). No mapped right hand: no props (old ones are removed).
  New props start hidden; `build` keeps the visibility of existing ones.
- A prop hidden with `show_prop` is also out of the viewport depsgraph (`hide_viewport`),
  so its `matrix_world` isn't evaluated until it is shown.
- Not done here: scaling or placing the avatar. World/film settings, render engine and
  passes: `render/passes.py` ([passes.md](passes.md)).

*Unverified:* the prop orientation and grip point on real avatars and clips (`needs-local`).

Check: `tests/blender/scene_check.py` (headless), `tests/test_scene.py` (no Blender).
