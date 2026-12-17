# 0003 Generated Lua depends only on the contract
Status: accepted
Context: Factorio's multiplayer mod check compares the mod version and a checksum of its Lua; images are not part of it (tested). Unpublished mods must be copied to every player by hand.
Decision: Frame counts, directions, crop boxes, shifts, scale and sheet layout come only from contract/. Renders and clip choices never change the Lua, so a mod keeps its version across re-renders. A contract change bumps the mod version and is reported loudly.
Consequences: Players can update sprites whenever they like and still play together. Crop boxes are fixed, so very large poses can be clipped: the render reports it instead.
