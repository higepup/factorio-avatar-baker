# 0009 Outfits: one JSON string on the scene, visible-list semantics
Status: accepted
Context: Each armor tier needs its own outfit (design/features/outfits.md), saved with the .blend so background workers render the same look, and objects added later must stay hidden in older looks.
Decision: All looks live in one plain scene custom property `fab_outfits` holding versioned JSON (`{"version": 1, "tiers": {tier: {"visible": [...], "shape_keys": {...}}}}`). A look lists the *visible* objects; applying hides every other outfit object, so new objects are hidden without any bookkeeping. Not registered `bpy.props` and not a PropertyGroup.
Consequences: Survives save/reopen and needs no registration, so workers and 5.0+ (`scene[...]` on plain properties) just work; the format is readable and diffable. Objects are matched by name: renaming one makes it "new" (hidden in older looks). A format change needs a version bump and a converter in `decode`.
