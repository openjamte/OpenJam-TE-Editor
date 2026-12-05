# `.jampatch` format (version 1)

A patch holds only what changed, so it can be shared without redistributing the game. It is a
zip file containing `manifest.json` and a `blobs/` folder. `editor/jampatch.py` reads and writes
patches, and the editor's **Patches…** window uses it.

## manifest.json

```json
{
  "format": "nbajam-ofe-patch", "version": 1,
  "name": "My mod", "author": "", "mod_version": "", "description": "",
  "created": "2026-11-25 22:46",
  "base": { "data/xenon/bigs/attribdb_big.ast": "<sha1 of the stock file it was made from>" },
  "ops": [ ... ]
}
```

Paths use `/` and are relative to the game folder: the one with `nbajam_ofe.exe`, or a mod
folder under `mods\`. `base` is informational. A different base file only produces a note,
because operations locate their targets by name and check old bytes where that matters.

## Operations

Each file has exactly one kind of operation, apart from `entry`, which can repeat per archive.

| op | fields | meaning |
|---|---|---|
| `attrib` | `set: [[collection, class, slot, hex, label], ...]` | ATTRIBDB values. `collection` and `class` are hashes (hex); `slot` is `L<field hash>` for a layout field or `E<attribute hash>` for a collection attribute; `hex` is the new value bytes (big-endian, as stored). For example, `lebron_james.HeadScale` = `40400000` (3.0). Text fields are never recorded. |
| `tdb` | `rows: [{table, row, key, ident, set, label, names}]` | bounce.db fields. `table` and the field names are the 4-character short names; `set` holds stored values. The row is found by `key` (the meta's `key="True"` fields) and must also match `ident` (name / AttribKey / city / abbreviation strings). If the ID matches but the names don't, the names win, so a patch never edits the wrong player in a mod. Row index is only used for tables without keys. |
| `rules` | `set: [[setting, attribute, value], ...]` | `data/common/gamemode/*.xml`: an attribute of a `<Float>`/`<Integer>` setting. |
| `entry` | `entry, index, blob` or `entry, index, ranges` | One archive entry, matched by name (by position when names repeat). Either a whole new uncompressed payload, or byte ranges. |
| `archive` | `header, entries: [{name, n, stock} or {name, n, blob}]` | An archive whose entry list changed. `header` is the new header and entry table. Each entry is either `stock` (taken from the target's own unmodified copy, matched by name and occurrence) or a new payload. |
| `bytes` | `ranges: [[offset, old hex, new hex], ...]` | A same-size file. Nothing is written unless every range's old bytes match. A range that already holds its new bytes is reported as already applied. |
| `append` | `size, sha1, blob` | Bytes added at the end of a file (the classic announcer's calls after the stock sound bank). Applied only if the file is still `size` bytes with that SHA-1; already applied if it ends with the blob. |
| `file` | `blob` | A whole file, new or replaced. |
| `disable` | | Rename the file to `<name>.disabled` (the intro video). |

## How a patch is made

- **Your edits** (`export_edits`): every file under `data\` that has an editor backup
  (`X.original`, or a backed-up folder such as `gamemode.original\`) and now differs from it, plus
  the intro files the editor disabled.
- **An installed mod** (`from_mod`): every file in the mod folder that differs from the base
  game's stock copy. Textures that differ only in encoding count as unchanged, for example a
  converted PS3 texture with the same pixels. The `data\ps3` junction OpenJam creates is skipped.

A diff by meaning (`attrib`, `tdb`, `rules`) is only used if re-applying it to the old file
reproduces the new file exactly. Otherwise the file falls back to `entry`/`archive`, then
`bytes`, then `file`. For example, johnz1's mode files also change the teams in each mode, which
settings changes can't express, so they are stored as whole files.

## How a patch is applied

- Each file changed gets a `.original` backup first, unless one already exists, as the editor
  does. The editor's **Restore originals** button puts back everything with a backup.
- Every write goes to `<file>.new`, which then replaces the file. Mod folders hard-link
  unchanged files to the base game, so writing in place would change the base game too. This
  avoids that.
- Archives are read back and checked before they replace the old file; bounce.db's CRCs are
  checked; ATTRIBDB is repacked with RefPack and verified.
- A dry run (`apply_patch(..., dry=True)`, or choosing a patch in the window) lists what would
  happen and what can't be applied, without writing anything.

## Measured

- The edits made during this project: 180 changes to 180 files, **98 KB**. Applied to a clean copy
  of the stock files, all 180 come out identical to the edited game.
- johnz1's **Legends v2.0**, made into a patch from the installed mod: **124 MB**, against an
  **892 MB** PS3 package. Applied to a clean copy of the stock game, all 534 of the mod's files come
  out identical to the installed mod (archive entries compared by content, textures by pixels).
  Three archives are rebuilt, reusing 4,812 entries from the player's own game; 1,880 changed
  entries, 132 files and one byte-patched database are stored.
