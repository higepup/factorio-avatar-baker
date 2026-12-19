# 0028 Mod zip: deterministic entries, PNGs stored, saved through a file dialog
Status: accepted
Context: Export Zip (#35) shares the written mod folder. Factorio wants one `<name>_<version>`
folder inside and `/` paths (prototype zips from PowerShell 5.1 had `\` and were rejected).
The same mod should give the same zip, so a re-export doesn't look like a new file. The
output folder may be Factorio's own mods folder, where a zip and a folder of the same mod
clash.
Decision: `output/export.export_zip` writes entries itself with `zipfile.ZipInfo`: names
built from `PurePosixPath`, sorted by path parts with an entry per folder, timestamp
1980-01-01 00:00, Unix permissions (`create_system` 3, 0644 / 0755), PNGs stored (already
compressed), the rest deflated at level 6; hidden names, `*.tmp` and `*.zip` left out;
written to a temporary file and moved into place. The version comes from the folder's
`info.json`, not the panel, so the zip names what is really in it. The panel's Export Zip
opens a file dialog that defaults to `<name>_<version>.zip` next to the working copy, never
inside the output folder.
Consequences: byte-identical zips for the same files with the same zlib (another zlib may
deflate the text differently; the content is the same). No new dependency. Export Zip zips
the folder as last written: a title change needs Write Mod first.
