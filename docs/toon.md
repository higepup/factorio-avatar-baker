# Material look: Original materials or Clean toon

`render/toon.py`; intent in `design/features/render.md` (Look). How and why:
[decision 0026](decisions/0026-clean-toon-slot-swap.md). Pure helpers have no bpy; the rest
imports `bpy` inside functions.

## Setting

Scene custom properties (saved in the .blend, so the render workers see them):

| Property | Value |
|---|---|
| `fab_material_look` (`LOOK_KEY`) | `"original"` (default) or `"clean_toon"` (`LOOKS` holds the labels) |
| `fab_outline` (`OUTLINE_KEY`) | bool; only with clean toon |
| `fab_material_applied` (`APPLIED_KEY`) | JSON `{"look", "outline"}` of what is on the materials now |

`render/passes.setup` calls `sync(scene)` before every frame ([passes.md](passes.md)); it does
nothing while the applied look matches the setting. The panel's Look and Outline rows
(Render panel, [ui.md](ui.md#settings-uipropspy)) are views of these properties: setting one
calls `set_look`, so the materials change at once and the viewport shows the look.

## API

| Function | Does |
|---|---|
| `set_look(scene, look, outline=None)` | Store the setting and `sync`; returns True if materials changed |
| `sync(scene)` | Restore the originals, then (clean toon) build the toon look afresh; no-op when already applied |
| `setting(scene)`, `applied(scene)` | `{"look", "outline"}` wanted / on the materials now |
| `base_colour(material)` | What a toon copy draws, read from the original (below) |
| `is_source_outline(material)` | The VRM add-on's own outline material (its stored data) |
| `wanted`, `encode_state`, `decode_state`, `band`, `outline_thickness`, `texture_score`, `words` | Pure helpers, tested without Blender |

## Clean toon

- **Which objects:** outfit objects (`render/look.outfit_objects`: renderable, no `fab_own`),
  hidden ones included; linked library data is skipped. Own objects (props, catcher) keep
  their materials.
- **Per slot:** the material is replaced by an own copy `FAB Toon <name>` (`fab_own = "toon"`,
  `fab_toon_of` = original). Empty slots stay empty. A mesh with no material gets one toon
  slot (`FAB Toon Default`, Blender's default grey), counted in `fab_toon_added`.
  A VRM add-on outline material (`vrm_addon_extension.mtoon1.is_outline_material`) gets an
  outline copy instead, so its hull draws like ours.
- **Base colour of a copy** (`base_colour`): the Principled BSDF feeding the active output
  (else any Principled): the first image upstream of Base Color (tint white), else its colour;
  Alpha its value when unlinked. Without a Principled: the non-data image node whose node
  name, label or image name scores highest (`texture_score`: base/main/diffuse/albedo/lit/
  color…, minus normal/emission/matcap/sphere/toon/shade/mask…). The image's alpha is used
  only where the original links that image's Alpha output. A UV Map node upstream of the
  image keeps its UV map.
- **Shared node group** `FAB Clean Toon`: Color × Tint × band, emission for camera rays only
  (lights nothing, still casts shadows), Transparent where Alpha < 0.5. Band = constant ramp
  `BANDS` on half-Lambert `dot(normal, SUN_DIRECTION) / 2 + 1/2`: 0.62 / 0.82 / 1.0, so a
  face side-on to the sun is in the middle band. No self-shadowing.
- Copies: backface culling off (also for shadows), EEVEE render method Dithered, Cycles
  emission sampling off.

## Outline (clean toon + `fab_outline`)

- Each outfit mesh gets slots `base … 2·base−1` (outline copies `FAB Outline <name>` of the
  first `base` slots, same link type) and a Solidify modifier `FAB Outline`: thickness
  `OUTLINE_PX / 64 px per metre / object scale` (~1 px), offset 1, even thickness, flipped
  normals, no rim, material offset `base`.
- Group `FAB Toon Outline`: base colour × `OUTLINE_SHADE` (0.1) where the hull's back side
  faces a camera ray and alpha ≥ 0.5; transparent elsewhere (over the body, and for shadow
  and bounce rays, so it adds no shadow).

## Restoring (`original`)

Outline modifiers removed; object-linked outline slots cleared; every recorded slot gets its
original back (`fab_toon_slots` on the owner: object for object-linked slots, else data,
`{index: material}` ID properties, which keep the original alive in a saved file); appended
slots popped (`clear()` when all are appended: `pop()` leaves objects one empty slot);
records removed; own toon/outline materials and groups deleted once unused. Materials,
slots, modifiers and custom properties are then as before (`toon_check.py` compares them,
also across a save and reload while toon).

Notes:
- A texture linked into an original while toon is on shows at the next switch. Run the
  texture finder ([textures.md](textures.md)) with the original materials: it reads the
  slots, so with toon on it sees the copies (a missing file in a shared image is still
  fixed for both; a new image node would land in the copy and be lost on restore).
- Shared meshes: a data-linked slot is swapped once, for every object using the mesh.

*Unverified:* how the bands, outline width and shade read on real avatars at sprite size and
in Factorio; EEVEE output; MMD Tools materials (`needs-local`). VRM add-on 4.10 MToon
materials resolve to their lit colour texture and round-trip (checked by hand, not in CI).

Check: `tests/blender/toon_check.py` (headless, renders frames), `tests/test_toon.py` (no Blender).
