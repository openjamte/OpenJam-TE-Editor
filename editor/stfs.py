"""Read files out of an Xbox 360 STFS package (CON / LIVE / PIRS) - the game's DLC
(B3B890C25C6BBFA71CF19CEC1A037410A2265FEC58 beside data\\ is a LIVE package).

    python stfs.py PACKAGE                 list the files
    python stfs.py PACKAGE NAME OUT        extract one file

Layout (the public STFS description, e.g. Free60):
  0x340 u32 BE   header size; the data blocks (4 KB each) start at (size + 0xFFF) & ~0xFFF
  0x379          volume descriptor: 0x37B block separation, 0x37C u16 LE file table block count,
                 0x37E u24 LE file table's first block
  Data blocks are interleaved with hash tables: one level-0 table before every 0xAA data blocks,
  a level-1 table before every 0x70E4 (0xAA * 0xAA), and each table is 1 block, or 2 when the
  package keeps two copies (header size rounds to 0xA000 rather than 0xB000 - "table size
  shift"). A block's hash entry (24 bytes: SHA-1, status, u24 BE next block) says which block
  follows it in a file that isn't laid out contiguously.
  File table entries are 0x40 bytes: name (0x28), flags (low 6 bits name length, 0x40
  contiguous, 0x80 directory), u24 LE blocks, u24 LE first block (0x2F), s16 BE parent
  directory index (0x32, -1 = root), u32 BE size (0x34).
"""
import struct
import sys

BLOCK = 0x1000
PER_TABLE = 0xAA


class Stfs:
    def __init__(self, path):
        self.path = path
        self.f = open(path, "rb")
        head = self.f.read(0x971A)
        if head[:4] not in (b"LIVE", b"PIRS", b"CON "):
            raise ValueError("not an STFS package")
        self.header_size = struct.unpack_from(">I", head, 0x340)[0]
        self.base = (self.header_size + 0xFFF) & ~0xFFF
        self.shift = 0 if ((self.header_size + 0xFFF) & 0xF000) >> 12 == 0xB else 1
        sep = head[0x37B]
        if sep & 1:                     # read-only packages: one copy of each table
            self.shift = 0
        ft_count = struct.unpack_from("<H", head, 0x37C)[0]
        ft_block = int.from_bytes(head[0x37E:0x381], "little")
        self.files = []
        data = self._read_chain(ft_block, ft_count)
        for o in range(0, len(data), 0x40):
            e = data[o:o + 0x40]
            flags = e[0x28]
            if not flags & 0x3F:
                continue
            name = e[:flags & 0x3F].decode("latin-1")
            self.files.append({
                "name": name, "dir": bool(flags & 0x80), "contiguous": bool(flags & 0x40),
                "blocks": int.from_bytes(e[0x29:0x2C], "little"),
                "start": int.from_bytes(e[0x2F:0x32], "little"),
                "parent": struct.unpack_from(">h", e, 0x32)[0],
                "size": struct.unpack_from(">I", e, 0x34)[0],
            })
        for i, fe in enumerate(self.files):
            parts, p = [fe["name"]], fe["parent"]
            seen = 0
            while p >= 0 and p < len(self.files) and seen < 64:
                parts.append(self.files[p]["name"])
                p = self.files[p]["parent"]
                seen += 1
            fe["path"] = "/".join(reversed(parts))

    def _fix(self, block):
        """A data block's number among all the package's blocks (hash tables counted in)."""
        sh = self.shift
        n = (((block + PER_TABLE) // PER_TABLE) << sh) + block
        if block < PER_TABLE:
            return n
        if block < PER_TABLE * PER_TABLE:
            return n + (((block + PER_TABLE * PER_TABLE) // (PER_TABLE * PER_TABLE)) << sh)
        return (1 << sh) + n + (((block + PER_TABLE * PER_TABLE) // (PER_TABLE * PER_TABLE)) << sh)

    def _offset(self, block):
        return self.base + self._fix(block) * BLOCK

    def _hash_entry(self, block):
        """The level-0 hash entry for a data block: (status, next block)."""
        sh = self.shift
        step0 = (PER_TABLE + 1) << sh if sh else 0xAB
        if block < PER_TABLE:
            tbl = 0
        else:
            tbl = (block // PER_TABLE) * step0 + (((block // (PER_TABLE * PER_TABLE)) + 1) << sh)
            if block // (PER_TABLE * PER_TABLE):
                tbl += 1 << sh
        self.f.seek(self.base + tbl * BLOCK + (block % PER_TABLE) * 0x18)
        e = self.f.read(0x18)
        return e[0x14], int.from_bytes(e[0x15:0x18], "big")

    def _read_chain(self, start, count, contiguous=True, size=None):
        out = bytearray()
        b = start
        for i in range(count):
            self.f.seek(self._offset(b))
            out += self.f.read(BLOCK)
            if i + 1 < count:
                if contiguous:
                    b += 1
                else:
                    b = self._hash_entry(b)[1]
        return bytes(out[:size] if size is not None else out)

    def read(self, name):
        fe = self.find(name)
        return self._read_chain(fe["start"], fe["blocks"], fe["contiguous"], fe["size"])

    def find(self, name):
        n = name.replace("\\", "/").lower()
        for fe in self.files:
            if not fe["dir"] and (fe["path"].lower() == n or fe["name"].lower() == n):
                return fe
        raise KeyError(name)


if __name__ == "__main__":
    s = Stfs(sys.argv[1])
    if len(sys.argv) == 2:
        for fe in s.files:
            print("%s%-60s %10d %s" % ("d " if fe["dir"] else "  ", fe["path"], fe["size"],
                                        "" if fe["contiguous"] else "(chained)"))
    else:
        open(sys.argv[3], "wb").write(s.read(sys.argv[2]))
