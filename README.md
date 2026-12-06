# OpenJam TE Editor

The editor and modding tools for **[OpenJam TE](https://github.com/openjamte/OpenJam-TE)** (OpenJam Tournament Edition).

- OpenJam TE is a fork of **[OpenJam](https://github.com/GTTeancum/OpenJam)**, the native PC port of **NBA JAM: On Fire Edition** (Xbox 360 / XBLA, 2011).
- The editor also works with plain OpenJam.
  - These parts need OpenJam TE: the live player swap index, the classic arcade heads and announcer.
- It edits the game's own files in place.
  - So it also works on johnz1's PS3 mods, after OpenJam installs them.

> **No game content is included.**
> - You need your own copy of the game, unpacked by OpenJam.
> - The editor makes its asset lists and value indexes from your copy, the first time it runs.

- See **[LEARNINGS.md](LEARNINGS.md)** for everything found along the way:
  - file formats and checksums
  - what worked in the game, what crashed
  - what is still unknown

## Setup

### The easy way: `OpenJamTE-Editor.exe`

- No Python needed.

1. Install OpenJam TE (or OpenJam). Let its Mod Manager unpack your game.
2. Run `OpenJamTE-Editor.exe`.
   - It looks for the game folder in the usual places.
   - If it cannot find it, it asks you with a folder picker.
3. The first run reads the game's animation file to make the Gameplay & Animation indexes. This takes less than a minute.

- Settings, indexes and `editor.log` go in `%APPDATA%\NBAJamOFETools`.
- **Windows SmartScreen** can warn about an unknown publisher, because the exe is not code-signed.
  - Select **More info › Run anyway**.
- **For the Music tab's title song**, install ffmpeg once: `winget install ffmpeg` in a terminal.

### From source

1. Install **Python 3.11+** for Windows. The standard installer includes Tk.
2. Run **`setup.bat`**. It makes `.venv` and installs Pillow.
3. Run **`Editor.bat`**.

- **To use a specific game folder**, do one of these:
  - Copy `config.example.json` to `config.json` and edit it.
  - Set the `NBAJAM_GAME` environment variable.
- **`build_exe.bat`** builds `dist\OpenJamTE-Editor.exe` with PyInstaller.
- **`OpenJamTE-Editor.exe --selftest out.txt`** opens everything read-only and reports what worked.

### Before you save

- **Close the game.**
- The game reads these files when it starts. Restart it to see your changes.

## Using the editor

- **Pick the base game or an installed mod** at the top. Changes go into that one only.
- **New mod...** next to it starts your own mod: a copy of the base game as it is now (hard links, so no extra disk space), listed in the game's mod picker (LT+Y on the main menu).
- **Every save keeps a backup.** The changed file's original stays beside it as `.original`.
- **Restore originals** puts back every file that has a `.original`.
- Each tab has its own **Reset ... to stock** button.

### The tabs

- **Players** (`ATTRIBDB`, `bounce.db`)
  - Body, jersey, head and shoe models, and head scale
  - Uniform, face, body and shoe **textures**, home and away
  - All ratings
  - Dunk, shot and running packages
  - Name, team, height (keeps the in-game size in step), weight, number, hot spot, and every other roster field
  - **Duplicate into free slot**: copy a player into one of 31 empty roster slots
- **Teams** (`bounce.db`)
  - City, name, abbreviation, colours, division and the rest
  - The team's players, with **Move** and **Add**
  - **Export this team...**: a team pack (see below)
  - **Import teams...**: put team packs into this game or mod
  - **New team...**: a new team from a logo, two colours and a players picker
- **Save game** (your `PROGRESS` save)
  - Jam Store credits, XP, stats
  - Unlock all players, all bonus teams, all Jam Store items
  - **Complete all challenges**: unlocks the 20 privileges (Big Head, Unlimited Turbo...) and the boss battles
- **Rules** (`data/common/gamemode/*.xml`)
  - Defaults and menu options for 35 match settings, across 172 modes
  - Show hidden settings in the in-game menu
- **Graphics & Models** (`ATTRIBDB`)
  - ★ quick picks: lighting, screen effects, fire meter, team colours
  - 13 categories, every number in the file
- **Gameplay & Animation** (`anim/bounce.cba`, ANT)
  - ★ quick picks: size, speed, turbo, reach, dunk range, shot chance, bounciness, power-ups, bosses
  - Which dunk, layup or shot each package plays
  - Dunk playback speed and height
  - 20 categories, more than 382,000 values
- **Animations** (the clips come from the running game, once: **Get them from the game...**)
  - All 587 player animations, by kind: dunks, shots, passes, taunts, reactions...
  - **View in 3D**: any player (head, jersey, body) doing the chosen clips, in your web browser
  - **Open in Blender** / **Export for Blender (.glb)**: a rigged, skinned player with one action per clip. **Export as BVH** too.
  - **Put into the game**: in Blender, change the action, then File › Export › glTF 2.0 (.glb). Pick the game clip it replaces, then **Replace the selected clip with...**
    - OpenJam TE plays your clip from the next start of the game (it reads `anim_replace.bin` beside the exe; the list is `anim_replace.json` in the game folder, the files in `anim_mods`).
    - Blender's scene runs at the game's 30 fps, so a clip comes back key for key.
- **Music**
  - Tick the soundtrack songs to play.
  - **Title song › Use my own track...**: your own song (MP3, WAV...) on the title screen.
  - **Game's own** puts the game's title music back.
- **Classic arcade**
  - **Add classic heads...**: the 1993 arcade heads for 31 legends.
    - Pick `nbajam.zip` (your MAME romset) or a `classic_heads.zip`.
  - **Game's faces**: takes the classic heads out again.
  - **Add classic announcer...**: Tournament Edition's calls ("He's on fire!") on 1,120 announcer lines.
    - Pick `nbajamte.zip` (your MAME romset) or a `classic_announcer.zip`.
    - The game's own recordings stay. The F10 panel's Sound page switches between classic and original.
  - Nothing from the arcade game is included.
- **Modifications** (apply at once, no Save needed)
  - Skip the legal / logo / ESRB screens
  - Skip the EA Sports intro video (experimental: untick it if the game stops at start-up)
  - Any button on Press Start, not only START
  - Faster menus (about 2.5x)
  - Faster post-game screens
- **Textures...** (button, `*.ast` archives)
  - View, export to PNG, replace from PNG / JPG, or copy one texture over another.
- **Patches...** (button)
  - Export, make and apply `.jampatch` files (see below).

## Team packs

- A team pack is one team in a folder:
  - `team.json`: players, ratings, looks
  - `players/`, `uniforms/`, `art/`, `sounds/`: the pictures and sounds
- You can edit a pack by hand.
- **Import** puts packs into an empty team slot, or over a team you choose.
- From the command line: `python editor/teampack.py` (`export`, `import`, `room`, `new`).

## Patches: sharing changes

- A `.jampatch` holds only what changed. It never holds the game's own files.
  - So you can share a mod without sharing EA's data.
- **Export changes**: everything you saved in the selected game or mod.
  - Example: all the edits made while building this editor came to 98 KB.
- **Make patch from an installed mod**: only what the mod changes from the stock game.
  - Example: johnz1's Legends v2.0 is **124 MB** as a patch, against 892 MB as a PS3 package.
  - The stock game plus that patch makes all 534 of its files again.
- **Apply**:
  - First it shows what the patch changes, and anything it cannot apply here (for example a player that this game does not have).
  - Player, team, ATTRIBDB and rules changes are matched by name. So a patch made on the base game also applies to a mod.
- The format: [docs/PATCH_FORMAT.md](docs/PATCH_FORMAT.md).

## Command-line tools

| Script | Purpose |
|---|---|
| `editor/dump.py` | Dump ATTRIBDB to readable text |
| `editor/attribdb_io.py` | Unpack / repack `attribdb_big.ast` (RefPack) |
| `editor/edit.py` | Change player-model fields |
| `editor/textures.py` | List / export / replace textures in an `.ast` |
| `editor/jampatch.py` | `export` / `frommod` / `apply [--dry-run]` / `info` for `.jampatch` files |
| `editor/teampack.py` | Export / import team packs, make new teams |
| `editor/classic.py` | Classic arcade heads and announcer (`heads`, `announcer`, `pack`, `remove-heads`, `status`) |
| `editor/intro_song.py`, `editor/music_replace.py` | Your own song as the title music or a soundtrack song |
| `editor/swap_index.py` | The index OpenJam TE's live player swap reads |
| `editor/bgfa.py`, `editor/xpr2.py`, `editor/aptfile.py` | Archive, texture and menu-script formats (libraries) |
| `editor/tdb.py`, `editor/savefile.py` | Read and write `bounce.db` and save files (EA TDB) |
| `editor/apt_dump.py` | Disassemble menu scripts, with constant pools resolved |
| `ant/scripts/report.py`, `validate.py` | Parse and check the ANT gameplay / animation file |
| `ant/scripts/player_gltf.py`, `player_viewer_html.py` | A player with clips as a .glb (Blender), or a 3D viewer page |
| `ant/scripts/anim_to_bvh.py`, `bvh_to_anim.py` | Clips to BVH; BVH or .glb clips back into the game (`anim_replace.bin`) |
| `ant/scripts/all_720.py` | The "every dunk is a 720" demo (`apply` / `restore`) |
| `tools/xiso.py` | List and extract files from an Xbox 360 disc image (the 2010 NBA JAM) |
| `tools/unpack_ast.py` | Unpack any `.ast` archive (zlib or RefPack) |

## Credits

- **johnz1**: the NBA JAM: On Fire Edition modding guide, the mods, and years of mapping this game.
- **OpenJam** (GTTeancum): the PC port this works with.
  - Its `tools/` were the reference for the archive, texture and menu-script formats.
  - This repo has its own code for them, checked to give byte-identical results.
- **NFSTools / LeoCodes21** (VaultLib, Attribulator) and the **Burnout wiki**: AttribSys documentation.
- **Falkrian**: the first ATTRIBDB editor.
- **aluigi** (`nbajamfire.bms`) and **libapt** (feliwir): the archive and Apt layouts.
- **ealayer3** (driftyz700/ealayer3-nfsw, BSD): the music encoder in the exe.
- **three.js** (MIT): the Animations tab's 3D view.
- Built with Claude Code.

---

- Not affiliated with or endorsed by OpenJam's authors, EA, Midway, the NBA, or Microsoft.
