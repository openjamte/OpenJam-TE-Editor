"""EA RefPack (QFS, magic 0x10FB) decompression."""


def decompress(src: bytes) -> bytes:
    p = 0
    flags = src[0]
    if src[1] != 0xFB:
        raise ValueError("not RefPack")
    p = 2
    big = flags & 0x80
    n = 4 if big else 3
    if flags & 0x01:  # compressed-size field present
        p += n
    size = int.from_bytes(src[p:p + n], "big")
    p += n
    out = bytearray()
    while p < len(src):
        b0 = src[p]
        if b0 < 0x80:
            b1 = src[p + 1]
            p += 2
            lit = b0 & 3
            cnt = ((b0 >> 2) & 7) + 3
            off = ((b0 & 0x60) << 3) + b1 + 1
        elif b0 < 0xC0:
            b1, b2 = src[p + 1], src[p + 2]
            p += 3
            lit = b1 >> 6
            cnt = (b0 & 0x3F) + 4
            off = ((b1 & 0x3F) << 8) + b2 + 1
        elif b0 < 0xE0:
            b1, b2, b3 = src[p + 1], src[p + 2], src[p + 3]
            p += 4
            lit = b0 & 3
            cnt = ((b0 & 0x0C) << 6) + b3 + 5
            off = ((b0 & 0x10) << 12) + (b1 << 8) + b2 + 1
        elif b0 < 0xFC:
            p += 1
            lit = ((b0 & 0x1F) + 1) * 4
            cnt = 0
            off = 0
        else:  # end marker, up to 3 trailing literals
            p += 1
            lit = b0 & 3
            out += src[p:p + lit]
            break
        out += src[p:p + lit]
        p += lit
        if cnt:
            start = len(out) - off
            for i in range(cnt):  # overlapping copies must go byte by byte
                out.append(out[start + i])
    if len(out) != size:
        raise ValueError(f"size mismatch: got {len(out)}, header says {size}")
    return bytes(out)
