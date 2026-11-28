# ANT animation data (VBR2) — what is known

Findings from November 2026, reading OpenJam's generated code (guest addresses below) and
capturing the running game. Companion to [ANT_FORMAT.md](ANT_FORMAT.md).

## The clips

- `bounce.cba` holds **742 `Vbr2AnimationAsset`** clips. `AnimationAsset.CodecType` is
  `0x56425232` = **"VBR2"**. `EndFrame`/`NumKeys` give the length (a basic one-hand dunk: 78 keys).
- Skeletons (`SkeletonAsset`): `Bounce_ANT_Skeleton_Rig` **88 joints** (players), `Basketball_Rig`
  6, `stanchion_rig` 15. Joints are `{JointName, ParentIndex}`; joint 0 `Reference`, 1 `AITrajectory`
  (`TrajJointIndex` = 1).
- Player clips animate **66 rotation channels + 5 vector channels** (`Rotations`, `Vectors`,
  `Floats`, `Const*`). `ChannelToDofIndices` maps channels to the rig's degrees of freedom.
- Compression: **DCT over blocks of 8 frames** (`FrameBlockSizes` has ceil(keys/8) entries,
  `DctScale`), quantised; constant channels stored once (`ConstantPalette`, `ConstChanMapSize`);
  vectors use `VectorScale`, `VectorOffsetScale`, `VectorOffsetSize`.

## The decoder in the game (guest code)

| Address | What it does |
|---|---|
| `0x828BE758` | returns `'VBR2'` (the codec's type) |
| `0x82906C98`, `0x82906D98` | per playing animation: evaluate two frames (for blending) via `0x828F78D8` |
| **`0x828F78D8(state, frame)`** | **evaluate a clip at a frame**: block = frame>>3; `0x828DA068` checks the block cache, `0x828F76C8` → `0x828F75F0` → `0x828BF2A8` decodes a block; then `0x828DA198` |
| `0x828BF2A8` | bulk block decode (called in chunks; ~400/s in a match) |
| `0x828DA198` | turns a decoded frame into the pose: `0x828BF418` (rotations → quaternions, uses sin/cos at `0x82220E70`), then `0x828BF970` (→ `0x828BF720`) |

Decoder state (the object passed as r3, one per playing animation): `+28/+32/+36/+40` frame
indices (frames either side of the current time), `+0x3C/+0x40` blend fractions, `+0x98` block
(frame/8), `+72` → the clip (its Flags at +76, Rotations at +78, i.e. file `payload+0x5C` = ptr+76),
`+68` → cache/working data, results stored at `+116` / `+124`.

Output (`r4` into `0x828BF418`/`0x828BF970`): an array of **unit quaternions (x, y, z, w,
big-endian floats)** — confirmed on a capture (249 of 256 four-float groups have length 1).
Clips are not loaded as one block: each lives at its own 128-byte-aligned guest address.

## Tools

- OpenJam (local build) `src/anim_probe.cpp`: `NBAJAM_ANIM_PROBE=1` counts calls / logs args of
  the codec functions; `NBAJAM_ANIM_CAPTURE=1` writes `anim_capture.bin` (state + pose buffer per
  evaluation at `0x828BF970`).
- Unattended runs: `NBAJAM_INPUT_SCRIPT` walks into a match; the SDK patch
  `0008-run-silent-without-audio-device.patch` lets the game run with no audio output.

## Next

Call `0x828F78D8` from a hook for every frame of a playing clip (using the game's own decoder
object, then restoring it), dump the quaternions, map channels to the 88 joints via
`ChannelToDofIndices`, write BVH for Blender. An encoder (for new animations) needs the block
decode (`0x828BF2A8`) understood in full.

## Status (end of 26 Nov session)

- Calling `0x828F78D8` for arbitrary frames only returns blocks already in the clip's block cache
  (`0x8230EA08` looks the block up in a list filled ahead of time by streaming), so the export hook
  (`NBAJAM_ANIM_EXPORT`) gets block 0 right and stale data after.
- The recorder (`NBAJAM_ANIM_RECORD=1`, hooks after the game's evaluate calls at 0x82906D04/D14/DB4/DC4)
  works: 8 unattended minutes gave 124 clips, 45 complete (`anim_frames.bin`).
- A frame is ((Floats+3)&~3 + (Rotations+Vectors)*4) floats: rotations (x y z w) then vectors.
  Full-body clips (66 rot) use AnimRig slot order minus deltaQ/deltaT - verified by drawing a
  standing pose. Partial clips (34-58 rot) need `ChannelToDofIndices`: IndexData is (count, first
  index) byte pairs - for full-body clips 1+1+31+31+2 = 66 rotations then 1+1+3 = 5 vectors - but the
  index space is not yet identified (neither AntRig nor AnimRig flattened slot order fits;
  indices reach 0x4E). Next: try the rig's combined DOF order (q and t interleaved per joint) or
  the DofSet the animatable's rig binds.
- Viewer: ant/viewer/bvh_viewer.html (three.js BVHLoader); GIF: ant/scripts/bvh_gif.py.

## Viability of exporting every clip (27 Nov)

- Data layout: every clip has exactly ceil(keys/8) blocks; `Data` = sum(FrameBlockSizes) plus
  ~1,135-1,145 bytes (about 71 channels x 16 bytes: a per-channel header).
- In memory, all 742 runtime clip objects exist from boot, and the compressed data is resident at
  the clip object's +104 pointer: 636 clips identical to the file, 102 partly (header placement
  guess), 4 not found. What streams during play is the per-block *decode buffers*
  (`0x8230EA08` lists the blocks that have one), not the compressed bytes.
- So the game's own decode chain can be run on any block of any clip from a hook, given buffers
  and a decoder object we build: 0x828F76C8 (driver) -> 0x828D99F0 (per-channel unpack, vector
  bit-unpacking) -> 0x828F75F0/0x828BF2A8 (bulk) -> 0x828DA198 -> 0x828D9828 (+0x828D9048,
  0x828D91C0; inverse DCT) -> 0x828BF418 (quaternions) / 0x828BF970 -> 0x828BF720.
- A Python re-implementation is ~2,000 mostly-VMX instructions (unpack ~820, DCT ~300,
  quaternions/vectors ~340, constant merge ~630): viable but weeks; needed for an encoder.

## Exporting every clip (27 Nov) - works

`NBAJAM_ANIM_EXPORT=all` (OpenJam build, src/anim_probe.cpp), in a scripted match:

- Block cache entry: block number +20, **decode state +44 (2 = decoded)**, +40 must be 0, frames from
  +64. Borrowing cache slot 0 (`state+132+20` / entry at `+52`) and clearing +40/+44 makes the game's
  evaluator decode any block of the clip.
- To reach clips that aren't playing, the hook applies the decoder set-up's arithmetic
  (`0x828D8E08`) for another clip to a playing full-body decoder (+44 floats/frame, +48 constants,
  +52 aligned size, +56 components per rotation, +80..+108 section pointers; the clip's +108 =
  data + ConstPaletteSize*4), exports it, then restores the decoder and invalidates its block.
- Result: 481 full-body clips (66 rotations, 5 vectors, no constants) exported in one pass, 65 MB.
  Every clip also in the recorded reference (35 clips, 1,771 frames) is byte-identical.
- Not yet: the ~260 clips of other shapes (partial channel sets with constants) - same method,
  needs a playing decoder of each shape, plus the constant-channel map for BVH.

## All clips, every layout (27 Nov) - works

`NBAJAM_ANIM_EXPORT=all` now runs every resident clip (741 of 742; `pass_outoftwohanddunk0`
isn't loaded in a match) through one playing full-body decoder, whatever its layout. All 79
clips that are also in the recorded reference (47 of them partial) match value for value
(152,854 channels); only the unused fourth word of vectors differs (stale memory).

The decoder's output is the clip's *animated* channels only. To rebuild full poses
(scripts/anim_to_bvh.py):

- **Data** starts with the constant channels: one ConstantPalette index per component (4 per
  rotation, 3 per vector, then floats); then ConstChanMapSize bytes of **run lengths** over the
  clip's channels, alternating animated / constant, starting with animated (fits all 259
  partial clips); padding to 4; per-channel header (d44*4); vector offsets; DCT blocks.
- constant rotation component = `2*palette[i] - 1` (unit length); constant vector component =
  `VectorConstMin + VectorConstDelta*palette[i]` (hand-aux offsets come out equal to the rig's
  rest pose, mirrored left/right).
- channels are rotations then vectors; **ChannelToDofIndices** ((count, first DOF) byte pairs)
  gives each channel's rig DOF. A complete clip fixes DOF -> AnimRig slot order, so clips with
  fewer channels (hoop without ball: `0d00`; a pass without ball scale) map through it.
- Rigs: player `Bounce_ANT_Skeleton_Rig` (66 rot + 5 vec), `stanchion_rig` (8 + 7: arm,
  backboard, rim, three net segments with translation and scale, and the ball - used by the
  stanchion halves of dunks and by every shot_success/shot_miss rim clip).
- Vector slots are local translations (Hips.t carries the jump); the BVH gives those joints
  position channels, which replace the bone offset.

## The way back in: replacing clips at runtime (27 Nov) - works

OpenJam build, `NBAJAM_ANIM_REPLACE=1`: at the four evaluate call sites (the recorder hooks),
right after the game decodes a block and before it reads it, the block's frames are
overwritten with ours for every clip listed in `anim_replace.bin` (next to the exe):
'REPL', AnimId, keys, bytes per frame (LE u32), then frames in the game's layout (the clip's
animated channels). `ant/scripts/bvh_to_anim.py OUT.bin TARGET=source.bvh [--loop]` makes it
from any BVH with our skeleton (joints matched by name, resampled or looped to the target's
length).

- Round trip clip -> BVH -> game layout: within 0.03 deg (0.5 deg on one near-gimbal joint);
  the net's scale channels can't be stored in BVH and come back as 1.
- In game: tipoff_idle_offball_a/b replaced with looped taunt_standing08/10; the recorder
  (run after the replacement) saw 161/161 and 171/171 frames identical to ours.
- Fixed on the way: the BVH export treated ~5% of frames as gaps (the game's quaternions are
  up to ~5% off unit length) and interpolated them; complete exports are now taken as is.

## Player models (27 Nov) - reading and skinning works

`ant/scripts/player_model.py` reads the RSF models in `ge_player_big.ast` (518 of the 1,731
entries; the rest are XPR2 textures). Parts come as `<PART>_GEO` (VFMT text vertex format:
half-float position / normal / uv; STRM vertices; INDX/ID16 16-bit triangle list) plus
`<PART>_MESH` (WEIT: 3 weights + 3 bone index bytes per vertex; SKTN: bone names + inverse
bind matrices, row-vector convention).

- The 57 skinned bones are rig joints by name, and every inverse bind matrix (transposed)
  times the rig's rest-pose world matrix is identity within 0.0014: the meshes are bound to
  exactly the skeleton the animations drive. AVERAGE_BODY (1,710 verts), _JERSEY, _SHOES
  posed by dunk_basic_2hand_layup frames deform correctly.
- Body types AVERAGE / RIPPED / THIN / FEM (+ mascots, Jambot, Roswell, Stickman...), jersey
  necklines, shoe models. The head is a 4-vertex quad on the Head bone (the flat photo head),
  textured with <PLAYER>_HOME/AWAY_HEAD_DIF.
- Textures: `<PLAYER>_<SIDE>_HEAD_DIF` is a 4 x 2 atlas (front expressions; row 2: front,
  three-quarter profile, back of head) - the viewer picks front / profile (mirrored for the
  other side) / back by camera angle. `<SURNAME>_<SIDE>_JERSEY_CM` maps onto the neckline
  meshes (`_JERSEY_UNECK/VNECK/TNECK`), not the plain `_JERSEY` mesh. Shoes: `<BRAND_MODEL>_CM`.
  `_BODY_DIF` is a white mask the game tints, so the skin colour is taken from the face photo.
- The head quad's coordinates are offsets from the head in rest-pose world axes (y up, z
  forward).
- `player_gltf.py` writes a rigged, textured .glb (Blender: File > Import > glTF) with any
  exported clips as animations; `player_viewer_html.py` makes a self-contained WebGL page
  (three.js inlined via an import map of data: URLs) with follow / free-fly / first-person
  cameras.

## In-game camera - notes so far (27 Nov, not solved yet)

- Render side: per-draw records in a ring in physical memory (around 0x82BCxxxx, 0x290 apart)
  hold the camera view matrix (row-vector, +0x000), the object's world matrix (+0x140) and the
  camera eye (+0x270). In a match the default camera sits at height 26.25, ~89 back from the
  centre, slides sideways with the play, pitched ~13 deg down, no roll.
- The instant-replay recording stores the camera every frame (unaligned records ~0x4600 apart,
  around 0xB1F0xxxx).
- Not found yet: the live camera object. Its eye position isn't stored as such (exact and
  approximate searches only hit the render ring and the replay buffer), so it's probably a
  target + offset / angles. Dead ends: 0x8280AF58 (render pass setup; copies a view from
  renderer+656), 0x82759880 (vector helper).
- Test launches: start the game through a .cmd (PowerShell Start-Process split the save path
  at the space in the user folder's name) and give it a copy of the saves.

### In-game camera, continued (27 Nov) - free camera works, including hand-back

- Camera shader parameters: table pointer at 0x82BCFBF0; entries point at parameters whose
  current value is at +76: +0xDC projection, +0xE0 view (row-vector; eye = -t R^T), +0xE8 eye
  (x y z w), +0xEC (view x projection) transposed. sub_823F1B40 reads a matrix parameter,
  sub_823F1690 writes one; sub_82810C08 is a sub-pass that swaps the view and restores it.
- The scene function sub_82818F00 copies the view parameter into renderer+656 at its end;
  render passes (sub_8280AF58) copy renderer+656 into their records.
- Writing view + vp + eye (and each pass's view at loc_8280B740) moves the whole rendered
  scene: overhead, turned, raised and floor-level shots captured (OpenJam render capture).
- Open problem: the game's camera then stays on our view after handing back. Restoring the
  three parameters at the end of sub_82818F00 is too early (the scene still draws with the
  game's), restoring them once on hand-back isn't enough (something else - probably
  renderer+656 or the camera object itself - carries the view on). Next: find the camera
  update that writes the view parameter in gameplay (none seen in a 2 s watch apart from
  the sub-pass, so it may write through renderer+656 or another path).

- Hand-back solved: the game writes its live camera into the view parameter every frame (it
  was never frozen). The earlier "stuck" results came from the test harness only processing
  scripted shots while the hook saw the game's camera. The hook now reads the game's live
  camera from the parameter before overwriting it. Field of view: written into +0xDC.
- Arena coverage: only what the broadcast camera sees is built - looking towards the
  broadcast side, or from behind the near sideline, shows black; the ends are dimly lit.

## Body-part scaling (27 Nov) - works; in the F10 panel

- Every rig joint has a scale default (88 `<joint>.s` in DefaultVector3Values); no clip animates
  them. At runtime the defaults live in an array of 16-byte vec4 entries (found by the bytes of
  the Hips.t default, around 0xBB6BC9A0 in recent runs), in skeleton-ish order but not the
  asset's order and not a simple t/s alternation (two scale entries between Hips.t and
  LeftUpLeg.t, none between LeftToeBase.t and LeftUpLegTwist.t).
- Values are copied into the players when they're created: set them at the title screen and the
  match shows them (live changes mid-match don't).
- Confirmed effects (by asset-order offset from Hips.t, which is NOT the right name mapping):
  +0x500 (asset "RightFoot.s") 2.5 -> giant foot and lower leg; +0x540 ("LeftHand.s") 2.5 -> giant
  hand; +0xC0 with +0x200 1.7 -> shorts stretch to the ankles; +0x100 with +0x240 2.0 -> huge arms.
- Next: map runtime slots to joints - find the code that builds the array (watch a slot from
  launch), or an unattended sweep setting one slot per run and capturing a frame.

- Slot map found: the rig set-up sub_82307BF0(this, index, name, value in v1) interns the DOF
  name in a string pool (sub_823067E0, returns the name's offset), stores it at
  (*(this+60))[index] and the value at (*(this+64))[index*16]. The player rig object holds 177
  defaults (e.g. HipsRig.Hips.t = 43, StaticRig.LeftFoot.s = 49, StaticRig.LeftHand.s = 85).
  Hooked in the OpenJam build: F10 > Body parts (feet, hands, forearms and upper arms via the
  _Scale joints, shins, thighs, neck, chest, whole player); NBAJAM_BODY applies at start-up.
  Feet 2x = big shoes, confirmed in game.

More runtime findings (players, P1, court, cameras, test harness): RUNTIME_FINDINGS.md.
