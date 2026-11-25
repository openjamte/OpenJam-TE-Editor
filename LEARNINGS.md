# What we learned about NBA JAM: On Fire Edition's files

Notes from reverse-engineering the Xbox 360 / XBLA build (title ID `584111EC`) as unpacked by OpenJam.
Byte order is **big-endian** everywhere inside the game data unless stated otherwise. Each section says
what was **confirmed in game** and what is only understood on paper.

Contents:
1. [Archives and compression](#1-archives-and-compression)
2. [ATTRIBDB (player models, uniforms, visuals)](#2-attribdb)
3. [bounce.db (rosters, teams, store, music)](#3-bouncedb-ea-tdb)
4. [Save files](#4-save-files)
5. [Textures](#5-textures)
6. [Game rules](#6-game-rules)
7. [Menus (Apt) and boot flow](#7-menus-apt-and-the-boot-flow)
8. [ANT: gameplay and animation](#8-ant-gameplay-and-animation)
9. [Developer leftovers](#9-developer-leftovers)
10. [Status: confirmed vs untested](#10-status)
11. [Open questions](#11-open-questions)

---

## 1. Archives and compression

**`.ast` archives** are EA `BGFA` archives (`BGFA1.05`). The header is **little-endian**; the payloads
are big-endian. Layout as in aluigi's `nbajamfire.bms`; `editor/bgfa.py` reads and writes them.

- Most entries are **zlib** (a few raw deflate).
- Stock archives end with **16 extra bytes** after the last entry. They're not an MD5 of the contents.
  The writer leaves them off (as OpenJam's does) and the game loads archives without them.
- `attribdb_big.ast` uses **EA RefPack** (QFS) instead: magic `10 FB`, then a 3-byte big-endian
  unpacked size, then the standard RefPack commands (2-, 3- and 4-byte copies, literal runs, end
  marker). A plain zlib reader can't open these entries; `editor/refpack.py` decompresses and
  `editor/refpack_compress.py` compresses (greedy LZ77, output within ~2% of EA's size).
  `editor/attribdb_io.py` repacks while keeping RefPack.
- The game **accepts recompressed archives**; no archive checksums were found.

## 2. ATTRIBDB

`data/xenon/bigs/attribdb_big.ast` holds `ATTRIBDB_VLT` (index, 2,047,440 bytes unpacked) and
`ATTRIBDB_BIN` (data, 968,188 bytes). It is a **modern (2006+) EA AttribSys vault, 32-bit, big-endian**,
the same system as Need for Speed and Burnout. Each mod ships its own copy; johnz1's mods ship it
unchanged.

### Vault structure
- **VLT chunks** (`tag`, `u32 size`): `Vers`, `StrN`, `DepN` (names `attribdb.vlt` / `attribdb.bin`),
  `DatN` (records), `ExpN` (exports), `PtrN` (pointer fix-ups).
- **ExpN**: `u32 count`, then 16-byte entries `(id, type hash, size, offset)`. 23,882 exports:
  1 database, 124 classes, 23,757 collections. Type hashes are `Attrib::DatabaseLoadData`,
  `Attrib::ClassLoadData`, `Attrib::CollectionLoadData`.
- **PtrN**: 12-byte fix-ups `(u32 location, u16 type, u16 index, u32 destination)`; type 3 points into
  the BIN.
- **BIN** starts with a `StrE` string table (text values) followed by the data, including the reflection
  type names (`EA::Reflection::Int32`, `Attrib::RefSpec`, …).

### Hashing
Names are **Bob Jenkins' lookup2 hash, seed `0xABCDEF00`** (the same as VaultLib's `VLT32Hasher`).
Verified exactly against the three LoadData type hashes above.

### Classes and collections
- **Class record**: key, ?, `numDefinitions` at +0x08, pointer to definitions at +0x0C (via PtrN),
  layout size at +0x18. A **field definition** is 16 bytes: `key, type, u16 offset, u16 size,
  u16 maxCount, u16 flags`.
- **Collection record**: key, class key, parent key, …, `numEntries` at +0x14, `u16 numTypes,
  u16 typesLen` at +0x18, **layout pointer** at +0x1C, then the type list, then `numEntries` 12-byte
  entries `(key, data, u16 type index, u16 flags)`.
- Values live either in the collection's fixed **layout** (in the BIN), or as **dynamic entries**. A
  dynamic entry holds 4-byte values inline in its data word; anything else is a pointer into the BIN.
- **Arrays** in the BIN: `u16 count, u16 capacity, u16 element size, u16 pad`, then the elements. Some
  pointers lead to a single out-of-line value (e.g. a `Vector4`) rather than an array.
- **RefSpec** (12 bytes): class key, collection key, and a runtime pointer that is 0 on disk. Pointing
  something elsewhere is just a matter of writing a different collection key.
- Collections can **inherit** from a parent (`render_recolouring`: almost every team inherits the
  `team` defaults).

### Naming
- Hashing about 3 million strings from the game's own data names **86% of collections**.
- Strings from the decrypted executable named 13 more classes (`ge_gen3player`,
  `ge_gen3playertexturepackcollection`, `render_recolouring`, `ge_gen3environment`, …).
- Most field names **never appear as text** in the executable, because the code uses the hash values
  directly. Several were confirmed by guessing (`Shoes`, `Body`, `PlayerId`, `HeadScale`, `Geometry`).
- `data/attrib_names.txt` is the 5,913 names that actually match.

### What the important classes are
- **`ge_gen3player`** (779 entries, including `_r` reflection copies). Layout (76 bytes):
  texture-pack collection ref @0x00, `Shoes` @0x0C, `Jersey` @0x18, `Head` @0x24, `Body` @0x30 (mesh
  RefSpecs), `PlayerName` text @0x3C, `PlayerId` @0x40, unknown int @0x44, `HeadScale` float @0x48.
  `bounce.db`'s `AttribKey` names the collection; `ReflectionKey` names the `_r` copy.
- **Body meshes**: `average`, `thin`, `ripped`, `fem`, `jambot`, `mascot`, …. Only `hillary_clinton` and
  `sarah_palin` use `fem_body_mesh`, which is why the stock game has exactly two female players.
  Jersey meshes encode the neck (`_vneck`, `_uneck`, `_tneck`).
- **How textures reach a player** (the reason a traded player keeps his old uniform):
  ```
  ge_gen3player ──► ge_gen3playertexturepackcollection   (shared with the _r copy)
                      └ Items: [uniform 1, uniform 2]     (array of RefSpecs)
                         └ ge_gen3texturepack: Shoes @0, Jersey @0x0C, rim mask @0x18, Head @0x24, Body @0x30
                            └ ge_texture "lebron_james_home_head_dif"  == entry LEBRON_JAMES_HOME_HEAD_DIF in ge_player_big.ast
  ```
  Jerseys are **team** textures (`mia_current_home_cm`). Changing a pack's Jersey reference gives a
  player another team's uniform without touching any picture.
- **`render_recolouring`**: three colour vectors per team/player; nearly all inherit `team` / `player`.
  Probably the accessory colours; unconfirmed.
- **`fx_variables`**: per-venue `exposure`, `reflection_weight`, `shadow_weight`.
  **`postfx`**: `vignette_colour`, `colourlookup_blend`, `dof_sharp_threshold` and many unnamed values.
  **`#7ee4e7dd`**: per-venue player rim-light colours and directions.
- **`#12bedc0f`** (unnamed class): what look like **fire-meter** points per move as `(doer, victim)` pairs
  (`Block [100, -100]`, `Steal [120, -120]`, `BackboardSmash [250, -250]`), plus a `constants` entry
  (500, 300, 600, 0.9, …).
- `data/common/config/memory.cfg` gives the ATTRIB allocator **0.75 MB**, which is worth knowing
  before adding collections.

**Confirmed in game:** same-size edits work: `HeadScale` 1.4 gave LeBron a big head; swapping
Body/Jersey/Shoes meshes made him skinny with a different collar and shoes. Adding new collections
was not attempted.

The 2010 retail **NBA JAM** disc uses the same format (118 classes, 13,157 collections) and the same
`bounce.db` / `.ast` layout.

## 3. bounce.db (EA TDB)

`data/xenon/database/bounce.db`: EA's **TDB** (`DB`) format, as used in Madden/NHL; field names are in
`bounce-meta.xml`. Reader and writer: `editor/tdb.py`.

- **File header**: `"DB"`, version, file size at +0x08, table count at +0x10, **CRC of bytes 0–0x13**
  at +0x14; then the table index (`char[4] name, u32 offset`).
- **Table header** (40 bytes): +0x00 **CRC of the previous table's body**, +0x08 record bytes,
  +0x0C record bits, +0x14 `u16 capacity, u16 count`, +0x1C field count, +0x24 **CRC of header
  bytes 4–0x23**. Then 16-byte field definitions `(type, bit offset, char[4] name, bits)`, then
  records. Fields are **bit-packed, most significant bit first**. Types: 0 string, 2 signed,
  3 unsigned, 4 float.
- **Trailer**: CRC of the last table's body.
- **CRC**: CRC-32 polynomial `0x04C11DB7`, **MSB-first**, init `0xFFFFFFFF`, **no final XOR**. With the
  chain recomputed, the game accepts edited files.
- **Stored value = real value − the field's `rangelow`** in the meta file. That's johnz1's "+1" on
  ratings and height (`rangelow -1`); weight is stored −150, birth year −1900.
- `ScaledHeight` = `inches × 0.0117 + 0.1` matches the stock data (LeBron: 80 in → 1.036).
- **player**: 509 rows. 478 active, **31 `Deleted` slots** (`AttribKey = roster_update`, reserved for
  EA's roster update; reusable as new players), and 18 hidden (`TeamId 99`). **team**: 67 rows; all
  bonus teams have category 2.
- **eatrax**: the soundtrack. Playlist 0 is the title screen (one track). Setting its `InPlayList` to 0
  **silences the start screen** (confirmed).
- **privilegedetails**: the 20 cheats (Mini Men, Power-ups, One-Shot Fire, Big Head, Camera Hog,
  Unlimited Turbo, Retro/Sepia/Disco/B&W filters, and 10 special balls).
- **unlockables** links rewards to challenges: type 2 = privilege, type 3 = boss battle, `UnlockKey` =
  achievement. Many rewards hang on **online / co-op challenges** (`TXT_ARC_FRIEND_*`, `_COOP_*`,
  `_VERSUS_*`).

## 4. Save files

`saves/<base or mod>/…/PROGRESS <timestamp>`:
```
+0x00  "TXT_SAVELOAD_PR"
+0x10  CRC-32 (standard / zlib) of everything from +0x1C to the end
+0x20  size of the embedded database
+0x24  TDB database (same format as bounce.db, own CRC chain)
then   ~CRC-32/MSB-first of the database, then further data (kept as is)
```
- Rebuilding an unchanged save reproduces it byte for byte. Edited saves load (`editor/savefile.py`).
- Tables: `userprofile` (**Credits**, XP, level, stats), `playerunlocks`, **`team`** (bonus teams are
  locked per save), `storeitems` (1,527), `achievement` (84; 28 challenges), `experienceLevels`,
  `roadtripgames`, `userstats`, `eatrax`, ….
- Setting every `achievement.Achieved` unlocks the privileges and boss battles.
- `REAL_AI <timestamp>` is 1 MB of AI learning data with the same outer header.

## 5. Textures

- Xbox 360 archives store `XPR2` textures (DXT1/3/5). Stock ones are **tiled** and byte-swapped.
- `editor/xpr2.py` untiles them (the Xenos 2D tiling) and writes replacements **linear**, with the tiled bit (bit 31 of fetch-constant dword 0)
  cleared, and the game draws those correctly. A reader must check that bit.
- A texture's name inside the XPR2 header is what binds it to a material. Keep the name.
- Replacements are resized to the original size and format.

## 6. Game rules

`data/common/gamemode/*.xml`, one file per mode (172). Each `<Float>` / `<Integer>` setting has
`default`, `range` (the options the menu offers: `2,3,5` or `min-max:step`) and `editable` /
`visible` (whether the menu shows it). There are 35 settings, including quarter length, shot clock,
turbo, points per shot type, on-fire thresholds, goaltending, make-it-take-it, mini players, and
21 / Domination rules. Plain text; edited in place.

## 7. Menus (Apt) and the boot flow

Menus are EA **Apt** movies (`Apt Data:1:7:4` plus an `Apt constant file`), Flash-like, with SWF-style
bytecode, numbered as libapt documents for SAGE-era EA games. `editor/aptfile.py` reads them.

- **`PUSHCONST n` and `GETNAMEDMEMBER n` index the active `CONSTANTPOOL`**, a list of indices into the
  constant file, not the constant file itself. Reading `n` straight from the constant file gives
  wrong names in large files. `editor/apt_dump.py` resolves them using the nearest pool.
- **Boot flow** (`fe/bounce/game.ast`): background loaded → `ChangeMainScreen(BOOTFLOW_LEGAL)` → logo →
  (ESRB) → title. Changing **one operand byte** at `0x6D6C` from `BOOTFLOW_LEGAL` to
  `BOOTFLOW_TITLE_SCREEN` goes straight to "Press Start" (**confirmed**). The title screen keeps input
  locked until the program sends `Handle_ShowPressStart`.
- **Intro video**: renaming `data/common/fmv/EASbrand*.vp6` skips it (**confirmed**).
- **Autosave notice** (`SL_AutoSaveAlwaysOn`): the program calls `TRCManager.HandleTRCDisplayPopup` in
  `framework.ast`. Pressing A on such a popup runs, in `commonpopup.ast`:
  `_global.Bounce_TRC.SetPopupOption({strPopupName, iButtonValue, iControllerId})`.
  An auto-answer was written by **inserting** code at the top of the handler (a rewriter built on
  OpenJam's `tools/apt_movie.py` pointer map, relocating every pointer and function length; removed
  from this repo since it never worked). **Both attempts crashed the game while the menus
  loaded** (`[FATAL] Call to invalid or unregistered function at guest address 0x00000000`):
  - once with `PUSHSTRING` / `OR` / `PUSHGLOBAL`, which no stock movie ever uses;
  - once with only common instructions, plus 6 new constants and a longer pool.

  All offline checks passed both times, so the runtime needs something the file model doesn't
  capture. **Growing menu files is not solved.** Same-length edits work. OpenJam's `NBAJAM_APT_TRACE=1`
  is the tool to find out why.

## 8. ANT: gameplay and animation

`data/xenon/anim/bounce.cba` (17 MB), EA's pre-Frostbite **ANT** runtime. Frosty tooling doesn't apply.
The full format write-up is in **[docs/ANT_FORMAT.md](docs/ANT_FORMAT.md)**; the parser is
`ant/scripts/antfile.py`.

- `ANTSTM3b` (first word = file size), `ANTREF2b` (a **complete schema**: 288 types with field names,
  offsets and kinds, plus pointer-fix-up tables), then **25,034 `ANTDAT4b` asset chunks** that tile the
  file exactly. Assets reference each other **only by 16-byte GUID**. There is **no checksum**.
- **Dunk packages**: `bounce.db`'s `Dunk_Package` names a `ProxyBankAsset`. Its slots (near, far,
  over-the-top, layup, alley-oop) point to choosers such as `DunkPackageFar_HighSkill`. Each
  `RandomChooserEntryAsset` has a `Weight` float and, **0x4C after it, the GUID of the dunk it plays**.
  There are ~118 dunks, 22 alley-oops and 25 layups. Unused: `package_dunk_obama`,
  `DunkPackageFar_Jordan`, `DunkPackage_TEST`.
- **Confirmed in game**: pointing all 145 dunk entries at `int_dunk_overthetop_720` made every dunk a
  720. Same-size edits work.
- **Clip playback speed**: `ClipControllerAsset.FPSScale`, 0.5 on every dunk.
  **Dunk arc**: `InterceptControllerAsset.VerticalWarpCurve` (20 points, 0→~1→0, the fraction of the
  warp towards the rim over time), plus `HorizontalWarpCurve` and warp start / duration.
- **Tuning** includes `LocoTuner` (run 0.5, turbo 0.6), `PlayerModuleData` (max dunk distance 22),
  `DunkTuner` (ranges, minimum rating, max angle), `ShotTuner` (Classic 0.05–0.95, Force Made,
  Force Miss), `PlayerLogicAsset` (block / steal / shove / spin / ankle-breaker reach 10),
  `TurboRuleAsset`, On Fire / HotSpot / Clutch rules, `ScenePartAsset` restitution (ball 0.52,
  floor 1.0), `stat_PlayerScale`, and 65 power-up effects (Shrink 0.35, Power 1.1×, Quickness 2×).
- **Boss battles** have 478 assets of their own: Kobe's three power sets, Shaq's own `DunkTuner` and
  AI, Ming's growth intro, Dr. J's forced Total Domination, and so on.
- 382,161 numeric values in all; the editor indexes them into 20 categories.

## 9. Developer leftovers

- **`options.viv`** (game root): a BIG4 archive with an `options.txt` saying *"This is the settings
  file."* and a signature-like line. **The program never references it**; it's a build-tool leftover.
- **`data/xenon/fe/config/profile.txt`**: the menu framework's trace channels (`ION_TRACE`, `ION_APT`,
  `ION_ASPROFILER`, …). It's real, but its output goes nowhere under OpenJam.
- **In the code only**: a debug menu (`DebugMenuManagerC`, "Sample Test Menu"), a free camera
  (`FreeCameraAsset`), `SkipFE` (straight into a game), attract-mode video, and a draw-call debugger.
  None of these can be switched on from data.
- **`data/common/camera/bouncecamerahd.dat`**: camera presets (little-endian floats), including
  `gp_jam_close/medium/far`, `gp_baseline_*`, tip-off and intro cameras, and six unused
  `marketing1–6` cameras. Not yet decoded.
- The static image before "Press Start" is most likely `loading_screen_1280x720_EN`, drawn by the
  program while the menus load.

## 10. How mods are distributed, and patches

- johnz1 releases his mods as **PS3 PSN packages** (`.pkg`, content ID `UP0006-NPUB13620_00-...`),
  not disc images. Legends v2.0 is two packages: one of 864 bytes (2 files) and one of 892 MB
  (549 files). They contain whole game files. OpenJam's Mod Manager extracts them, converts the
  PS3 textures to the 360 format and builds a mod folder in which every unchanged file is a
  **hard link** to the base game's copy, with `data\ps3` a junction to `data\xenon`.
- Compared entry by entry with the stock 360 game (textures by decoded pixels), Legends changes
  5,907 of 13,330 archive entries, about **119 MB** compressed. 148 of its 533 data files are
  byte-identical to the base game. So most of each download is EA's unchanged data.
- Because mod folders share files with the base game through hard links, **writing a file in place
  inside a mod changes the base game too**. Every write in this project goes to a new file that then
  replaces the old one, which breaks the link instead.
- `.jampatch` ([docs/PATCH_FORMAT.md](docs/PATCH_FORMAT.md)) records changes by meaning where the
  format is understood (ATTRIBDB slots by hash, bounce.db rows by key **and** name, rule
  attributes), as changed archive entries otherwise, and as bytes or whole files as a last resort. A
  diff by meaning is only used if re-applying it reproduces the file exactly. That check caught that
  johnz1's mode files change each mode's teams as well as its settings.
- Legends as a patch is 124 MB. Stock game + patch reproduces all 534 files of the installed mod.

## 11. Status

| Change | Status |
|---|---|
| ATTRIBDB model swaps, head scale | Confirmed in game |
| Ratings, roster details, teams (`bounce.db`) | Confirmed in game |
| Texture replacement | Confirmed in game |
| Rule XML edits | Confirmed in game |
| Save edits (credits, unlocks) | Confirmed in game |
| Skip intro video, skip legal / logo / ESRB | Confirmed in game |
| Title music off (EA Trax) | Confirmed in game |
| ANT dunk swaps (all 720s) | Confirmed in game |
| Unlock all bonus teams, complete all challenges | Written; not reported back yet |
| ANT speeds / heights / tuning, ATTRIBDB lighting / fire meter / colours | Written; untested |
| Growing menu files (autosave auto-answer) | **Crashes**, unsolved |

## 12. Open questions

- Why does the menu runtime reject a grown `Apt Data` movie when every pointer checks out?
- Which `render_recolouring` vector is which colour, and where do per-team away accessory colours
  come from?
- The ATTRIBDB fire-meter class: confirm what the `(doer, victim)` pairs and the constants do.
- ANT: what the second `ANTSTM3b` word is, how the type hashes are computed, the 15 undecoded
  `PriorityDatabase` bytes, and keyframe compression (`Vbr2AnimationAsset`).
- Adding new ATTRIBDB collections (new models / texture packs) within the 0.75 MB pool.
- Decoding the camera preset file.
