"""EA TDB ("DB") database reader/writer for NBA JAM: On Fire Edition bounce.db (big-endian).

Layout as found:
  file header  'DB' u16 ver, u32 ?, u32 file size, u32 0, u32 table count, u32 CRC(header[0:0x14])
  table index  count x (char[4] name, u32 offset from end of index)
  table        40-byte header:
                 +0x00 CRC of the previous table's body (first table: see check())
                 +0x08 record bytes, +0x0C record bits, +0x14 u16 capacity, u16 count,
                 +0x1C u8 field count, +0x24 CRC(header[4:0x24])
               field defs: count x (u32 type, u32 bit offset, char[4] name, u32 bits)
               records: capacity x record bytes, fields bit-packed MSB first
  trailer      u32 CRC of the last table's body
CRC = CRC-32 polynomial 0x04C11DB7, MSB first, init 0xFFFFFFFF, no final xor.
Field types: 0 string, 1 binary, 2 signed int, 3 unsigned int, 4 float.
"""
import struct
import xml.etree.ElementTree as ET

_T = []
for _i in range(256):
    _c = _i << 24
    for _ in range(8):
        _c = ((_c << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if _c & 0x80000000 else (_c << 1) & 0xFFFFFFFF
    _T.append(_c)


def crc(b, c=0xFFFFFFFF):
    t = _T
    for x in b:
        c = ((c << 8) & 0xFFFFFFFF) ^ t[((c >> 24) ^ x) & 0xFF]
    return c


class Table:
    def __init__(self, db, short, pos, end):
        self.db, self.short, self.pos, self.end = db, short, pos, end
        d = db.data
        self.reclen, self.recbits = struct.unpack_from(">II", d, pos + 8)
        self.capacity, self.count = struct.unpack_from(">HH", d, pos + 0x14)
        nf = d[pos + 0x1C]
        self.fields = {}
        for i in range(nf):
            typ, off, name, bits = struct.unpack_from(">II4sI", d, pos + 40 + i * 16)
            self.fields[name.decode("latin-1")] = (typ, off, bits)
        self.recstart = pos + 40 + nf * 16
        self.name = short
        self.longnames = {}  # long -> short

    def _bits(self, row, off, bits):
        base = self.recstart + row * self.reclen
        v = 0
        for i in range(bits):
            b = off + i
            v = (v << 1) | ((self.db.data[base + b // 8] >> (7 - b % 8)) & 1)
        return v

    def _setbits(self, row, off, bits, v):
        base = self.recstart + row * self.reclen
        for i in range(bits):
            b = off + i
            bit = (v >> (bits - 1 - i)) & 1
            p = base + b // 8
            m = 1 << (7 - b % 8)
            self.db.data[p] = (self.db.data[p] | m) if bit else (self.db.data[p] & ~m)

    def short_of(self, field):
        return self.longnames.get(field, field)

    def get(self, row, field):
        typ, off, bits = self.fields[self.short_of(field)]
        if typ == 0:
            base = self.recstart + row * self.reclen + off // 8
            return bytes(self.db.data[base:base + bits // 8]).split(b"\0")[0].decode("latin-1")
        v = self._bits(row, off, bits)
        if typ == 2 and v >> (bits - 1):
            v -= 1 << bits
        if typ == 4:
            v = struct.unpack(">f", struct.pack(">I", v))[0]
        return v

    def set(self, row, field, value):
        typ, off, bits = self.fields[self.short_of(field)]
        if typ == 0:
            raw = str(value).encode("latin-1")
            room = bits // 8 if bits == 8 else bits // 8 - 1   # (a one-character field has no terminator)
            if len(raw) > room:
                raise ValueError("%s: too long (max %d chars)" % (field, room))
            base = self.recstart + row * self.reclen + off // 8
            self.db.data[base:base + bits // 8] = raw.ljust(bits // 8, b"\0")
            return
        if typ == 4:
            v = struct.unpack(">I", struct.pack(">f", float(value)))[0]
        else:
            v = int(value)
            lo, hi = (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if typ == 2 else (0, (1 << bits) - 1)
            if not lo <= v <= hi:
                raise ValueError("%s: %d does not fit in %d bits" % (field, v, bits))
            v &= (1 << bits) - 1
        self._setbits(row, off, bits, v)

    def rows(self):
        return range(self.count)

    def body(self):
        return self.db.data[self.pos + 40:self.end]


class DB:
    def __init__(self, path, meta=None, data=None):
        self.path = path
        self.data = bytearray(data if data is not None else open(path, "rb").read())
        d = self.data
        if d[:2] != b"DB":
            raise ValueError("not a TDB file")
        n = struct.unpack_from(">I", d, 0x10)[0]
        base = 0x18 + n * 8
        idx = [(d[0x18 + i * 8:0x1C + i * 8].decode("latin-1"), struct.unpack_from(">I", d, 0x1C + i * 8)[0])
               for i in range(n)]
        order = sorted(idx, key=lambda x: x[1])
        self.tables = {}
        self.order = []
        for k, (name, off) in enumerate(order):
            end = base + order[k + 1][1] if k + 1 < len(order) else len(d) - 4
            t = Table(self, name, base + off, end)
            self.tables[name] = t
            self.order.append(t)
        if meta:
            self.apply_meta(meta)

    def apply_meta(self, meta_path):
        root = ET.parse(meta_path).getroot()
        for te in root.iter("table"):
            t = self.tables.get(te.get("shortname"))
            if not t:
                continue
            t.name = te.get("name")
            self.tables[t.name] = t
            for fe in te.iter("field"):
                t.longnames[fe.get("name")] = fe.get("shortname")

    def check(self):
        """Return a list of CRC mismatches (empty = consistent)."""
        bad = []
        d = self.data
        if crc(d[0:0x14]) != struct.unpack_from(">I", d, 0x14)[0]:
            bad.append("file header")
        for k, t in enumerate(self.order):
            if crc(d[t.pos + 4:t.pos + 0x24]) != struct.unpack_from(">I", d, t.pos + 0x24)[0]:
                bad.append(t.short + " header")
            if k > 0 and crc(self.order[k - 1].body()) != struct.unpack_from(">I", d, t.pos)[0]:
                bad.append(self.order[k - 1].short + " body (stored in " + t.short + ")")
        if crc(self.order[-1].body()) != struct.unpack_from(">I", d, len(d) - 4)[0]:
            bad.append(self.order[-1].short + " body (trailer)")
        return bad

    def fix_crcs(self):
        d = self.data
        for k, t in enumerate(self.order):
            if k > 0:
                struct.pack_into(">I", d, t.pos, crc(self.order[k - 1].body()))
            struct.pack_into(">I", d, t.pos + 0x24, crc(d[t.pos + 4:t.pos + 0x24]))
        struct.pack_into(">I", d, len(d) - 4, crc(self.order[-1].body()))
        struct.pack_into(">I", d, 0x14, crc(d[0:0x14]))

    def save(self, path):
        self.fix_crcs()
        assert not self.check()
        with open(path, "wb") as f:
            f.write(self.data)
