# Outfits per tier

`render/look.py`; intent in `design/features/outfits.md`; storage choice in
[decision 0009](decisions/0009-outfits-json-on-scene.md). No bpy import: functions take a scene.

## What a look is

- **Outfit objects:** the scene's objects of a renderable type (mesh, curve(s), surface,
  meta, text, point cloud, volume, grease pencil) without the custom property `fab_own`.
  Cameras, lights, armatures, empties and lattices are never touched. Objects the extension
  adds itself (render scene, shadow plane, props on the hand) must set `obj["fab_own"]`
  (`render/scene.py` sets it to the object's role, [render-scene.md](render-scene.md)).
- **Visible** = `obj.visible_get()`: what the user sees (eye icon, monitor icon, hidden or
  excluded collections).
- **Shape keys:** every key block value of every outfit object, the reference key included.

## Stored data

Scene custom property `fab_outfits` (`STORE_KEY`), a JSON string, saved in the .blend:

```
{"version":1,"tiers":{"none":{"shape_keys":{"Body":{"Basis":0.0,"TopOff":0.0}},"visible":["Body"]}}}
```

Object keys are `name_full`. `decode` refuses other versions.

## API

| Function | Does |
|---|---|
| `save(scene, tier)` | Store the current look for a tier (replaces) |
| `apply(scene, tier)` | Apply the tier's look, else the No armor look; returns the tier used, or None when nothing is saved (scene unchanged) |
| `forget(scene, tier)` | Drop a tier's look (falls back to No armor again) |
| `saved_tiers(scene)` | Tier ids with a saved look, in tier order |
| `capture(scene)`, `apply_look(scene, look)` | The same without the store |
| `resolve(store, tier)`, `decode`, `encode` | Pure helpers, tested without Blender |

Tier ids are the contract's (`none`, `heavy`, `power`, `mech`); others raise `KeyError`.

## Applying

- Listed objects: `hide_viewport`, `hide_render` and `hide_set` all off; every other
  outfit object: all on. So objects added (or renamed) after saving stay hidden in older looks.
  `hide_set` is skipped for objects not in the view layer.
- Shape keys: saved value; a key added to an object after saving gets 0. Saved names that
  no longer exist are ignored.
- A look never changes collections: an object in a hidden, excluded or render-disabled
  collection can stay out of the viewport or the render even when its look shows it.
- Shape key values driven by drivers or animated by the action are overridden at frame
  change; outfits should use plain values.
- The panel's Save/Load buttons per tier are `factorio_avatar_baker.save_outfit` /
  `load_outfit` ([ui.md](ui.md)).
- `render/passes.posed` calls `apply(scene, tier)` before each frame ([passes.md](passes.md)).

Check: `tests/blender/look_check.py` (headless), `tests/test_look.py` (no Blender).
