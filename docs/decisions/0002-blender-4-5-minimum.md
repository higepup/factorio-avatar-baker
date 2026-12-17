# 0002 Minimum Blender 4.5 LTS
Status: accepted
Context: Slotted actions arrived in 4.4 and the old action API is gone in 5.0. Supporting 4.2-4.3 would need a second animation code path.
Decision: blender_version_min = 4.5.0. Test on 4.5 LTS, 5.0 and 5.1. Small shims for the EEVEE engine id and compositor tree.
Consequences: One action code path. Users on 4.2 LTS must upgrade.
