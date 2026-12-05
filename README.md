# OpenJam TE Editor

The editor and modding tools for **[OpenJam Tournament Edition](https://github.com/openjamte/OpenJam-TE)** (OpenJam TE), a fork
of **[OpenJam](https://github.com/GTTeancum/OpenJam)**, the native PC port of **NBA JAM: On Fire Edition**
(Xbox 360 / XBLA, 2011). It also works with plain OpenJam; the TE-only parts (the live player swap
index, the classic arcade heads and announcer) need OpenJam TE.

It reads and writes the game's own files in place, so everything here also applies to johnz1's
PS3 mods once OpenJam has installed them.

> **No game content is included.** You need your own copy of the game, unpacked by OpenJam.
> Everything that describes the game (asset lists, value indexes) is generated from your copy the
> first time the editor runs.

See **[LEARNINGS.md](LEARNINGS.md)** for everything that was worked out along the way: file formats,
checksums, what worked in game, what crashed, and what is still unknown.

## What the editor does

Pick the base game or any installed mod at the top. Every save keeps a `.original` backup next to the
file it changes, and **Restore originals** puts back every file that has one.

| Tab | File it edits | What you can change |
|---|---|---|
| **Players** | `ATTRIBDB`, `bounce.db` | Body / jersey / head / shoes meshes and head scale; uniform, face, body and shoe **textures** per player (home and away); all ratings; dunk, shot and running packages; name, team, height (keeps in-game size in step), weight, number, hot spot and every other roster field; duplicate a player into one of 31 empty roster slots |
| **Teams** | `bounce.db` | City, name, abbreviation, colours, division and the rest |
| **Save game** | your `PROGRESS` save | Jam Store credits, XP, stats; unlock all players, all bonus teams, all store items; complete all challenges (unlocks the 20 "privileges" such as Big Head and Unlimited Turbo, and the boss battles) |
| **Rules** | `data/common/gamemode/*.xml` | Defaults and menu options for 35 match settings across 172 modes; show hidden settings in the in-game menu; skip the EA intro video; skip the legal / logo / ESRB screens |
| **Graphics & Models** | `ATTRIBDB` | ★ picks (lighting, screen effects, fire meter, team colours), 13 categories, every number in the file |
| **Gameplay & Animation** | `anim/bounce.cba` (ANT) | ★ picks (size, speed, turbo, reach, dunk range, shot chance, bounciness, power-ups, bosses); which dunk / layup / shot each package plays; dunk playback speed and height; 20 categories over 382,000 values |
| **Textures…** (button) | `*.ast` archives | View, export to PNG, replace from PNG/JPG, or copy one texture over another |
| **Patches…** (button) | anything above | Export your changes as a small `.jampatch` file; make a patch from an installed mod (only what it changes from the stock game); apply a patch to the base game or a mod |

## Sharing changes: patches

A `.jampatch` holds only what changed, never the game's own files, so a mod can be shared without
redistributing EA's data:

- **Export changes** writes everything you've saved in the selected game or mod. The edits made
  while building this editor came to 98 KB.
- **Make patch from an installed mod** compares a mod with the stock base game. johnz1's Legends v2.0
  comes out at **124 MB** instead of its 892 MB PS3 package, and rebuilding it from the stock game
  plus that patch reproduces all 534 of its files.
- **Apply** first shows what the patch would change and anything it can't apply here, for example a
  player the target doesn't have. Player, team, ATTRIBDB and rules changes are matched by name, so a
  patch made on the base game can also be applied to a mod.

The format is described in [docs/PATCH_FORMAT.md](docs/PATCH_FORMAT.md).

## Setup

**The easy way: `OpenJamTE-Editor.exe`** (no Python needed)

1. Install OpenJam and let its Mod Manager unpack your game.
2. Run `OpenJamTE-Editor.exe`. It looks for the OpenJam game folder in the usual places and asks with
   a folder picker if it can't find it.
3. The first run reads the game's animation file to build the Gameplay & Animation indexes
   (under a minute). Settings, indexes and `editor.log` go in `%APPDATA%\NBAJamOFETools`.

Windows SmartScreen may warn about an unknown publisher, because the exe isn't code-signed:
choose **More info → Run anyway**.

**From source**

1. Install **Python 3.11+** for Windows (the standard installer includes Tk).
2. Run **`setup.bat`** (creates `.venv` and installs Pillow), then **`Editor.bat`**.
   To point it at a specific game folder, copy `config.example.json` to `config.json` and edit it,
   or set the `NBAJAM_GAME` environment variable.
3. **`build_exe.bat`** builds `dist\OpenJamTE-Editor.exe` with PyInstaller.
   `OpenJamTE-Editor.exe --selftest out.txt` opens everything read-only and reports what worked.

Close the game before saving. OpenJam reads these files at start-up, so restart it to see changes.

## Command-line tools

| Script | Purpose |
|---|---|
| `editor/dump.py` | Dump ATTRIBDB to readable text |
| `editor/attribdb_io.py` | Unpack / repack `attribdb_big.ast` (RefPack) |
| `editor/edit.py` | Change player-model fields from the command line |
| `editor/textures.py` | List / export / replace textures in an `.ast` |
| `editor/jampatch.py` | `export` / `frommod` / `apply [--dry-run]` / `info` for `.jampatch` files |
| `editor/bgfa.py`, `editor/xpr2.py`, `editor/aptfile.py` | Archive, texture and menu-script formats (libraries) |
| `editor/tdb.py`, `editor/savefile.py` | Read and write `bounce.db` and save files (EA TDB) |
| `editor/apt_dump.py` | Disassemble menu scripts with constant pools resolved |
| `ant/scripts/report.py`, `validate.py` | Parse and validate the ANT gameplay/animation file |
| `ant/scripts/all_720.py` | The "every dunk is a 720" demo (`apply` / `restore`) |
| `tools/xiso.py` | List and extract files from an Xbox 360 disc image (the 2010 NBA JAM) |
| `tools/unpack_ast.py` | Unpack any `.ast` archive (zlib or RefPack) |

## Credits

- **johnz1**: the NBA JAM: On Fire Edition modding guide, the mods, and years of mapping this game.
- **OpenJam** (GTTeancum): the PC port this works with. Its `tools/` were the reference for the
  archive, texture and menu-script formats; this repo has its own implementations, checked to
  give byte-identical results.
- **NFSTools / LeoCodes21** (VaultLib, Attribulator) and the **Burnout wiki**: AttribSys documentation.
- **Falkrian**: the first ATTRIBDB editor.
- **aluigi** (`nbajamfire.bms`) and **libapt** (feliwir): the archive and Apt layouts.
- Built with Claude Code.

Not affiliated with or endorsed by OpenJam's authors, EA, Midway, the NBA, or Microsoft.
