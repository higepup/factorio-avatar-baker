# 0025 Bone fixes: one operator with a search dropdown, one armature bone per humanoid bone
Status: accepted
Context: The panel must let the user fix each humanoid bone's mapping, keep the map valid for
retargeting, and grey out Render until every required bone is mapped. `prop_search` on the
stored strings would write them directly, bypassing `bone_map.write_map`, and allow one
armature bone under two humanoid bones.
Decision: Each row's button is `set_bone(humanoid_bone)`: its `armature_bone` enum lists the
armature's bones plus "(none)", shown with `invoke_search_popup`. It changes the map with
`ui/mapping.assign` (pure) and stores it with `write_map`. A bone already used by another
humanoid bone moves to the new one; that entry is cleared and reported. Stale names (bone
renamed or deleted) stay stored and show red until re-picked. Render's `poll` is false
without an armature or with a missing required bone, so its buttons are greyed with the
reason as the tooltip. Required bones are always listed; optional ones in a closed sub-panel.
Consequences: Every map change goes through `write_map` and is undoable. No duplicate
armature bones reach the retarget. Pressing Map Bones again replaces every fix (the tooltip
says so). The dropdown can be driven headless by calling the operator with both properties.
