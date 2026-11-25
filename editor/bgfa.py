"""EA BGFA (.ast) archives: read entries, write a copy with some entries replaced.

Header (little-endian, although every payload inside is big-endian):

    0x00  "BGFA" + 4-byte version
    0x08  u32 ?, u32 file count, u32 info offset, u32 0, u32 info size, u32 0
    0x20  u8 x8: ?, flag kind, extra head bytes, offset bytes, zsize bytes, size bytes,
                 offset shift, ?
    0x28  u32 tag count, u32 name length

At the info offset sit <tag count> four-byte resource tags, then one fixed-size record
per entry: flag (1 or 2 bytes) + extra head bytes, offset >> shift, stored size, the
growth on unpacking (0 = stored, not compressed), and a NUL-padded name.

Payloads are zlib (sometimes raw deflate) or, in attribdb_big.ast, RefPack; read()
handles zlib and refpack.py the rest. Layout first documented in aluigi's nbajamfire.bms.
"""
import struct
import zlib


class Archive:
    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            self.raw = f.read()
        if self.raw[:4] != b"BGFA":
            raise ValueError("%s: not a BGFA archive" % path)
        (_a, self.files, self.info_off, _b, _c, _d) = struct.unpack_from("<6I", self.raw, 8)
        sizes = struct.unpack_from("<8B", self.raw, 0x20)
        flag_kind, extra = sizes[1], sizes[2]
        self.offset_bytes, self.zsize_bytes, self.size_bytes, self.offset_shift = sizes[3:7]
        ntags, namesz = struct.unpack_from("<II", self.raw, 0x28)
        self.head_bytes = (1 if flag_kind == 0 else 2) + extra
        self.namesz = namesz
        self.rec = self.head_bytes + self.offset_bytes + self.zsize_bytes + self.size_bytes + namesz
        self.table_off = self.info_off + 4 * ntags
        self.entries = [self._entry(i) for i in range(self.files)]

    @staticmethod
    def _put(value, n):
        return int(value).to_bytes(n, "little") if n else b""

    def _entry(self, i):
        p = self.table_off + i * self.rec
        rec = self.raw[p:p + self.rec]
        fields, q = [], self.head_bytes
        for n in (self.offset_bytes, self.zsize_bytes, self.size_bytes):
            fields.append(int.from_bytes(rec[q:q + n], "little") if n else 0)
            q += n
        off, zsize, grow = fields
        name_bytes = rec[q:q + self.namesz]
        return {
            "index": i,
            "head": rec[:self.head_bytes],
            "name": name_bytes.split(b"\0")[0].decode("latin-1"),
            "name_bytes": name_bytes,
            "offset": off << self.offset_shift,
            "zsize": zsize,
            "usize": zsize + grow,
            "packed": grow != 0,
        }

    def read(self, e):
        blob = self.raw[e["offset"]:e["offset"] + e["zsize"]]
        if not e["packed"]:
            return blob
        try:
            return zlib.decompress(blob)
        except zlib.error:
            return zlib.decompressobj(-15).decompress(blob)

    def write(self, path, payloads):
        """Write a copy to path; payloads maps entry index -> new uncompressed bytes.

        Entries keep their order in the file; untouched ones are copied as stored. Stock
        archives end with 16 bytes of unknown purpose (not an MD5 of the contents); they are
        not written, and the game loads archives without them.
        """
        align = 1 << self.offset_shift
        limit = ((1 << (8 * self.offset_bytes)) - 1) << self.offset_shift
        order = sorted(range(self.files), key=lambda i: self.entries[i]["offset"])
        start = min(e["offset"] for e in self.entries)
        out = bytearray(self.raw[:start])
        for i in order:
            e = self.entries[i]
            new = payloads.get(i)
            if new is None:
                data, usize, packed = self.raw[e["offset"]:e["offset"] + e["zsize"]], e["usize"], e["packed"]
            else:
                z = zlib.compress(new, 9)
                data, usize, packed = (z, len(new), True) if len(z) < len(new) else (bytes(new), len(new), False)
            if len(out) % align:
                out += b"\0" * (align - len(out) % align)
            if len(out) > limit:
                raise ValueError("archive too large for its %d-byte offset field" % self.offset_bytes)
            rec = (e["head"] + self._put(len(out) >> self.offset_shift, self.offset_bytes)
                   + self._put(len(data), self.zsize_bytes)
                   + self._put(usize - len(data) if packed else 0, self.size_bytes) + e["name_bytes"])
            p = self.table_off + i * self.rec
            out[p:p + self.rec] = rec
            out += data
        with open(path, "wb") as f:
            f.write(out)
        return len(out)
