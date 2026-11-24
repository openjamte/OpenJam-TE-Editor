# bounce.cba (EA ANT, NBA JAM: On Fire Edition, X360) — format notes

Source: `data\xenon\anim\bounce.cba`, 17,219,908 bytes, big-endian. Opened read-only.
Parser: `ant\scripts\antfile.py` (class `AntFile`). Reports: `ant\scripts\report.py`. Checks: `ant\scripts\validate.py`.

Confidence: **H** = checked over the whole file, **M** = consistent but not fully checked, **L** = guess.

## Top level (H)
```
0x00  "ANTSTM3b"  u32 total_file_size (=0x0106C144)  u32 0x0004A4F9 (unknown, see below)
0x10  "ANTREF2b"  u32 chunk_size (0x11EFC, counted from 0x10)  u32 reloc_table_off (0x11A28, from 0x10)
      ... type-schema blob based at 0x20 ...
0x11F0C  ANTDAT4b chunk #0, #1, ... 25,034 chunks that tile exactly to EOF (no gaps, no overlaps)
```
* ANTSTM size field equals the file size. The second word (304,377) is **not** the chunk count (25,034),
  the object-header count (40,024), the reloc count (47,818) or the asset-ref count (55,413). Unknown (L: maybe a
  runtime memory/handle budget). An editor that changes the file size must update the size word; nothing is known
  about the second word.

## ANTREF2b = reflection/type schema (H)
Blob base = 0x20. Pointers are u64 offsets from 0x20, and are listed in the reloc table at 0x10+0x11A28
(`u32 count`, then `u32 offset[count]`, offsets from 0x20).
```
0x20: u64 type_count (288)   u64 type_ptr[288]
type descriptor (at 0x20+ptr):
 +00 u32 nfields   +04 u32 off_subtype_refs   +08 u32 n_subtype_refs   +0C u32 off_strings
 +10 u32 strings_len  +14 u32 instance_size   +18 u16 align  u16 1   +1C u32 type_hash
 +20 base-class record (16 B; kind 0 = no base, kind 9 = polymorphic embedded base object)
 +30 nfields x 16-byte field records:
       u16 ?(decreasing counter, unused)  u16 fixed_array_dim (1 normally)  u16 name_off  u8 kind  u8 flags
       u32 subtype_ref_index (0xFFFFFFFF = none)  u32 field_offset_in_instance
 [off_subtype_refs]: n x u64 pointer to the referenced type descriptor (for struct kinds)
 [off_strings]: "\0TypeName\0Field1\0Field2..."  (name_off indexes here; type name at +1)
```
Field kinds (H for the ones common in data, M for rare ones): 1 bool(u8), 2 s8/char, 3 u8/enum8, 4 s16, 5 u16,
6 s32/enum, 7 u32, 8 f32, 9 pointer (u64) to an embedded object, 10 inline struct (subtype ref), 11 vec3 (16 B),
12 vec4/point (16 B), 13 quaternion (16 B), 15 **asset reference = 16-byte GUID**. `kind|0x80` = dynamic array
`{u32 count, u32 capacity, u64 ptr}` (16 B); `array<s8>` is a string. Field `b`>1 = fixed inline array (only
GamepadMatchStateData.GamepadStateList[2]).
The type hash (+1C) is what instances carry. It is not CRC32/FNV-1/FNV-1a of the type name (L: probably a layout hash);
not needed, since the table maps hash -> type.
Full schema with field offsets: `out\types.txt` (288 types, 222 of them instantiated).

## ANTDAT4b chunk = one top-level asset (H)
```
+00 "ANTDAT4b"  +08 u32 chunk_size (includes this 16-byte header)  +0C u32 reloc_off (from chunk start)
+10 data base. Every pointer in the chunk is a u64 offset from here.
    object header (also used for embedded objects):
      +00 u32 0xFFFFFFFF   +04 u32 0xF58CAAAF (constant)   +08..+1B zero   +1C u32 type_hash
      +20 u32 payload_off (from object header)  +24 0  +28 0  +2C u32 1
      +30 GUID (16 B; all FF for embedded objects)  +40 name, NUL-terminated, zero-padded up to payload_off
    payload: the fields from the schema, at payload_off + field_offset
    then embedded objects (kind 9 targets), array element storage, and string bytes
[reloc_off]: u32 count, u32 offset[count]  (offsets from data base: each one is a u64 pointer field)
```
* A pointer field is valid only if its offset is in the reloc list. A pointer of 0 that is not in the list is null.
* Asset references between chunks use the 16-byte GUID at object+0x30. 25,033 of the 25,034 GUIDs are distinct, and
  all 55,413 non-null references resolve to an asset in this file. No index or hash lookup is involved.
* Validation (`validate.py`): every reloc target lies inside its chunk. After the chunk header, object headers, array
  headers and pointers, reloc table and all schema-decoded fields are marked, every non-zero byte of every chunk is
  accounted for, except 15 bytes in the 2 `PriorityDatabaseAsset` chunks (nested `array<ptr>` layers; not chased).
* Some parent/child links use `<BaseClass>`/`BaseClassData` (kind 9). For example, `RandomChooserEntryAsset.Weight` sits
  next to an embedded `ChooserEntryAsset { ControllerAsset }`, and `AttributeModifierEffectAsset` has its numeric
  values (Modifier, Duration...) in its embedded base object.

## Dunk packages (H for structure)
* `PlayerLogicAsset.ProxyBankMapping`: bounce.db column `PLAYER_PACKAGE_DUNK` -> `BankPointerAsset "ptr_DunkBank"`
  (and `PLAYER_PACKAGE_SHOT` -> `ptr_ShotBank`). The bounce.db string (e.g. `package_dunk_highskill_ten`) is the
  **asset name** of a `ProxyBankAsset`. (M: the name, not the GUID, is used at runtime, because the db stores the name.)
* `ProxyBankAsset { AssetListItems: array<ref AssetRefPairAsset>, ParentProxyBankAsset }`. All parents are null.
* `AssetRefPairAsset { DefaultController, UserController }`: UserController is the slot (`ProxyControllerAsset`
  `proxy_dunk_near`, `proxy_dunk_far`, `proxy_dunk_far_ott`, `proxy_dunk_layup`, `proxy_dunk_layup_ott`, `proxy_alley_*`).
  DefaultController is what this package plays in that slot: usually a `ChooserControllerAsset`
  (`DunkPackageShort_*`, `DunkPackageFar_*`, `DunkPackageOverTheTop_*`, `DunkPackageLayup_*`, `AlleyoopPackage_*`).
* `ChooserControllerAsset { EntryAssetList, PolicyAsset (Random / LinearSignal / ...), ... }`. Each entry is a
  `RandomChooserEntryAsset` (Weight f32 + base.ControllerAsset) or a `LinearSignalChooserEntryAsset` (Threshold...).
  Entries point to clip controllers (`InterceptControllerAsset "int_dunk_*"`, `MultiTrackControllerAsset "multi_*"`,
  `SequenceContainerAsset "seq_*"`) or to nested choosers.
* Report: `out\dunk_packages.txt` gives the full tree with the file offset of every weight and DefaultController ref.
  `out\dunk_packages_summary.json` gives package -> distinct leaf clips. 51 ProxyBanks: dunk, layup, shot (sig*) and loco.
  Some weights are 0.0 (disabled dunks), e.g. `int_dunk_overthetop_reversespread` in `DunkPackageOverTheTop`.

## Tuning values (H for location and decoding)
`out\tuning.txt` / `out\tuning.tsv` list every field with its kind, absolute file offset and value. Highlights:
* `LocoTuner` @0x2abe04: MinRunSpeed 0.4 @0x2abe68, MinRunSpeedTurbo 0.5 @0x2abe6c, **MaxRunSpeed 0.5 @0x2abe70**,
  **MaxRunSpeedTurbo 0.6 @0x2abe74**, BackpedalSpeedMod 0.25, LocoMagDeadZone 0.3.
* `PlayerModuleData` @0x2ac29c (payload @0x2ac300): ActionLocoToleranceMin 1.0, ActionShotReleaseDelay 0.8,
  **ActionDunkReleaseDelay 0.9 @0x2ac308**, **ActionDunkDistanceMax 22.0 @0x2ac30c**, Bucket* distances.
* `DunkTuner` x4 (default, Force Invalid, Dunk Tutorial, Boss Shaq): Region{Min,Max}Range_{UnderBasket,OutOfRange,OverTheTop},
  MinimumDunkRating, MaximumAngleToBasket, plus FailureFunctions/RegionGrowthFunction -> BezierFunction curves (listed).
* `ShotTuner` x4 (Force Miss, Classic, Force Made, Shot Tutorial): MinSuccess/MaxSuccess, flags, and curve refs
  (Rating2pt/3pt/Proximity/PointDiff... BezierFunction; curve samples are listed at the end of tuning.txt).
* Power-ups/effects: 65 `AttributeModifierEffectAsset` (e.g. "Power Up: KobeSpeed, Speed (Bonus)": AttributeName
  PLAYER_RATING_SPEED, base.Modifier 0.2 @0x2cbee0, Duration -1), 25 `EffectCollectionAsset`, 12
  `GameStateModifierEffectAsset`, OnFire/Turbo/Clutch/Ball/Mechanic rules, plus FloatAsset/IntegerAsset/BoolAsset defaults.
* `out\all_values.tsv` (48 MB) has every decoded leaf of every asset except Vbr2 animation data, with offsets, for grep.

## Not understood / open
* ANTSTM3b word 2 (0x4A4F9). The type-hash algorithm. The constant 0xF58CAAAF in each object header (L: a version or
  base-type hash). The first u16 in field records.
* Vbr2AnimationAsset payloads (compressed animation curves) are decoded only as arrays, not interpreted.
* Kinds 0/11/13 and the unnamed padding fields: sizes are known from offsets, semantics are M/L.
* Whether the game checks any checksum or signature on .cba files: none seen in the file. Not checked in the exe.

## What an editor needs next
1. **Same-size in-place edits** (safe given the structure above): overwrite f32/s32 at the listed offsets (big-endian).
   Examples: weights in chooser entries, tuner floats, effect modifiers. Swapping a clip or sub-package = overwriting a
   16-byte GUID ref with the GUID of another asset of a compatible type (GUIDs are in `assets.tsv`).
2. **Structural edits** (adding entries to a chooser or bank, new assets): rebuild the chunk. That means re-laying out the
   payload, array storage, embedded objects and strings; rewriting the reloc list; updating chunk_size/reloc_off; keeping
   chunks contiguous; updating the ANTSTM3b file size; and deciding what to do with the unknown 0x4A4F9 word. New assets
   need fresh unique GUIDs. Cloning an existing chunk and changing its GUID and name (same padded length) is the easiest path.
3. Test in game, one change at a time, starting with a weight change (e.g. set one `DunkPackageFar_*` entry to 1.0 and
   the others to 0.0).
