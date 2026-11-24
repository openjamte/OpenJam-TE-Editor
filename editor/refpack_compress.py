"""EA RefPack (QFS, 0x10FB) compression: greedy LZ77 with hash chains.

Produces a stream that refpack.decompress() (and EA's decoder) reads.
"""

MAX_OFF = 131072
MAX_LEN = 1028
CHAIN = 48


def _emit_literals(out, lit):
    """Flush literals in 4-byte-multiple runs, leaving 0-3 for the next command."""
    while len(lit) >= 4:
        n = min(len(lit) // 4 * 4, 112)
        out.append(0xE0 + n // 4 - 1)
        out += lit[:n]
        del lit[:n]


def compress(src: bytes) -> bytes:
    n = len(src)
    if n >= 1 << 24:
        raise ValueError("large-size RefPack not implemented")
    out = bytearray([0x10, 0xFB]) + n.to_bytes(3, "big")
    head = {}
    lit = bytearray()
    i = 0
    while i < n:
        best_len, best_off = 0, 0
        if i + 3 <= n:
            key = src[i:i + 3]
            cands = head.get(key)
            if cands:
                lim = min(MAX_LEN, n - i)
                for j in reversed(cands[-CHAIN:]):
                    off = i - j
                    if off > MAX_OFF:
                        break
                    l = 3
                    while l < lim and src[j + l] == src[i + l]:
                        l += 1
                    if l > best_len:
                        best_len, best_off = l, off
                        if l == lim:
                            break
        # is the match encodable?
        ok = False
        if best_len >= 3:
            if best_len <= 10 and best_off <= 1024:
                ok = True
            elif best_len >= 4 and best_len <= 67 and best_off <= 16384:
                ok = True
            elif best_len >= 5 and best_off <= MAX_OFF:
                ok = True
            elif best_len >= 4 and best_off <= 16384:
                ok = True
        if not ok:
            if i + 3 <= n:
                head.setdefault(src[i:i + 3], []).append(i)
            lit.append(src[i])
            i += 1
            continue
        _emit_literals(out, lit)
        nl = len(lit)  # 0..3 literals ride along with this command
        l, o = best_len, best_off - 1
        if l <= 10 and best_off <= 1024:
            out.append(((o >> 3) & 0x60) | ((l - 3) << 2) | nl)
            out.append(o & 0xFF)
        elif l <= 67 and best_off <= 16384:
            out.append(0x80 | (l - 4))
            out.append((nl << 6) | (o >> 8))
            out.append(o & 0xFF)
        else:
            l = min(l, MAX_LEN)
            out.append(0xC0 | ((o >> 12) & 0x10) | (((l - 5) >> 6) & 0x0C) | nl)
            out.append((o >> 8) & 0xFF)
            out.append(o & 0xFF)
            out.append((l - 5) & 0xFF)
        out += lit
        lit.clear()
        for k in range(i, min(i + l, n - 2)):
            head.setdefault(src[k:k + 3], []).append(k)
        i += l
    _emit_literals(out, lit)
    out.append(0xFC | len(lit))
    out += lit
    return bytes(out)
