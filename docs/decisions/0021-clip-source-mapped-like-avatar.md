# 0021 Clip source rig mapped like an avatar: names in any scheme, then skeleton shape
Status: accepted
Context: Clip import (0017) mapped the source armature by name only (`detect.detect_map`). The bundled
clips are Quaternius UAL (Unreal-style names, a `root` above the hips, leaf bones), and users bring
clips from rigs with any names. A clip whose names no scheme knows was skipped.
Decision: The source armature goes through the same `detect.armature_map` as an avatar: the VRM
add-on's stored data (never present on an FBX import, so a no-op), then names in every scheme, then the
topology fallback (0018) when a required bone is still missing. No clip-only scheme table and no
per-clip mapping: Quaternius names are already the `unreal` scheme. Bones above the hips and leaf tips
stay unmapped; their motion reaches the hips through the parent walk and is removed as travel.
Consequences: one mapping path for avatars and clips, so a new scheme helps both. Shape-mapped clips
inherit 0018's limits, and a clip has no mapping UI to fix a wrong map; the result shows it. The
synthetic Quaternius rig in the test stands in for the pack's FBX until one is checked locally.
