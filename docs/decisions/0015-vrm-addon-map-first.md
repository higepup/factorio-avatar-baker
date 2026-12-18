# 0015 VRM add-on map first, read from stored data
Status: accepted
Context: Avatars imported with the VRM Add-on for Blender carry the author's own humanoid map,
which is better than any guess from names (and survives renamed bones). The add-on may be
missing, disabled, or a different version, and Blender 5.0 moved registered properties out of
`id[...]`.
Decision: `rig/vrm_addon.py` reads the add-on's **stored** ID properties (`id[...]` on 4.5,
`bl_system_properties_get()` on 5.x), never its RNA: the group `spec_version` names, bones
through `bone_uuid`, 0.x thumbs shifted to 1.0 names. `detect.armature_map` uses that map when it
maps every required bone, or scores at least as well as the name tables (required, then all);
otherwise the name tables. Never mixed with names.
Consequences: works with or without the add-on; no import dependency on it. Files from add-on
versions before 2.3.27 (`link_to_bone`, no UUID) fall back to names until the add-on opens and
migrates them. A layout change in a future add-on version breaks the reader silently (falls back
to names); `tests/blender/vrm_map_check.py` catches it when run against that version.
