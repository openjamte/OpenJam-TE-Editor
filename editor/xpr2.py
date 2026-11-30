"""Xbox 360 XPR2 textures (DXT1/3/5): read the layout, untile, and build a linear one.

An XPR2 blob, big-endian:

    +0x04  u32  E: pixel data starts at E + 12
    +0x08  u32  pixel data size
    +0x10  "TX2D"
    +0x14  u32  R: the GPU fetch constant starts at R + 40
    +0x24  name, lower case, NUL terminated (this is what materials bind to)

Fetch constant dwords: 0 = tiled bit 31, pitch (texels >> 5) in bits 22..30;
1 = format in bits 0..5, endian swap in bits 6..7; 2 = width-1 (13 bits),
height-1 (13 bits); 3 = swizzle; 5 = dimension / packed-mips flags.

Stock textures are tiled and 8-in-16 byte swapped. The game also accepts linear,
unswapped data with the tiled bit cleared, which is what build() writes: rows of
blocks laid out at the declared pitch, base mip only.
"""
import struct

FOURCC = {18: "DXT1", 19: "DXT3", 20: "DXT5"}
BLOCK = {18: 8, 19: 16, 20: 16}

# The 28 bytes every stock texture record carries in front of its fetch constant.
RECORD_PREFIX = bytes.fromhex("00000003000000010000000000000000" "00000000ffff0000ffff0000")


def layout(blob):
    """(name, pixel offset, pixel size, fetch-constant offset)."""
    data_off = struct.unpack_from(">I", blob, 0x04)[0] + 12
    data_size = struct.unpack_from(">I", blob, 0x08)[0]
    desc = struct.unpack_from(">I", blob, 0x14)[0] + 40
    name = blob[0x24:desc].split(b"\0")[0].decode("latin-1")
    return name, data_off, data_size, desc


def _log2_bpb(bpb):
    return {8: 3, 16: 4}[bpb]


def tiled_block(x, y, blocks_wide, bpb):
    """Index of block (x, y) in a tiled surface: the Xenos 2D tiling (XGAddress2DTiledOffset)."""
    lb = _log2_bpb(bpb)
    aw = (blocks_wide + 31) & ~31
    macro = ((x >> 5) + (y >> 5) * (aw >> 5)) << (lb + 7)
    micro = ((x & 7) + ((y & 6) << 2)) << lb
    a = macro + ((micro & ~15) << 1) + (micro & 15) + ((y & 8) << (3 + lb)) + ((y & 1) << 4)
    a = (((a & ~511) << 3) + ((a & 448) << 2) + (a & 63)
         + ((y & 16) << 7) + (((((y & 8) >> 2) + (x >> 3)) & 3) << 6))
    return a >> lb


def swap16(b):
    out = bytearray(b)
    out[0::2], out[1::2] = b[1::2], b[0::2]
    return bytes(out)


def dds_header(w, h, fourcc, size):
    hdr = bytearray(128)
    hdr[0:4] = b"DDS "
    struct.pack_into("<5I", hdr, 4, 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000, h, w, size)
    struct.pack_into("<2I", hdr, 76, 32, 0x4)
    hdr[84:88] = fourcc.encode()
    struct.pack_into("<I", hdr, 108, 0x1000)
    return bytes(hdr)


def to_dds(blob):
    """The base mip as a plain DDS, tiled or linear."""
    _n, off, size, desc = layout(blob)
    w0, w1, w2 = struct.unpack_from(">3I", blob, desc)
    fmt = w1 & 0x3F
    if fmt not in FOURCC:
        raise ValueError("texture format %d is not DXT" % fmt)
    w, h = (w2 & 0x1FFF) + 1, ((w2 >> 13) & 0x1FFF) + 1
    bpb = BLOCK[fmt]
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    src = blob[off:off + size]
    if (w1 >> 6) & 3:
        src = swap16(src)
    row = bw * bpb
    if w0 >> 31:  # tiled
        out = bytearray(row * bh)
        for y in range(bh):
            for x in range(bw):
                at = tiled_block(x, y, bw, bpb) * bpb
                if at + bpb <= len(src):
                    p = (y * bw + x) * bpb
                    out[p:p + bpb] = src[at:at + bpb]
        px = bytes(out)
    else:  # linear rows at the declared pitch
        pitch = (((w0 >> 22) & 0x1FF) * 32 // 4) * bpb or row
        px = b"".join(src[y * pitch:y * pitch + row] for y in range(bh))
    return dds_header(w, h, FOURCC[fmt], len(px)) + px


def build(name, w, h, fmt, blocks, pitch_texels=None):
    """A linear XPR2 holding the DXT blocks (rows packed tight, PC order).

    pitch_texels: the row stride to declare; keep the original texture's. Without one,
    the width rounded up to a multiple of 128 texels (at least 128), as stock textures do.
    """
    bpb = BLOCK[fmt]
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    row = bw * bpb
    if len(blocks) < row * bh:
        raise ValueError("not enough pixel data for %dx%d" % (w, h))
    if not pitch_texels:
        pitch_texels = max(128, (w + 127) // 128 * 128)
    pitch = pitch_texels // 4 * bpb
    pixels = bytearray(pitch * bh)
    for y in range(bh):
        pixels[y * pitch:y * pitch + row] = blocks[y * row:(y + 1) * row]

    label = name.lower().encode("latin-1", "replace")
    # records sit on a 16-byte grid from +12, at least 48 bytes in, after the name
    record = 12 + max(48, (0x24 + len(label) + 1 - 12 + 15) // 16 * 16)
    desc = record + 28
    end = record + 52
    hdr = bytearray(end + 12)
    hdr[0:4] = b"XPR2"
    struct.pack_into(">3I", hdr, 0x04, end, len(pixels), 1)
    hdr[0x10:0x14] = b"TX2D"
    struct.pack_into(">3I", hdr, 0x14, record - 12, 52, 24)
    hdr[0x24:0x24 + len(label)] = label
    hdr[record:desc] = RECORD_PREFIX
    struct.pack_into(">6I", hdr, desc,
                     2 | (((pitch_texels >> 5) & 0x1FF) << 22),   # linear, pitch
                     fmt & 0x3F,                                   # no byte swap
                     ((w - 1) & 0x1FFF) | (((h - 1) & 0x1FFF) << 13),
                     0x00000D10,                                   # RGBA swizzle, as stock DXT
                     0,                                            # base mip only
                     (1 << 9) | (1 << 11))                         # 2D + packed mips (required)
    return bytes(hdr) + bytes(pixels)


# ------------------------------------------------------------------ the stock layout, with mips
# Stock textures are tiled with a full mip chain. Each level has its own tiles (32 x 32 blocks,
# so a level's size is its block counts rounded up to 32 each) until its smaller side is 16
# texels or less; from there the levels share one last tile (the "packed tail"), placed in
# it, for a wider-than-tall texture, at block (0, 4), (0, 2), (0, 1) and then the 1-block
# levels; for a taller one the same along x. Measured on stock faces: each level decoded from
# its place matches the base scaled down (editor history: docs/RUNTIME_FINDINGS.md).

def _levels(w, h, bpb, count):
    """[(level, w, h, byte offset, packed (x, y) or None)] for `count` levels, and the total."""
    out, at, tail, k = [], 0, None, 0
    lw, lh = w, h
    for level in range(count):
        if min(lw, lh) <= 16:
            if tail is None:
                tail = at
                at += 32 * 32 * bpb
            step = 4 >> k if k < 3 else 0
            extra = 0 if k < 3 else (4 >> (k - 3)) if k - 3 < 3 else 0
            pos = (0, step) if lw >= lh else (step, 0)
            if k >= 3:   # the one-block levels: along the other side (a guess - only seen tiny)
                pos = (extra, 0) if lw >= lh else (0, extra)
            out.append((level, lw, lh, tail, pos))
            k += 1
        else:
            bw, bh = (lw + 3) // 4, (lh + 3) // 4
            out.append((level, lw, lh, at, None))
            at += ((bw + 31) // 32 * 32) * ((bh + 31) // 32 * 32) * bpb
        lw, lh = max(1, lw // 2), max(1, lh // 2)
    return out, at


def _put_level(px, blocks, w, h, bpb, offset, pos):
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    ox, oy = pos or (0, 0)
    aw = 32 if pos else max(32, (bw + 31) // 32 * 32)
    for y in range(bh):
        for x in range(bw):
            at = offset + tiled_block(x + ox, y + oy, aw, bpb) * bpb
            if at + bpb <= len(px):
                px[at:at + bpb] = blocks[(y * bw + x) * bpb:(y * bw + x + 1) * bpb]


def _get_level(src, w, h, bpb, offset, pos):
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    ox, oy = pos or (0, 0)
    aw = 32 if pos else max(32, (bw + 31) // 32 * 32)
    out = bytearray(bw * bh * bpb)
    for y in range(bh):
        for x in range(bw):
            at = offset + tiled_block(x + ox, y + oy, aw, bpb) * bpb
            out[(y * bw + x) * bpb:(y * bw + x + 1) * bpb] = src[at:at + bpb]
    return bytes(out)


def stock_layout(blob):
    """(w, h, fmt, levels, swapped) if blob is a tiled DXT texture whose mips sit where
    _levels says - checked by decoding its own levels 1.. and comparing them with its base
    scaled down - else None."""
    import io
    import numpy as np
    from PIL import Image
    _n, off, size, desc = layout(blob)
    w0, w1, w2, _w3, w4 = struct.unpack_from(">5I", blob, desc)
    fmt = w1 & 0x3F
    if not (w0 >> 31) or fmt not in FOURCC:
        return None
    w, h = (w2 & 0x1FFF) + 1, ((w2 >> 13) & 0x1FFF) + 1
    count = ((w4 >> 6) & 0xF) + 1
    bpb = BLOCK[fmt]
    levels, total = _levels(w, h, bpb, count)
    if count < 2 or total != size:
        return None
    src = blob[off:off + size]
    swapped = (w1 >> 6) & 3
    if swapped:
        src = swap16(src)

    def image(lv):
        _l, lw, lh, o, pos = lv
        b = _get_level(src, lw, lh, bpb, o, pos)
        return Image.open(io.BytesIO(dds_header(lw, lh, FOURCC[fmt], len(b)) + b)).convert("RGBA")
    base = image(levels[0])
    for lv in levels[1:6]:
        if min(lv[1], lv[2]) < 8:
            break
        want = np.asarray(base.resize((lv[1], lv[2]), Image.BOX), dtype=np.float32)
        if float(np.mean(np.abs(np.asarray(image(lv), dtype=np.float32) - want))) > 12:
            return None
    return w, h, fmt, levels, swapped


def rebuild_stock(blob, img, encode):
    """blob with its pixels replaced by img (RGBA, any size) in its own stock layout: every mip
    level, tiled, swapped as it was - the same size as before. encode(image, fourcc) -> DDS
    bytes. None if blob's layout isn't one stock_layout recognises."""
    from PIL import Image
    found = stock_layout(blob)
    if not found:
        return None
    w, h, fmt, levels, swapped = found
    _n, off, size, _desc = layout(blob)
    bpb = BLOCK[fmt]
    px = bytearray(size)
    img = img.convert("RGBA")
    if img.size != (w, h):
        img = img.resize((w, h), Image.LANCZOS)
    for _level, lw, lh, o, pos in levels:
        # the mips as the game's own are made: plain averages of the full image
        level_img = img if (lw, lh) == (w, h) else img.resize((max(4, lw), max(4, lh)), Image.BOX)
        blocks = encode(level_img, FOURCC[fmt])[0x80:]
        _put_level(px, blocks, lw, lh, bpb, o, pos)
    if swapped:
        px = bytearray(swap16(bytes(px)))
    return blob[:off] + bytes(px) + blob[off + size:]
