"""Dump an NBA JAM ATTRIBDB vault (modern AttribSys, 32-bit big-endian) to readable text.

usage: dump.py DATADIR NAMES.txt OUT.txt
Read-only. Names come from the vault's own string table plus NAMES.txt;
anything unresolved is shown as its hash, e.g. #c8f6e072.
"""
import os
import struct
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vault import load, build_dict, strings_in, T_CLASS, T_COLL, T_DB
from vlthash import hash32

TYPE_NAMES = [
    "EA::Reflection::Int64", "EA::Reflection::Int32", "EA::Reflection::Int16", "EA::Reflection::Int8",
    "EA::Reflection::UInt64", "EA::Reflection::UInt32", "EA::Reflection::UInt16", "EA::Reflection::UInt8",
    "EA::Reflection::Char", "EA::Reflection::Bool", "EA::Reflection::Float", "EA::Reflection::Double",
    "EA::Reflection::Text", "EA::Reflection::Reference", "EA::Reflection::Type",
    "EA::Reflection::KeyValueAttrib", "Attrib::Blob", "Attrib::RefSpec", "Attrib::StringKey",
    "Attrib::Types::Vector2", "Attrib::Types::Vector3", "Attrib::Types::Vector4", "Attrib::Types::Matrix",
]
TYPE = {hash32(t): t.split("::")[-1] for t in TYPE_NAMES}
u32 = lambda b, o: struct.unpack_from(">I", b, o)[0]


class Vault:
    def __init__(self, datadir, names_file):
        self.vlt, self.bin, self.chunks, self.exports = load(datadir)
        srcs = [strings_in(self.bin)]
        if names_file:
            srcs.append({l.strip() for l in open(names_file, encoding="latin-1") if l.strip()})
        self.names = build_dict(srcs)
        for t in TYPE_NAMES:
            self.names[hash32(t)] = t
        # string table in BIN: offset -> string
        p = 8
        end = u32(self.bin, 4)
        self.strs = {}
        while p < end:
            q = self.bin.index(b"\0", p)
            self.strs[p] = self.bin[p:q].decode("latin-1")
            p = q + 1
        # pointer fixups: (location) -> dest offset in BIN
        p, n = self.chunks["PtrN"]
        P = self.vlt[p + 8:p + n]
        self.ptr = {}
        for i in range(0, len(P) - 11, 12):
            off, typ, idx, dest = struct.unpack_from(">IHHI", P, i)
            if typ == 3:
                self.ptr[off] = dest

    def n(self, h):
        return self.names.get(h, "#%08x" % h)

    def classes(self):
        out = {}
        for key, t, size, off in self.exports:
            if t != T_CLASS:
                continue
            ndefs = u32(self.vlt, off + 8)
            layout_size = u32(self.vlt, off + 0x18)
            dptr = self.ptr.get(off + 0x0C)  # ClassLoadData: key, ?, numDefs, pDefinitions
            fields = []
            if dptr is not None:
                for i in range(ndefs):
                    fk, ft, foff, fsize, fcount, fflags = struct.unpack_from(">IIHHHH", self.bin, dptr + i * 16)
                    fields.append(dict(key=fk, type=ft, offset=foff, size=fsize, count=fcount, flags=fflags))
            out[key] = dict(layout_size=layout_size, fields=sorted(fields, key=lambda f: f["offset"]))
        return out

    SIZES = {"RefSpec": 12, "Int32": 4, "UInt32": 4, "Float": 4, "Text": 4, "Int16": 2, "UInt16": 2,
             "Int8": 1, "UInt8": 1, "Bool": 1, "Char": 1, "Int64": 8, "UInt64": 8, "Double": 8,
             "Vector2": 8, "Vector3": 12, "Vector4": 16, "Matrix": 64, "StringKey": 8, "Key": 4}

    def array(self, ftype, at):
        """Attrib array in BIN: u16 count, u16 capacity, u16 element size, u16 pad, elements."""
        count, cap, esize, _pad = struct.unpack_from(">HHHH", self.bin, at)
        t = TYPE.get(ftype)
        if esize == 0 or count > 4096 or cap < count or esize not in (1, 2, 4, 8, 12, 16, 64):
            # not an array header: a single value stored out of line
            return self.value(ftype, self.bin, at, self.SIZES.get(t, 4))
        if at + 8 + count * esize > len(self.bin):
            return "<bad array @0x%x count=%d esize=%d>" % (at, count, esize)
        items = [self.value(ftype, self.bin, at + 8 + i * esize, esize) for i in range(count)]
        return "[" + ", ".join(items) + "]"

    def value(self, ftype, buf, at, size):
        t = TYPE.get(ftype)
        raw = buf[at:at + size]
        if t == "RefSpec":
            c, k = struct.unpack_from(">II", raw)
            return "-> %s/%s" % (self.n(c), self.n(k)) if k else "-> (none)"
        if t == "Text":
            d = self.ptr.get(at)  # text pointers are fixed up through PtrN
            return repr(self.strs.get(d, "")) if d is not None else "''"
        if t in ("Int32", "UInt32") and size == 4:
            v = struct.unpack(">i" if t == "Int32" else ">I", raw)[0]
            return str(v) + ("   (%s)" % self.names[v & 0xFFFFFFFF] if (v & 0xFFFFFFFF) in self.names and abs(v) > 0xFFFF else "")
        if t == "Float" and size == 4:
            return "%g" % struct.unpack(">f", raw)[0]
        if t == "Bool":
            return str(bool(raw[0]))
        if t in ("Int16", "UInt16") and size == 2:
            return str(struct.unpack(">h" if t == "Int16" else ">H", raw)[0])
        if t in ("Int8", "UInt8", "Char") and size == 1:
            return str(raw[0])
        if t in ("Vector2", "Vector3", "Vector4", "Direction") or (t is None and "Direction" in self.n(ftype)):
            k = len(raw) // 4
            return "(" + ", ".join("%g" % x for x in struct.unpack(">%df" % k, raw[:k * 4])) + ")"
        if "Enum" in self.n(ftype) and len(raw) >= 4:
            return "enum %d" % u32(raw, 0)
        if t == "Key" or self.n(ftype) == "Attrib::Key":
            return self.n(u32(raw, 0))
        if t == "StringKey":
            return self.n(u32(raw, 0)) if len(raw) >= 4 else raw.hex()
        return "<%s %s>" % (t or self.n(ftype), raw.hex())


def main():
    v = Vault(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
    out = open(sys.argv[3] if len(sys.argv) > 3 else "dump.txt", "w", encoding="utf-8")
    classes = v.classes()
    colls = defaultdict(list)
    for key, t, size, off in v.exports:
        if t == T_COLL:
            colls[u32(v.vlt, off + 4)].append((off, size))
    for ck in sorted(classes, key=lambda k: -len(colls[k])):
        c = classes[ck]
        out.write("=" * 78 + "\n")
        out.write("CLASS %s   (%d collections, layout %d bytes)\n" % (v.n(ck), len(colls[ck]), c["layout_size"]))
        for f in c["fields"]:
            arr = " [array %d]" % f["count"] if f["count"] > 1 else ""
            out.write("  field %-28s %-10s @0x%02x size %d%s\n" % (
                v.n(f["key"]), TYPE.get(f["type"], v.n(f["type"])), f["offset"], f["size"], arr))
        for off, size in colls[ck]:
            key, _, parent = struct.unpack_from(">III", v.vlt, off)
            hdr = "  -- %s" % v.n(key) + ("   (parent %s)" % v.n(parent) if parent else "")
            out.write(hdr + "\n")
            lay = v.ptr.get(off + 0x1C)
            if lay is not None:
                for f in c["fields"]:
                    if f["count"] > 1:
                        out.write("       %-28s <array, not decoded>\n" % v.n(f["key"]))
                        continue
                    out.write("       %-28s %s\n" % (v.n(f["key"]), v.value(f["type"], v.bin, lay + f["offset"], f["size"])))
            # dynamic (non-layout) attributes
            nent = u32(v.vlt, off + 0x14)
            ntypes, typeslen = struct.unpack_from(">HH", v.vlt, off + 0x18)
            types = [u32(v.vlt, off + 0x20 + i * 4) for i in range(ntypes)]
            p = off + 0x20 + typeslen * 4
            for i in range(nent):
                ek, edata, etype, eflags = struct.unpack_from(">IIHH", v.vlt, p + i * 12)
                tname = types[etype] if etype < len(types) else 0
                inline = struct.pack(">I", edata)
                if p + i * 12 + 4 in v.ptr:
                    val = v.array(tname, v.ptr[p + i * 12 + 4])
                else:
                    val = v.value(tname, inline, 0, 4)
                out.write("       + %-26s %s\n" % (v.n(ek), val))
    out.close()
    print("classes", len(classes), "collections", sum(map(len, colls.values())))


if __name__ == "__main__":
    main()
