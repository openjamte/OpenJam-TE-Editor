"""Generic number editing for any ATTRIBDB collection (layout fields and dynamic attributes).

A Value knows where its bytes live: 'bin' (ATTRIBDB_BIN) or 'vlt' (ATTRIBDB_VLT, for small
dynamic values stored inline in the collection's entry table).
"""
import struct

from dump import TYPE
from vault import T_COLL

NUMERIC = {"Int32": ">i", "UInt32": ">I", "Float": ">f", "Int16": ">h", "UInt16": ">H",
           "Int8": ">b", "UInt8": ">B", "Bool": ">B", "Double": ">d"}
VECTORS = {"Vector2": 2, "Vector3": 3, "Vector4": 4, "Direction": 3}
u32 = lambda b, o: struct.unpack_from(">I", b, o)[0]


def tname(v, ftype):
    t = TYPE.get(ftype)
    if t:
        return t
    n = v.n(ftype)
    return "Direction" if "Direction" in n else n


class Value:
    def __init__(self, label, kind, buf, offsets, fmt):
        self.label, self.kind, self.buf, self.offsets, self.fmt = label, kind, buf, offsets, fmt

    def read(self, m):
        b = m.vdata if self.buf == "vlt" else m.data
        vals = [struct.unpack_from(self.fmt, b, o)[0] for o in self.offsets]
        return ", ".join(("%g" % x) if isinstance(x, float) else str(x) for x in vals)

    def write(self, m, text):
        b = m.vdata if self.buf == "vlt" else m.data
        parts = [p.strip() for p in str(text).split(",")]
        if len(parts) != len(self.offsets):
            raise ValueError("%s needs %d value(s)" % (self.label, len(self.offsets)))
        for o, p in zip(self.offsets, parts):
            x = float(p) if self.fmt in (">f", ">d") else int(float(p))
            struct.pack_into(self.fmt, b, o, x)


def _scalar_or_vector(v, label, t, buf, at, count=1, esize=None):
    if t in NUMERIC:
        size = struct.calcsize(NUMERIC[t])
        return Value(label, t, buf, [at + i * (esize or size) for i in range(count)], NUMERIC[t])
    if t in VECTORS and count == 1:
        return Value(label, t, buf, [at + i * 4 for i in range(VECTORS[t])], ">f")
    return None


def values(m, coll_off):
    """Editable numeric values of the collection whose record sits at VLT offset coll_off."""
    v = m.v
    out = []
    key, ck = struct.unpack_from(">II", v.vlt, coll_off)
    cls = m.classes.get(ck)
    lay = v.ptr.get(coll_off + 0x1C)
    if cls and lay is not None:
        for f in cls["fields"]:
            if f["count"] > 1:
                continue
            t = tname(v, f["type"])
            val = _scalar_or_vector(v, v.n(f["key"]), t, "bin", lay + f["offset"])
            if val:
                out.append(val)
    nent = u32(v.vlt, coll_off + 0x14)
    ntypes, typeslen = struct.unpack_from(">HH", v.vlt, coll_off + 0x18)
    types = [u32(v.vlt, coll_off + 0x20 + i * 4) for i in range(ntypes)]
    base = coll_off + 0x20 + typeslen * 4
    for i in range(nent):
        ek, _edata, etype, _flags = struct.unpack_from(">IIHH", v.vlt, base + i * 12)
        t = tname(v, types[etype]) if etype < len(types) else None
        label = v.n(ek)
        slot = base + i * 12 + 4
        dest = v.ptr.get(slot)
        if dest is None:
            # Inline: the value is the entry's 4-byte data word. Only 32-bit types are
            # offered; how smaller types sit in that word is not confirmed.
            if t in NUMERIC and struct.calcsize(NUMERIC[t]) == 4:
                out.append(Value(label, t, "vlt", [slot], NUMERIC[t]))
            continue
        count, cap, esize, _p = struct.unpack_from(">HHHH", v.bin, dest)
        is_array = 0 < esize <= 64 and count <= 4096 and cap >= count and esize in (1, 2, 4, 8, 12, 16, 64)
        if is_array:
            val = _scalar_or_vector(v, label, t, "bin", dest + 8, count, esize)
        else:
            val = _scalar_or_vector(v, label, t, "bin", dest)
        if val:
            out.append(val)
    return out


def numeric_classes(m):
    """class key -> list of (collection name, vlt offset) for collections that have editable numbers."""
    res = {}
    for _k, t, _s, off in m.v.exports:
        if t != T_COLL:
            continue
        key, ck = struct.unpack_from(">II", m.v.vlt, off)
        res.setdefault(ck, []).append((m.v.n(key), off))
    return res
