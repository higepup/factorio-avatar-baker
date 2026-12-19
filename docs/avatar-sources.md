# Avatar sources, materials and clip licences

## Getting models into Blender

| Source | Importer | Materials |
|---|---|---|
| VRChat (Unity FBX) | built-in FBX | Poiyomi/lilToon are lost; often only a base-colour slot, often unlinked paths. Hair needs alpha clip; disable backface culling. |
| VRChat via Unity → VRM | UniVRM (MIT) or SoulFlame VRM Exporter (free, licence unclear) | Bakes lilToon/Poiyomi into MToon: the best route for VRChat users today. |
| Resonite | glTF/GLB (it imports glTF; whether it exports is *unverified*) | PBR or unlit at best. Most users still have their source file. |
| VRM (VRoid etc.) | [VRM Add-on](https://extensions.blender.org/add-ons/vrm/) (MIT) | MToon node groups with textures and alpha: best-behaved. |
| MMD / PMX | [MMD Tools](https://extensions.blender.org/add-ons/mmd-tools/) (GPL-3) | Toon/sphere textures and alpha survive; Japanese bone names. |
| Downloads / rips | built-in FBX, glTF, OBJ | glTF is best; OBJ often loses alpha; rips vary wildly. |

Extensions can't declare dependencies on other extensions. Soft-depend: the Avatar panel
checks whether `bpy.ops.import_scene.vrm` / `bpy.ops.mmd_tools.import_model` exist and, while
nothing is imported, says what to install ([ui.md](ui.md#bone-mapping-decision-0025)).

## A consistent look at sprite size

- "Clean toon" option: replace materials with one shared node group: base-colour texture ×
  tint + alpha (clip), flat/2–3 band shading, backface culling off.
- Optional outline: inverted hull (Solidify, flipped normals, dark material) scaled to ~1 px
  at the sprite camera's ortho scale. Line Art is cleaner but slower.
- Factorio's vanilla look is soft pre-rendered 3D, not pixel art; light from top-left.

## Related open-source tools (to learn from)

- [Sprite Sheet Generator](https://extensions.blender.org/add-ons/sprite-sheet-generator/) (GPL-3, 4.2+): multi-angle armature animation sheets + JSON.
- [SpriteAtlasAddon](https://github.com/Mattline1/SpriteAtlasAddon): mentions Factorio; licence unverified.
- [blender-sprite-render](https://github.com/coreway-labs/blender-sprite-render): headless batch rendering with auto-crop.

## Animation clip licences

- **Mixamo:** no clear redistribution terms; consensus is use in your own project/output only.
  **Never commit Mixamo files or actions.** Users import their own downloads.
  Whether rendered sprites in a shared mod are fine is probably yes, but not legal advice.
- **Quaternius Universal Animation Library 1+2:** CC0 (paid tiers included), 250+ clips on one humanoid rig.
  Best candidate for bundled clips. The free tiers cover idle, pistol idle, run and jumps; gun-run is missing
  and the only pickaxe clip is paid. Clip table and gaps: [cc0-clips.md](cc0-clips.md).
- **CMU mocap:** free incl. redistribution, raw BVH, noisy.
- **Bandai Namco motion dataset:** CC BY-NC; don't bundle.

## Users' own models

Private play is fine. Uploading a mod made from a model you don't own the rights to can break
its licence and Factorio's terms. The generated mod's README says so.
