"""AttribSys name hashes: Bob Jenkins lookup2, as used by VaultLib (VLT32Hasher / VLT64Hasher)."""

M = 0xFFFFFFFF


def _mix(a, b, c):
    a = (a - b - c) & M; a ^= c >> 13
    b = (b - c - a) & M; b ^= (a << 8) & M
    c = (c - a - b) & M; c ^= b >> 13
    a = (a - b - c) & M; a ^= c >> 12
    b = (b - c - a) & M; b ^= (a << 16) & M
    c = (c - a - b) & M; c ^= b >> 5
    a = (a - b - c) & M; a ^= c >> 3
    b = (b - c - a) & M; b ^= (a << 10) & M
    c = (c - a - b) & M; c ^= b >> 15
    return a, b, c


def hash32(s, init=0xABCDEF00):
    k = s.encode("latin-1") if isinstance(s, str) else s
    n = len(k)
    a = b = 0x9E3779B9
    c = init
    i = 0
    while n - i >= 12:
        a = (a + int.from_bytes(k[i:i + 4], "little")) & M
        b = (b + int.from_bytes(k[i + 4:i + 8], "little")) & M
        c = (c + int.from_bytes(k[i + 8:i + 12], "little")) & M
        a, b, c = _mix(a, b, c)
        i += 12
    c = (c + n) & M
    r = k[i:]
    r = r + b"\0" * (11 - len(r))  # c's low byte holds the length
    a = (a + int.from_bytes(r[0:4], "little")) & M
    b = (b + int.from_bytes(r[4:8], "little")) & M
    c = (c + (int.from_bytes(r[8:11], "little") << 8)) & M
    a, b, c = _mix(a, b, c)
    return c
