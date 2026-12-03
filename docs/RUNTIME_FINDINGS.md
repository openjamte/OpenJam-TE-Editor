# The running game - what is known (OpenJam build, Nov 2026)

Findings about NBA JAM: On Fire Edition's memory and behaviour while it runs, gathered while
building the OpenJam overlay (F10 panel) and the editor. Addresses are guest (Xbox 360)
addresses; host address = guest + 0x100000000 in the OpenJam process. Floats are big-endian.
Things marked *observed* were seen in every test but aren't understood; expect them to break
first. See also ANT_ANIMATION_CODEC.md (animation data, camera parameters, body scale slots).

## Players

### Two kinds of player-class objects (vtable 0x8214DD00; reflections 0x8214E1C0)

- **Named objects** (render objects): built by routine 0x82817B10; OpenJam hooks its last
  instruction 0x82817B78 (r31 = object) to collect them. +0xD8 -> ATTRIBDB player record
  (record +0x3C -> name string, +0x40 PlayerId); +0x104 head scale (float, read every frame);
  +0x108 Big Head flag. One per on-court player plus one reflection each (floor reflection,
  vtable 0x8214E1C0). Duplicated players get their own objects, so head size is per object,
  not per name.
- **Bodies**: four more objects of the same class with no record name, allocated as a block of
  0xEE0 each, just below or just above the named objects (it varies between matches). They hold
  the live world position.
- The game creates these once per session and reuses them across matches.
- Player names from records can be wrong with the Legends roster (Aldridge's says "kobe_bryant").

### Position

- Each body holds two world points: the **hips** (x y z) and, 16 bytes on, a point higher up the
  body (chest, ~2.7 above). The same hips are repeated 0x630 bytes earlier.
- The offset moves between matches: +0x840, +0x950 and +0xE70 have all been seen. Found at
  runtime by shape (camera.cpp FindHips): y 1..10, chest 0.8..6 higher, copy at -0x630.
- Named objects' copy of that field is no guide to which body is which (it matched a different
  player's body in one roster, the same player's in another).
- Body order vs named order differs between matches (shifted by one in Mavericks-Heat, equal in
  Mavericks(Champ)-Blazers): don't map names to bodies by address order.
- No world orientation was found in bodies (no unit vectors, angles or quaternions that follow
  the direction of travel). The hips->chest lean points forward normally but backwards while a
  player holds the ball (they lean back).

### Who is P1 (the human's player) - from the HUD

- 0x7060BD7C: a byte in the HUD's P1-marker draw table (entries 0x60 apart, full of 0xBEBEBEBE
  filler): 4 x the HUD slot P1 controls (0 = first slot, 4 = second). Same address in every match
  tested; only the two human-side slots seen.
- 0x7060D040 (slot 0) and 0x7060D8E0 (slot 1): that HUD slot's court position (x, then z 8 bytes
  on). P1's body = the body standing there. Confirmed with top-down screenshots (the game's P1
  ring under the followed player) across three human pairings: Kidd/Nowitzki, Champ/Nowitzki,
  Gordon/Prince, with passing every 4 s.
- Neither the bodies nor the named objects hold a per-player "controlled" flag (searched byte by
  byte against the HUD flag over 17-21 switches).
- game_IsAiControlled is a BoolAsset (runtime object 0xBFA99160) used by rebound transitions;
  it doesn't store per-player values.

### Live poses (body scaling)

- Per-player pose blocks: joints in rig order, 16-byte slots (rotation quat, translation,
  scale), block stride 0x16C0. Animation overwrites only animated channels, so scale writes
  stick. Offsets from LeftFoot.t: Hips -144, LeftUpLeg -96, LeftLeg -48, LeftFoot 0,
  LeftToeBase 48, RightUpLeg 192, RightLeg 240, RightFoot 288, Spine3 624, Neck 720, Head 768,
  LeftHand 1008, LeftForeArm_Scale 2112, LeftArm_Scale 2208, RightHand 2400,
  RightForeArm_Scale 3504, RightArm_Scale 3600. Scale = .t + 16.
- Found by the y/z bytes of the rig defaults' LeftFoot.t / RightFoot.t plus a unit quaternion in
  the slot before (body_scale.cpp ScanPoses).
- Foot joint axes (rest pose): local x runs down the shoe to the toe (toe at +0.87 x), z across,
  y mostly down through the heel; the bone is tilted 34 degrees. The ankle stands 0.65 above the
  floor. Big feet: length (x) at half the extra, shins at a third, ankle offset (LeftFoot.t x)
  shortened by 0.65 x (0.31 (sx-1) + 0.69 (sy-1)) so soles stay on the floor.

### Finding players from outside the game (the editor's old "Live..." panel)

editor/live.py + live_panel.py, kept but no longer on the editor's toolbar (the F10 panel in the
custom build does the same from inside). Works with any OpenJam build, no hooks:
- Open the process (ReadProcessMemory/WriteProcessMemory); guest memory is at host
  0x100000000 + guest address. Host 0x1A0000000-0x220000000 shows the same 512 MB four times
  (scan one copy: live.one_copy).
- Locate the loaded ATTRIBDB (live.locate): the game rewrites pointers inside it on load, so
  short fragments from across the file vote for where its copy starts.
- From it, each player model record's address (HeadScale sits at record +0x48), as the guest
  pointers that can refer to it (mirrors 0x80000000, 0xA0000000, 0xC0000000, 0xE0000000).
- Scan memory for words equal to the player class 0x8214DD00 or reflection class 0x8214E1C0
  whose +0xD8 is one of those record pointers: those are the players on court, named by their
  record. Head scale at +0x104 (written live), Big Head flag +0x108; the Big Head multiplier
  is the .rdata float at 0x8214CD70 (1.6).

## Court

- Long axis x; hoops at x = +-39.9, z = 0; rims 13.4 up (10 ft, ~1.34 units/ft); floor y = 0;
  baselines about x = +-47, sidelines z = +-25. Standing hips ~4.4 up; dunks take hips to 10-18.
- Dunk detection used by the dunk cam: hips above 10.5 within 14 of a rim; highest and nearest
  wins (defenders jump too).
- Photo heads (and sprites such as cheerleaders) are cards the game turns to face the camera
  while it builds the frame, from the camera parameters. Overriding the view only at render
  passes left them facing the game's camera (edge-on from above). Fixed by also writing our
  camera at the end of sub_823F1888 (0x823F1A2C, r27 = parameter table), the game's "set view":
  it stores View (+0xE0), works out gCameraPos (+0xE8, via sub_823F1810) and tViewProjection
  (+0xEC). Projection is set by sub_823F1690.

## Camera parameters by name

Parameter table at *(0x82BCFBF0); each entry -> parameter object, name string at +0x24,
current value at *(param+76): +0xDC Projection, +0xE0 View, +0xE4 World, +0xE8 gCameraPos,
+0xEC tViewProjection, +0xF0 tWorld. From +0x100 on: parameter blocks (+0x44 name):
xform_camera, camera, xform_world, skinning, misc, material, xform, ..., shadow, lighting,
reflection, particle, jerseyblendshape.

## Rubber banding

- ShotTuner - Classic PointDiffFunctions: a Bezier over score gap -10..+10 giving a shot-chance
  change between AxisY_Min/Max (+-0.1 stock). Editor picks: 0x2C5564 (trailing by 10+, 0.1) and
  0x2C5560 (leading by 10+, -0.1); CPU adaptive AI booleans 0x18E48 / 0x1EC6C / 0x2D44C (Classic,
  Passive, Domination). Edits apply at game start.
- At runtime the curve is copied to a heap object: P = pointer to the samples, axes at P+20 /
  P+28, Ymin P+36, Ymax P+44 (the file layout differs - patching the file bytes in memory does
  nothing).

## Input

- sub_8299C658 reads the pad twice: the first copy at r1+96 is used for triggers and sticks, the
  second at r1+208 for buttons. XINPUT_STATE: packet @0, buttons @4, LT @6, RT @7, LX @8, LY @10.
  The game ignores a state whose packet number hasn't changed.
- Passing (A on offence) moves P1 to the receiver: the quickest way to switch P1 in tests.

## Textures in a match (live player swap)

- A match loads each player's textures once, at tip-off, and draws them from where they were
  loaded; the player's ATTRIBDB record (+0xD8 on the player object) isn't looked at again, so
  pointing it at another record changes nothing on screen.
- Loaded XPR2 textures lose their header (zeroed); the pixels sit on 4 KB pages of their own, in
  the file's form (tiled, 8-in-16 swapped). Only one copy is in memory (the physical views
  0xA0000000.. and its mirrors); the GPU reads it directly (REX_TEXTURE_LOG=1, SDK patch 0013,
  shows texture loads with base and mip addresses: a face is 1024x512 DXT5 with its mips
  further into the same file).
- Writing new pixels there does nothing until the runtime's GPU-side copy of guest memory is
  told: Memory::InvalidateHostWrite (SDK patch 0012). Then a face changes mid-play.
- The texture-name strings in memory are a packed name table with no pointers; textures are found
  by content instead (player_swap_textures.txt: pixel size, shape, two 32-byte samples).
- Same pixels under different names are common (stock bodies, team shoes): treat as one.
- The HUD name texture of the human player (P1) differs in part from its file.
- Faces: 235 at 737,420 bytes, 25 at 737,404 (the header's name length; pixels the same size);
  a few (LeBron, Kobe) twice the size. Bodies 393,356/393,340; HUD names 131,196/131,212.

- Body builds: average/thin/ripped/fem_body_geo are the same size, with identical triangle
  lists and _MESH (skin weights, skeleton); only the vertex block (STRM, 1710 x 20 bytes:
  pos 4f16, normal 4f16, uv 2f16) differs, by at most 0.16 units. Each is loaded once per
  match, page-aligned, shared by every player with that build. Overwriting it with another
  build's block lands exactly but breaks rendering in some matches (other players' bodies too):
  something keeps a derived copy. OpenJam has it behind NBAJAM_SWAP_BUILD=1.
- Body builds by bone (bone space, x along the bone; thin / ripped vs average): upper arms
  y 0.83/1.07 z 0.91/1.05, forearms y 0.80/1.06 z 0.94/1.12, shins y 0.93 z 0.89 (thin),
  neck y 0.85 z 0.93 (thin); spine/chest ~1. Builds differ mostly in arm thickness.
- LEGS GO MISSING (other players too) after: overwriting a build's vertices; changing a
  player's dunk/shot packages mid-match (even to ones loaded for another player); and any
  pose write from body_scale (even only the *_Scale arm joints of two players, every 2 s).
  The F10 BODY sliders make the same writes. Suspect: pose addresses going stale / not being
  poses between rescans, so writes land in another player's data. Not solved.
- Jersey numbers and back names: drawn at match load, not textures in the archives. The match
  set-up (sub_822C8570) reads roster table 0 field 16 (JerseyNum; lookups go through
  sub_822A9AC8(field, table, row)) into a 56-byte record per player on court: +0 match slot,
  +4 roster row, +12 team, +16 jersey number, +20 home / away, +40 the back name (upper case,
  16 bytes). sub_82263E58(context, slot, player) draws the jersey from it: the font
  "jersey_font_<team>_<home/away>" (genbigs/jersey_font_big.ast: a text BMPFONT plus its glyph
  texture), the name into the slot's name target (context[17 + slot]) and the number into its
  number target (context[21 + slot]), which the jersey shader samples (jerseyNameTexture,
  jerseyNumberTexture, jerseyFrontNumberDest / jerseyBackNumberDest). Changing the record and
  calling that function again redraws them mid-match (OpenJam src/jersey.cpp). The targets'
  contents stay on the GPU (zeros in guest memory, even with readback_resolve=full).
- The stat store also has PLAYER_HEIGHT (inches), PLAYER_ASSET_ID (= roster id), PLAYER_POSITION,
  PLAYER_TEAM_INDEX; PLAYER_JERSEY/_BODY/_HEAD/_SHOES/_COLOUR/_INDEX have no entries in a match.

- Stock texture layout (tiled DXT, 8-in-16 swapped, full mip chain), measured by decoding each
  level and comparing with the base scaled down: each level has its own tiles (block counts
  rounded up to 32 x 32) until its smaller side is 16 texels or less; the rest share one last
  32 x 32-block tile (the packed tail). For a wider-than-tall face (1024 x 512 DXT5, 737,280
  bytes): levels at 0x0, 0x80000, 0xA0000, 0xA8000, 0xAC000, tail at 0xB0000 with 32x16 at
  block (0,4), 16x8 at (0,2), 8x4 at (0,1). Stock mips are plain averages (box filter).
  editor/xpr2.py rebuild_stock() writes replacements this way (faces and HUD names verified in
  game); square body/shoe textures (colour-coded masks) didn't match this layout - those still
  get the old base-only linear build.
- A replaced texture without mips (the old texture replacer) is a different size, so the live
  player swap can't use it, and it shimmers at a distance.

## Ratings in a match

- bounce.db is in guest memory (player records of 332 bytes, e.g. Kidd at 0xBC6562EC); the
  ratings are 5-bit fields at bits 2473-2637 (bytes 309-329).
- During play nothing reads the records (guard-page watch, OpenJam NBAJAM_MEM_WATCH: 0 touches in
  10 s), so changing them mid-match does nothing.
- While menus and loading run, the reads come through the front end's script bridge
  (sub_82336058 < sub_82358CD8 < sub_828A72B8 / sub_8299E988 / sub_828AAEE0 ...), via the DB
  library (sub_822A9AC8, field getter sub_824C2420).
- Marking Kidd's ratings 21..30 before loading and searching the match's memory found no copy as
  u8/u16/u32/float (only a stack leftover of the first seven at 0x705C1429): the match keeps
  derived values, not the ratings.
- The in-memory database is not reloaded at match start: an edit to a record before team
  select is still the only copy at 85 s, so editing memory then = editing the file.
- The player object (first 24 KB from where it is built, the r31 of the hook at 0x82817B78)
  holds nothing that follows the ratings: dumps of two normal runs and one with Kidd at
  all-1/dunk-10 differ in 5 words, none rating-like (an earlier one-run comparison suggested
  otherwise - it was match-to-match noise). Rating-derived values live somewhere else.
- Behaviour: four players at all-1 vs all-10 (one run each): Heat 14 vs 22 points by mid 2nd
  quarter - in the right direction, not yet proof.
- Objects move between runs (Kidd 0xBA30A400 / A6A0 / B1B0 / B740); the game uses the 0xBA..
  view, outside tools may show a mirror (0xDA..). Find objects by name, not address.
- FOUND: the match keeps ratings in a keyed per-player store. At load, the script native
  sub_8299E988 (2 s before players are built) calls a game method that runs sub_822C8570,
  which reads each player's columns and stores them with sub_8270F578(store, 1, key, id, value)
  -> key hashed with FNV-1 (sub_8238DDF8: h = h*0x01000193 ^ c from 0x811C9DC5) ->
  sub_82714548 -> sub_82712CB0(entry, id, value, listeners): values[id - entry[+8]] = value,
  values = entry[+32]. Keys PLAYER_RATING_SPEED, _3PT_SHOOTING, _2PT_SHOOTING, _DUNK, _PASS,
  _DRIBBLE, _STEAL, _BLOCK, _STRENGTH, _CLUTCH; values are float rating / 10; id = the player's
  slot in the match (0-3), entry[+8] = -1. Entries look like
  [1, hash, -1, 3, -1.0f, 20.0f, ...] (the rating's range). Gameplay reads the arrays all the
  time (sub_8270E6F8). Writing them mid-match is the stat half of the live swap (OpenJam
  src/stat_store.cpp, hook NbaStatSet at 0x82712CB0).
- PLAYER_SCALED_HEIGHT is in the same store (the roster's ScaledHeight, e.g. Kidd 0.9892); its
  array (values+4 = slot 0) is the per-match height table the game copies into Reference.s
  every frame (0xBFC6F764 in the runs so far). The store's arrays sit 0x40 apart.
- Research tool: NBAJAM_MEM_WATCH="ms|guest-hex|bytes|seconds" (+ NBAJAM_MEM_WATCH_STACKS=1)
  logs which recompiled functions read a stretch of guest memory (PDB beside the exe); also
  "ms|player:name+hexoff|...", "built:name|hexoff|bytes|secs" (armed at the player's set-up),
  NBAJAM_MEM_WATCH_WRITES=1 (writes only); NBAJAM_DUMP_PLAYER="name|ms|bytes|path".

## Test harness notes (OpenJam)

- Scripted input: NBAJAM_INPUT_SCRIPT="delay_ms:BUTTON;..." (START, A, B, X, Y, UP/DOWN/LEFT/RIGHT,
  LB/RB, LSL/LSR/LSU/LSD for the left stick), NBAJAM_INPUT_HOLD. The stock script
  `8000:START;3000:START x5;2500:A x4;2500:START;2500:A;2500:A;2500:START;3000:A x6` reaches
  Mavericks vs Heat at about 90 s.
- Team select is the screen before the 4th A (D-pad moves the team cursor); on the next screen
  the left stick up/down swaps the player in a slot (Kidd -> Champ).
- Screenshots: NBAJAM_CAPTURE_PATH (with %d) + NBAJAM_CAPTURE_AFTER_MS list; 3840x2160 PPM,
  25 MB each - convert and delete as they come.
- Camera test views: NBAJAM_CAMERA_SHOTS ("ms:fp:N", "ms:behind:N", "ms:view:N", N = -1 for P1),
  NBAJAM_CAMERA_TOP=1 (straight down on the followed player), NBAJAM_CAMERA_FEET=1 (low side view),
  NBAJAM_CAMERA_DUNK=1, NBAJAM_BODY="Big=2.2", NBAJAM_FOOT_SHAPE="wx,wy,wz".
- The "stuck" watchdog (no frame for 45 s, or nothing pressed for 20 s) restarts the game as a
  NEW process: tests must stop that one too, by its own PID - never every nbajam_ofe.
- Overlay code runs on the render thread: one VirtualQuery per guest address made a 0x40000
  search take ~6 s and stalled drawing (and tripped the watchdog). Cache regions.
- HUD P1 from a screenshot: blue-bar mean (B-R) at y 0.125-0.137 of the frame, slot 0 bar x
  0.09-0.19, slot 1 bar x 0.25-0.36, threshold 20.

### Which ATTRIBDB the game uses

- A mod's `rend_roster_update_big.ast` (beside `data\`) holds an entry ATTRIBDB_BIG: a whole
  attribdb_big.ast. When it is there the game builds players from it, not from
  `data\xenon\bigs\attribdb_big.ast` (edits to that one only showed through the live swap, which
  read it). Pack edits (uniform, head, body, shoes) must go into the roster update's copy;
  swap_index.py now reads it.
- The face, body, shoes and uniform pictures come from the model's packs; a spare model given
  another player's meshes and pack pictures shows that player (dreamteam_kits/own_models_ru.py).

## Turbo, rules and rubber banding in a match (OpenJam src/game_tweaks.cpp)

- PLAYER_TURBO_METER in the keyed store is only the published 0-100 meter (set through
  sub_82712CB0 every tick while it changes). The real meter is a float 0..PlayerTurbo_MaxValue
  (300 stock) at +0 of one of four per-player value records (vtable 0x82027A7C at +0x14 and
  +0x20; 0x100 apart, e.g. 0xBC534F08 slot 1, 0xBC535008 slot 0). Holding it at the maximum gives
  unlimited turbo; holding the store value or the HUD's list of meters does nothing. Found with
  NBAJAM_TURBO_FIND (memory searched from inside the setter, values 3x the published one).
- The match's rules are one-value entries in the same store ([9, FNV-1(name), 0, ...], value at
  *(entry+32)): ScoringMechanic_* points and ShotClock_TimeLimit take effect at once when written
  mid-match (2-pt jumpers worth 7: score went 2, 9, 16).
- Rubber banding: one ShotTuner curve object per match, found by -10.0f at +20, 10.0f at +28 and
  the y range at +36 / +44 (+-0.1 stock).
- Ball / court (not yet working live): the ball's material (restitution 0.52, frictions 0.4,
  drags) is at one place (0xBB85A658 in tests) and TuneableCourtData twice (half / full court:
  BallRadius +0, RimHeight +28, RimRadius +32); writing them mid-match changed nothing visible.
- Ball size (works, looks only): the ball mesh (*_BALL_GEO, same for every ball, 736 vertices of
  20 bytes, half-float positions at +0) is in memory once; scaling its positions resizes the ball
  at once (src/game_tweaks.cpp). The rig defaults (ball rig Ball.s, stanchion Ball.s, player
  Ball_Scale_Translate.s) are copied at creation and changing them did nothing.
- Hoop height (works, from the next start): the stanchion rig's defaults (Arm.t 0,11.94,-11.96;
  Backboard.t 0,1.41,10.05; Hoop.t 0,0,0.373; y up, arm + backboard = 13.35 units = 10 ft) are
  copied by each hoop as it's made. Raising Arm.t's y as the rig set-up stores it (or in
  bounce.cba at 0x46AA4) raises backboard, rim and net, and shots and dunks go to the new rim.
  Writing the three live copies mid-match moved nothing.

## Particle effects (OpenJam src/effects.cpp, the EFFECTS page)

- Effects are XML in genbigs/rend_misc_big.ast: FX_COMMON_PARTICLES (ball, players "bounce1-4")
  plus one file per court (stanchions, world). Each <particleEffect> names an effect (another
  FX_ entry, itself XML), a bone, and the events that turn it on/off. Event id = FNV-1(name).
- One effect object per match takes every event: sub_822819F0(fx, event, index, blend[3],
  colour[4], flag); table of sorted 40-byte entries at [fx+12, fx+16). index = which of the
  entities having that event (players: HUD order). Colour only matters with <colouroverride>.
- Calling it from the pad hook fires anything the match's XML has: BALL_FIRE_ON (flaming ball),
  BALL_TEAMFIRE_ON (blue), TURBO_BALL_ON, PLAYER_FIRE_ON (shoe fire + HUD flame), FIRETRAIL_ON,
  TEAMFIRETRAIL_ON, NET_BURN / NET_BURN_BLUE / GLASS_BREAK (index = hoop). Effects stay on until
  the off event; the game's own off events can be dropped in the hook (r4 = 0).
- The XML is read from the archive text at each match load (sub_82287B48 per element, r4 = name
  in the text, r5 = length). At the root element nothing else is read yet, so the text can be
  rewritten in place: minified it frees ~6.8 KB for new entries.
- Limits (each crashes the load with a call through an unbuilt particle object):
  - total effect instances per match: fullcourt 97 common + 25 court took +20, not +24. An
    entry in CommonPlayerEffects counts 4 times; use PlayerEffects1-4.
  - bones that work: Hips, Neck, Head, Left/RightHand, Left/RightFootEnd, Left/RightToeBase,
    Trajectory, Ball. Spine*, *UpLeg, *Arm don't.
  - FX_ICEYSPARKLE, FX_TOONBOOF, FX_DUSTCLOUD, FX_BLUEEXPLOSION, FX_SHIELDRING, FX_GLASS_SHARDS,
    FX_STARFLASH are textures, not effects; fx_teamfire_vortex doesn't load in a normal match.

## Music (Pathfinder): your own track as one of the game's songs (editor/music_replace.py)

- xenon/audio/music/pathfinder/main_stream.mus: table of 12-byte entries from 0x08 (segment << 16,
  header offset, audio offset), 2769 segments. Header: 05 04 AC44 (codec 5 = EALayer3 v5, stereo,
  44.1 kHz), 0x40000000 | samples, two more words. Audio: blocks [u32 flags|size, u32 samples,
  granules], one MP3 frame (1152) each after a first 47-sample block (the LAME delay: each segment
  was encoded on its own); the last block has flag 0x80 and a short count, so blocks sum exactly to
  the header; segments padded to 128 bytes.
- Songs are runs of segments, in the database's eatrax order: ID 0 (the title song, Glitchy and
  Grimey) is segments 0-80; ID n is run n+1 (checked for ID 10, B-Ballers = segments 414-446 by
  finding its audio in memory while it played). Playlists: eatrax.PlayList 0 title, 1 menus,
  2 in game; InPlayList turns a song off.
- The ealayer3 tool (github driftyz700/ealayer3-nfsw, BSD) -E writes exactly this block format.
  Built here without Boost/mpg123 (stand-in headers); fixed a crash: MpegParser read a 10-byte
  frame header into an uninitialised buffer, so a short read at the end of the file decoded as a
  frame with sample rate 0 (divide by zero, now and then).
- Pure digital silence encodes to nothing; music_replace.py fills with +-1 noise instead.
- What the game plays, seen in a log of its reads of main_stream.mus (NBAJAM_MUS_LOG=1, a
  research switch in the SDK's NtReadFile, offsets by the file pointer): the title screen plays the
  title song from segment 1 on, one segment after another (2.6 s each) - not a two-segment loop;
  a match plays its own song's run (e.g. 904-925, 2051-2080). The song changes between segments.
- Keep the file in order. New audio appended at the end with the table and map pointed at it
  (segments 0 and 1, one long segment each) made a match play the moved segment 0 - the user's
  track - instead of its own music, and a long segment holds up any change of song. music_replace
  now writes every segment's audio in table order and keeps the game's segment lengths;
  intro_song puts the track in segments 1-80.
- Base game (Dec 2026): title song replaced with the user's track; originals kept as
  main_stream.mus.original (hard link) and bounce.db.before-bulls.

## Frame rate (Dec 2026)

- The game runs at 60 fps whatever the display: guest refresh 30/60/120/240 Hz and vsync off
  (vblanks at 1000 Hz) all give 60.0. It paces itself, not by vblank count.
- It steps a fixed 1/60 s per update (NBAJAM_DT_LOG: the effect system's time, a double at
  sub_82281EF0's this+920, +0.01667 per call while real frames take 16-20 ms). So lifting the cap
  would run the whole game faster; a real 120 fps needs frames drawn between updates
  (interpolation), not a setting.
- In a match the guest threads mostly wait (profile: ~85% of samples in kernel waits): plenty of
  headroom. Sleepers: a 10 ms periodic timer (sub_82AA23F8), worker polls of 1 ms and 5 ms.

## Teams: what moves with a team, and what doesn't (editor/teampack.py, Dec 2026)

- **Abbreviation** names a team's asset files. A team given an abbreviation the game has no files
  for (the Dream Team's "USA" put on Miami's slot) never finishes loading a match: the loading
  screen stays up, the match itself running behind it. A team keeps its slot's abbreviation.
- **AssetID** picks the logo panel behind the players on team select and the pause screen (the
  Dream Team mod's 53 shows the Sad Pandas' panda ears). The scoreboard plate, small logo,
  "... WINS!" and the match intro's LED panel follow **RenderAssetID** (ge_hud_big.ast, set n =
  the base game's team n's abbreviation). The team-select tile's logo is in neither texture
  archive by name (presumably the front end's own files): an imported team shows its slot's.
- Art sets of the teams EA cut (49 FF, 54 ADI, 56 ESPN, 58 OGJ, 59 KAB) are spare: those
  teams draw with set 0.
- **Empty team slots** (the base game's 54, 58, 59: no players) can hold a team: given players,
  Division 1 / Category 0 and Unlocked 1, slot 54 shows on team select among the NBA teams
  (Toronto - Utah), pushing Washington to a second page (RB, "More Teams").
- **Faces**: with OpenJam's live player swap (player_swap_index.txt in the game folder), the
  on-court pictures come from the index, i.e. from the models' packs in the ATTRIBDB the game
  builds players from (a roster update's copy when there is one). The Dream Team mod's real
  faces and USA kit are there, not in data\xenon\bigs\attribdb_big.ast - export reads the same
  ATTRIBDB, and import rebuilds the index.
- The base game's team-99 players are its secret characters (Shaq, Iverson, Snoop...), most on a
  shared placeholder model (stickman_red); the Legends mod's are the old rosters it replaced.
  Spare models nobody plays as: the Roswell aliens, JAMbots, and in the base game a few named
  models with no player (michael_jordan, snoop, the birds...).
