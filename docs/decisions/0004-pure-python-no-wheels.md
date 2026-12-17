# 0004 Pure Python, no bundled wheels
Status: accepted
Context: Blender 4.5-5.0 run Python 3.11 and 5.1 runs 3.13; binary wheels (e.g. Pillow) would need a build per platform and Python version.
Decision: Use only Blender's bundled numpy plus our own minimal PNG reader/writer (zlib) or bpy image saving.
Consequences: One platform-independent zip. Image code stays small and tested without Blender.
