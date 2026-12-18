# 0019 Texture finder: exact names in four steps, a tie is reported, copy only
Status: accepted
Context: Imported avatars (VRChat FBX above all) point at missing texture files; the design
says link by name from a chosen folder and never guess.
Decision: `rig/textures.py` matches each missing base-colour image by, in order: its file name
(case ignored, `/` and `\` both split), the same stem with another image extension, the
material name, the material name plus a fixed base-colour suffix list (none of three letters
or fewer, such as `d`, `col`, `tex`, which make unrelated names match). Names are compared
exactly (after case-folding; the material steps also drop separators and `.001`), never by
similarity. A step with more than one file is a tie and is reported; later steps don't run.
The base colour is the Principled BSDF's `Base Color`; other shaders are reported. Only an
image node whose file is missing (or has no path) counts as missing: a base colour with no
image node is a plain colour on purpose and is left alone, never given a node. A file-name
match relinks the image datablock (fixes shared users); a material-name match loads its own
image. Paths are stored relative. The operator only runs in a working copy (decision 0007).
Consequences: no wrong texture is ever linked silently, at the cost of reporting files with
odd names (`Body_v2.png`, `Body_D.png`), plain-colour materials whose texture really was
dropped (fixed by hand), and group shaders (MToon, MMD) for the user to fix; the mapping UI
(M2-14) shows the list. Only base colour: normal/alpha maps are left alone.
