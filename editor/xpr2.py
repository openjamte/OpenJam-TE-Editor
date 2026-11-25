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
